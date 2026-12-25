"""Sets up a project, or brings one up to date. Shows the changes; --apply makes them.

Nothing of the project's is overwritten. workflow.json is written once and then
left to its owner; the permissions and hooks are added to .claude/settings.json
beside what is there; documents are only started where there are none. Running
it again adds what a newer version of the workflow brought.
"""

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from workflow import REPOSITORY
from workflow.core import layout, project, state
from workflow.core.files import git, git_ok, read_text, write_json, write_text
from workflow.core.paths import PROJECT_FILE, STATE
from workflow.setup import detect, links

TEMPLATES = os.path.join(REPOSITORY, "templates")
CLAUDE_SETTINGS = ".claude/settings.json"
DOCUMENTS = {"decisions": "decisions.md", "system_map": "system-map.md"}


@dataclass(frozen=True)
class Change:
    """One thing the installation does."""

    what: str
    make: Callable[[], None]


class CannotInstall(Exception):
    """The project is not ready; the message says what to do."""


def merged_settings(existing: dict) -> tuple[dict, list[str]]:
    """The project's Claude settings with the workflow's added, and what was added.

    Only adds. A rule the project has the other way round (an allow the
    workflow would ask about) is left as the project has it.
    """
    with open(os.path.join(TEMPLATES, "settings.json"), encoding="utf-8") as handle:
        template = json.load(handle)
    result, added = json.loads(json.dumps(existing)), []
    for name, value in template.get("env", {}).items():
        if name not in result.setdefault("env", {}):
            result["env"][name] = value
            added.append(f"env {name}")
    permissions = result.setdefault("permissions", {})
    taken = {rule for group in ("allow", "ask", "deny") for rule in permissions.get(group, [])}
    for group in ("allow", "ask", "deny"):
        new = [rule for rule in template["permissions"].get(group, []) if rule not in taken]
        if new:
            permissions[group] = [*permissions.get(group, []), *new]
            added += [f"{group} {rule}" for rule in new]
    if "defaultMode" not in permissions:
        permissions["defaultMode"] = template["permissions"]["defaultMode"]
        added.append(f"defaultMode {permissions['defaultMode']}")
    for event, entries in template["hooks"].items():
        present = json.dumps(result.get("hooks", {}).get(event, []))
        new = [one for one in entries if json.dumps(one["hooks"][0]["command"]) not in present]
        if new:
            result.setdefault("hooks", {}).setdefault(event, []).extend(new)
            added.append(f"hook {event}")
    return result, added


def _relink(path: str, target: str) -> None:
    if links.is_link(path):
        links.remove_link(path)
    links.make_link(path, target)


def _ignored(root: str) -> list[str]:
    """What git must ignore and does not yet."""
    lines = ["/.workflow/", "/artifacts/", *(f"/{path}" for path in links.wanted())]
    return [line for line in lines if not git_ok(root, "check-ignore", "-q", "--", line.lstrip("/"))]


def plan(root: str, config: dict | None = None) -> list[Change]:
    """Every change the project still needs. Raises CannotInstall."""
    if not git_ok(root, "rev-parse", "--is-inside-work-tree"):
        raise CannotInstall(f"{root} is not a git repository. Run git init, and make a first commit.")
    if not git_ok(root, "rev-parse", "--verify", "--quiet", "HEAD"):
        raise CannotInstall(f"{root} has no commit yet. Make a first one: every check compares with it.")
    top = git(root, "rev-parse", "--show-toplevel").strip()
    if os.path.normcase(os.path.realpath(top)) != os.path.normcase(os.path.realpath(root)):
        raise CannotInstall(f"{root} is inside the repository {top}. Set up the repository itself.")
    reason = links.problem(root)
    if reason:
        raise CannotInstall(reason)
    changes: list[Change] = []

    def path(relative: str) -> str:
        return os.path.join(root, relative)

    def add(what: str, make: Callable[[], None]) -> None:
        changes.append(Change(what, make))

    if not os.path.isfile(path(PROJECT_FILE)):
        config = config or detect.detect(root)["proposal"]
        add(f"Write {PROJECT_FILE}", lambda: write_json(path(PROJECT_FILE), config))
    else:
        try:
            config = json.loads(read_text(path(PROJECT_FILE)))
        except ValueError as error:
            raise CannotInstall(f"{PROJECT_FILE} is not valid JSON: {error}") from error
    lacks = project.missing_fields(config) if isinstance(config, dict) else f"{PROJECT_FILE} must hold an object."
    if lacks:
        raise CannotInstall(lacks)
    ignored = _ignored(root)
    if ignored:

        def ignore() -> None:
            text = read_text(path(".gitignore"))
            start = f"{text.rstrip()}\n\n" if text.strip() else ""
            write_text(
                path(".gitignore"),
                f"{start}# The workflow: its working files, and the links to it\n" + "\n".join(ignored) + "\n",
            )

        add(f"Add {len(ignored)} lines to .gitignore", ignore)
    for relative, target in links.wanted().items():
        if not links.leads_to(path(relative), target):
            add(f"Link {relative}", partial(_relink, path(relative), target))
    for relative in links.stale(root):
        add(f"Remove the old link {relative}", partial(links.remove_link, path(relative)))
    try:
        existing = json.loads(read_text(path(CLAUDE_SETTINGS)) or "{}")
    except ValueError as error:
        raise CannotInstall(f"{CLAUDE_SETTINGS} is not valid JSON: {error}") from error
    settings, added = merged_settings(existing)
    if added:
        add(f"Add to {CLAUDE_SETTINGS}: {'; '.join(added)}", lambda: write_json(path(CLAUDE_SETTINGS), settings))
    try:
        places = layout.from_config(config)
    except layout.LayoutError as error:
        raise CannotInstall(str(error)) from error
    documents = {places.path(name): template for name, template in DOCUMENTS.items()}
    if str(config.get("conventions", "")).endswith(".md"):
        documents[config["conventions"]] = "conventions.md"
    for relative, template in documents.items():
        if not os.path.isfile(path(relative)):
            text = read_text(os.path.join(TEMPLATES, template))
            add(f"Start {relative}", partial(write_text, path(relative), text))
    for relative in map(places.path, layout.FOLDERS):
        if not os.path.isdir(path(relative)):
            add(f"Make {relative}/", partial(write_text, path(f"{relative}/.gitkeep"), ""))
    if not os.path.isfile(path(STATE)):
        add("Start at the stage Milestone", lambda: state.write_state(root, state.State("Milestone")))
    return changes


def remove(root: str) -> None:
    """Takes the links out of the project. Everything else stays."""
    for relative in [*links.wanted(), *links.stale(root)]:
        full = os.path.join(root, relative)
        if links.is_link(full):
            links.remove_link(full)
            print(f"Removed the link {relative}")


def run(root: str, options) -> int:
    """The install command."""
    if options.remove:
        remove(root)
        print(f"{PROJECT_FILE}, {CLAUDE_SETTINGS}, and the documents are left as they are.")
        return 0
    config = None
    if options.config:
        try:
            config = json.loads(read_text(options.config))
        except ValueError as error:
            print(f"{options.config} is not valid JSON: {error}")
            return 2
    try:
        changes = plan(root, config)
        if not changes:
            print("Everything is in place and up to date.")
            return 0
        for change in changes:
            print(("Done: " if options.apply else "Would: ") + change.what)
            if options.apply:
                change.make()
    except (CannotInstall, links.Refused) as error:
        print(error)
        return 1
    if options.apply:
        print("\nInstalled. Check it with the doctor command, then commit what changed.")
    else:
        print("\nNothing was changed. Run it again with --apply to do this.")
    return 0
