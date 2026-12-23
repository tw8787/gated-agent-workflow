"""The state rules (.claude/workflow/state-rules.json) and the state file (.state.md).

move() is the only code that takes the state from node to node: the chain calls
it for its moves, and set_state.py (run by the update-state skill) for the
skills' moves. A hook refuses every other write to the state file.
"""

import json
import os
import re
from dataclasses import dataclass, replace

import project
from files import current_branch, git, git_ok, read_text, write_text

RULES_FILE = ".claude/workflow/state-rules.json"
STATE_FILE = ".state.md"
NOT_PICKED = "not yet picked"


class Refused(Exception):
    """A move the rules do not allow, or rules that cannot be read."""


@dataclass(frozen=True)
class State:
    """The fields of the state file."""

    node: str
    scope: str
    milestone: str
    last_completed: str
    detail: str


def load_rules(root: str) -> dict:
    """Returns the parsed rules. Raises Refused when they are missing or malformed."""
    text = read_text(os.path.join(root, RULES_FILE))
    if not text:
        raise Refused(f"The state rules are missing: {RULES_FILE}.")
    try:
        rules = json.loads(text)
    except ValueError as error:
        raise Refused(f"The state rules are not valid JSON: {error}") from error
    for field in ("nodes", "moves", "loops", "skills"):
        if field not in rules:
            raise Refused(f"The state rules have no '{field}'.")
    return rules


def loop_nodes(root: str, loop: str) -> list[str]:
    """The nodes a loop may run at."""
    loops = load_rules(root)["loops"]
    if loop not in loops:
        raise Refused(f"The state rules list no loop '{loop}'.")
    return loops[loop]


def read_state(root: str) -> State:
    """Returns the state. Raises Refused when the file is missing."""
    path = os.path.join(root, STATE_FILE)
    if not os.path.isfile(path):
        raise Refused(f"{STATE_FILE} is missing.")
    text = read_text(path)

    def field(pattern: str) -> str:
        found = re.search(pattern, text, re.MULTILINE)
        return found.group(1).strip() if found else ""

    return State(
        node=field(r"^Current node:[ \t]*(.+)$"),
        scope=field(r"^Scope:[ \t]*(.+)$"),
        milestone=field(r"^Milestone:[ \t]*(.+)$"),
        last_completed=field(r"^Last completed:[ \t]*(.+)$"),
        detail=field(r"^Last completed:.*\n  - (.+)$"),
    )


def branch_of(document: str) -> str:
    """The branch named after a scope or milestone file, or "" when none is picked."""
    return "" if document in ("", NOT_PICKED) else document.removesuffix(".md")


def _merged_or_gone(root: str, branch: str, target: str) -> bool:
    """True when the branch is merged into the target, or deleted.

    `git branch -d` deletes only a merged branch, and -D is never used.
    """
    if not git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"):
        return True
    return git_ok(root, "merge-base", "--is-ancestor", branch, target)


def check(root: str, name: str, scope: str, milestone: str) -> str:
    """Returns "" when a move's check holds on disk, or why not. An unknown check fails."""
    current = os.path.join(root, "current")
    kanban = read_text(os.path.join(current, "kanban.md"))
    scope_branch, milestone_branch = branch_of(scope), branch_of(milestone)

    def exists(relative: str) -> bool:
        return os.path.isfile(os.path.join(root, relative))

    def branch_exists(branch: str) -> bool:
        return bool(branch) and git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")

    if name == "milestone-file":
        return "" if exists(f"docs/milestones/{milestone}") else f"docs/milestones/{milestone} does not exist"
    if name == "milestone-branch":
        return "" if branch_exists(milestone_branch) else f"the milestone branch '{milestone_branch}' does not exist"
    if name == "scope-file":
        return "" if exists(f"docs/scopes/{scope}") else f"docs/scopes/{scope} does not exist"
    if name == "scope-branch":
        return "" if branch_exists(scope_branch) else f"the scope branch '{scope_branch}' does not exist"
    if name == "prd-exists":
        return "" if exists("current/prd.md") else "current/prd.md does not exist"
    if name == "kanban-exists":
        return "" if exists("current/kanban.md") else "current/kanban.md does not exist"
    if name == "prd-and-kanban-deleted":
        if exists("current/prd.md") or exists("current/kanban.md"):
            return "current/prd.md or current/kanban.md still exists"
        return ""
    if name == "decisions-committed":
        changes = git(root, "status", "--porcelain", "--", "docs/decisions.md").strip()
        return "docs/decisions.md has uncommitted changes" if changes else ""
    if name == "all-cards-done":
        statuses = re.findall(r"^- Status: (.+?)[ \t]*$", kanban, re.MULTILINE)
        if not statuses:
            return "the kanban has no cards"
        still_open = [status for status in statuses if status != "Done"]
        return f"{len(still_open)} card(s) are not Done" if still_open else ""
    if name == "a-card-to-do":
        if re.search(r"^- Status: To do[ \t]*$", kanban, re.MULTILINE):
            return ""
        return "no card is To do: a Minor update returns its cards to To do"
    if name == "prd-recheck-seeded":
        if exists("current/critic/prd/recheck-base.md"):
            return ""
        return "current/critic/prd/recheck-base.md does not exist: a Major update seeds the PRD recheck"
    if name == "documentation-verified":
        if exists("current/critic/documentation/verified"):
            return ""
        return "the Documentation is not verified (no current/critic/documentation/verified)"
    if name == "documentation-loop-done":
        return "" if exists("current/critic/documentation/done") else "the Documentation critic loop is not done"
    if name == "no-open-calls-documentation":
        calls = read_text(os.path.join(current, "critic", "documentation", "open-calls.md"))
        return "the Documentation critic holds open calls" if re.search(r"^- ", calls, re.MULTILINE) else ""
    if name == "scope-branch-merged":
        if not scope_branch or not milestone_branch:
            return "no scope or milestone is picked"
        if _merged_or_gone(root, scope_branch, milestone_branch):
            return ""
        return f"the scope branch '{scope_branch}' is not merged into '{milestone_branch}'"
    if name == "milestone-merged-to-main":
        if not milestone_branch:
            return "no milestone is picked"
        if _merged_or_gone(root, milestone_branch, "main"):
            return ""
        return f"the milestone branch '{milestone_branch}' is not merged into main"
    if name == "release-tag":
        version_file = project.load(root).version_file
        version = project.load(root).version_on(root, "main")
        if not version:
            return f"main's {version_file} has no version"
        if version.endswith("-dev"):
            return f"main still carries the -dev version {version}"
        if git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/tags/v{version}"):
            return ""
        return f"the tag v{version} does not exist"
    return f"the state rules name an unknown check '{name}'"


def write_state(root: str, state: State) -> None:
    """Writes the state file in its fixed format, with the card list read from disk."""
    prd = os.path.isfile(os.path.join(root, "current", "prd.md"))
    kanban_path = os.path.join(root, "current", "kanban.md")
    deleted = state.node == "Implementation Done"
    gone = "deleted after Documentation"
    lines = [
        "# State — where we are in the workflow graph",
        "",
        f"Current node: {state.node}",
        f"Scope: {state.scope}",
        f"Milestone: {state.milestone}",
        "",
        "PRD: " + ("exists — current/prd.md" if prd else gone if deleted else "not yet written"),
    ]
    if os.path.isfile(kanban_path):
        lines.append("Kanban: exists — current/kanban.md")
        pattern = r"^### (card-\d+-[a-z0-9-]+):.*?^- Status: ([^\n]+)"
        for card, status in re.findall(pattern, read_text(kanban_path), re.MULTILINE | re.DOTALL):
            lines.append(f"  - {card}: {status.split(' - ')[0].strip()}")
    else:
        lines.append("Kanban: " + (gone if deleted else "not yet created"))
    lines += ["", f"Last completed: {state.last_completed}", f"  - {state.detail}", ""]
    write_text(os.path.join(root, STATE_FILE), "\n".join(lines))


def move(root: str, destination: str, by: str) -> State:
    """Moves the state by a move the rules list for this mover ("chain" or "skill").

    Every check the move names must hold on disk. Raises Refused, writing
    nothing, when the move is not allowed. Returns the new state.
    """
    rules = load_rules(root)
    state = read_state(root)
    exits = [rule for rule in rules["moves"] if rule["from"] == state.node]
    rule = next((rule for rule in exits if rule["to"] == destination), None)
    if rule is None:
        targets = ", ".join(rule["to"] for rule in exits) or "none"
        raise Refused(
            f"Refused: the state rules have no move from '{state.node}' to '{destination}'. "
            f"From '{state.node}' the moves are: {targets}."
        )
    if by not in rule["by"]:
        raise Refused(
            f"Refused: the move from '{state.node}' to '{destination}' is made by "
            f"{' or '.join(rule['by'])}, not by the {by}."
        )
    scope, milestone = state.scope, state.milestone
    checked_scope, checked_milestone = scope, milestone
    setter = rule.get("set", "")
    if setter == "milestone-from-branch":
        milestone = checked_milestone = f"{current_branch(root)}.md"
    elif setter == "scope-from-branch":
        scope = checked_scope = f"{current_branch(root)}.md"
    elif setter == "reset":  # its checks are about the milestone being released
        scope = milestone = NOT_PICKED
    elif setter:
        raise Refused(f"Refused: the state rules name an unknown set rule '{setter}'.")
    failed = []
    for name in rule["checks"]:
        reason = check(root, name, checked_scope, checked_milestone)
        if reason:
            failed.append(f"{name}: {reason}")
    if failed:
        raise Refused(
            f"Refused: '{state.node}' is not finished, so the state cannot move to '{destination}'. "
            f"{'; '.join(failed)}."
        )
    moved = State(destination, scope, milestone, rule.get("last_completed", state.node), rule["sub_line"])
    write_state(root, moved)
    return moved


def move_manually(root: str, destination: str, scope="", milestone="", last_completed="", detail="") -> State:
    """A move the user directs: any listed node. Recreates a missing state file."""
    nodes = load_rules(root)["nodes"]
    if destination not in nodes:
        raise Refused(f"Refused: '{destination}' is not a node in the state rules: {', '.join(nodes)}.")
    try:
        existing = read_state(root)
    except Refused:
        if not (scope and milestone and last_completed):
            raise Refused(
                f"Refused: {STATE_FILE} is missing, so a manual move needs --scope, --milestone, and "
                f"--last-completed (use '{NOT_PICKED}' and 'none' where they apply)."
            ) from None
        existing = State("", scope, milestone, last_completed, "")
    if last_completed and last_completed != "none" and last_completed not in nodes:
        raise Refused(f"Refused: Last completed '{last_completed}' is not a node in the state rules.")
    kept_detail = "" if last_completed else existing.detail
    moved = replace(
        existing,
        node=destination,
        scope=scope or existing.scope,
        milestone=milestone or existing.milestone,
        last_completed=last_completed or existing.last_completed,
        detail=detail or kept_detail or "moved by the user",
    )
    write_state(root, moved)
    return moved


def refresh(root: str) -> None:
    """Rewrites the state file with the card list as it is on disk now. No field changes."""
    write_state(root, read_state(root))
