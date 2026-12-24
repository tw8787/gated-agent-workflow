"""The state rules (.claude/workflow/state-rules.json) and the state file (.workflow/state.md).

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
STATE_FILE = ".workflow/state.md"
NOT_PICKED = "not yet picked"


class Refused(Exception):
    """A move the rules do not allow, or rules that cannot be read."""


@dataclass(frozen=True)
class State:
    """The fields of the state file."""

    node: str
    feature: str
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
        feature=field(r"^Feature:[ \t]*(.+)$"),
        milestone=field(r"^Milestone:[ \t]*(.+)$"),
        last_completed=field(r"^Last completed:[ \t]*(.+)$"),
        detail=field(r"^Last completed:.*\n  - (.+)$"),
    )


def branch_of(document: str) -> str:
    """The branch named after a feature or milestone file, or "" when none is picked."""
    return "" if document in ("", NOT_PICKED) else document.removesuffix(".md")


def _merged_or_gone(root: str, branch: str, target: str) -> bool:
    """True when the branch is merged into the target, or deleted.

    `git branch -d` deletes only a merged branch, and -D is never used.
    """
    if not git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"):
        return True
    return git_ok(root, "merge-base", "--is-ancestor", branch, target)


def _new_constants(root: str) -> list[str]:
    """The names the spec's Constants table marks (new), in its order."""
    spec = read_text(os.path.join(root, ".workflow", "spec.md"))
    table = re.search(r"^## Constants[ \t]*$(.*?)(?=^## |\Z)", spec, re.MULTILINE | re.DOTALL)
    rows = re.findall(r"^\|([^|]*\(new\)[^|]*)\|", table.group(1), re.MULTILINE) if table else []
    return [name for row in rows for name in re.findall(r"`(\w+)`", row)]


def check(root: str, name: str, feature: str, milestone: str) -> str:
    """Returns "" when a move's check holds on disk, or why not. An unknown check fails."""
    current = os.path.join(root, ".workflow")
    tasks = read_text(os.path.join(current, "tasks.md"))
    feature_branch, milestone_branch = branch_of(feature), branch_of(milestone)

    def exists(relative: str) -> bool:
        return os.path.isfile(os.path.join(root, relative))

    def branch_exists(branch: str) -> bool:
        return bool(branch) and git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")

    if name == "milestone-file":
        return "" if exists(f"docs/milestones/{milestone}") else f"docs/milestones/{milestone} does not exist"
    if name == "milestone-branch":
        return "" if branch_exists(milestone_branch) else f"the milestone branch '{milestone_branch}' does not exist"
    if name == "feature-file":
        return "" if exists(f"docs/features/{feature}") else f"docs/features/{feature} does not exist"
    if name == "feature-branch":
        return "" if branch_exists(feature_branch) else f"the feature branch '{feature_branch}' does not exist"
    if name == "spec-exists":
        return "" if exists(".workflow/spec.md") else ".workflow/spec.md does not exist"
    if name == "tasks-exist":
        return "" if exists(".workflow/tasks.md") else ".workflow/tasks.md does not exist"
    if name == "constants-in-tasks":  # a task run reads its own section, not the spec's Constants table
        missing = [constant for constant in _new_constants(root) if not re.search(rf"\b{constant}\b", tasks)]
        return f"no task names the spec's new constants {', '.join(missing)}" if missing else ""
    if name == "spec-and-tasks-deleted":
        if exists(".workflow/spec.md") or exists(".workflow/tasks.md"):
            return ".workflow/spec.md or .workflow/tasks.md still exists"
        return ""
    if name == "docs-committed":  # a change left in docs/ would block the first task, which did not make it
        changed = [line[3:] for line in git(root, "status", "--porcelain", "--", "docs").splitlines()]
        return f"docs/ has uncommitted changes: {', '.join(changed)}" if changed else ""
    if name == "all-tasks-done":
        statuses = re.findall(r"^- Status: (.+?)[ \t]*$", tasks, re.MULTILINE)
        if not statuses:
            return "the task list has no tasks"
        still_open = [status for status in statuses if status != "Done"]
        return f"{len(still_open)} task(s) are not Done" if still_open else ""
    if name == "a-task-to-do":
        if re.search(r"^- Status: To do[ \t]*$", tasks, re.MULTILINE):
            return ""
        return "no task is To do: a Minor update returns its tasks to To do"
    if name == "spec-recheck-seeded":
        if exists(".workflow/critic/spec/recheck-base.md"):
            return ""
        return ".workflow/critic/spec/recheck-base.md does not exist: a Major update seeds the spec recheck"
    if name == "documentation-verified":
        if exists(".workflow/critic/documentation/verified"):
            return ""
        return "the Documentation is not verified (no .workflow/critic/documentation/verified)"
    if name in ("spec-loop-done", "implementation-loop-done"):
        loop = name.removesuffix("-loop-done")
        return "" if exists(f".workflow/critic/{loop}/done") else f"the {loop} critic loop is not done"
    if name == "documentation-loop-done":
        return "" if exists(".workflow/critic/documentation/done") else "the Documentation critic loop is not done"
    if name == "no-open-calls-documentation":
        calls = read_text(os.path.join(current, "critic", "documentation", "open-calls.md"))
        return "the Documentation critic holds open calls" if re.search(r"^- ", calls, re.MULTILINE) else ""
    if name == "feature-branch-merged":
        if not feature_branch or not milestone_branch:
            return "no feature or milestone is picked"
        if _merged_or_gone(root, feature_branch, milestone_branch):
            return ""
        return f"the feature branch '{feature_branch}' is not merged into '{milestone_branch}'"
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
    """Writes the state file in its fixed format, with the task list read from disk."""
    spec = os.path.isfile(os.path.join(root, ".workflow", "spec.md"))
    tasks_path = os.path.join(root, ".workflow", "tasks.md")
    deleted = state.node == "Implementation Done"
    gone = "deleted after Documentation"
    lines = [
        "# State — where we are in the workflow graph",
        "",
        f"Current node: {state.node}",
        f"Feature: {state.feature}",
        f"Milestone: {state.milestone}",
        "",
        "Spec: " + ("exists — .workflow/spec.md" if spec else gone if deleted else "not yet written"),
    ]
    if os.path.isfile(tasks_path):
        lines.append("Tasks: exists — .workflow/tasks.md")
        pattern = r"^### (task-\d+-[a-z0-9-]+):.*?^- Status: ([^\n]+)"
        for task, status in re.findall(pattern, read_text(tasks_path), re.MULTILINE | re.DOTALL):
            lines.append(f"  - {task}: {status.split(' - ')[0].strip()}")
    else:
        lines.append("Tasks: " + (gone if deleted else "not yet created"))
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
    feature, milestone = state.feature, state.milestone
    checked_feature, checked_milestone = feature, milestone
    setter = rule.get("set", "")
    if setter == "milestone-from-branch":
        milestone = checked_milestone = f"{current_branch(root)}.md"
    elif setter == "feature-from-branch":
        feature = checked_feature = f"{current_branch(root)}.md"
    elif setter == "reset":  # its checks are about the milestone being released
        feature = milestone = NOT_PICKED
    elif setter:
        raise Refused(f"Refused: the state rules name an unknown set rule '{setter}'.")
    failed = []
    for name in rule["checks"]:
        reason = check(root, name, checked_feature, checked_milestone)
        if reason:
            failed.append(f"{name}: {reason}")
    if failed:
        raise Refused(
            f"Refused: '{state.node}' is not finished, so the state cannot move to '{destination}'. "
            f"{'; '.join(failed)}."
        )
    moved = State(destination, feature, milestone, rule.get("last_completed", state.node), rule["sub_line"])
    write_state(root, moved)
    return moved


def move_manually(root: str, destination: str, feature="", milestone="", last_completed="", detail="") -> State:
    """A move the user directs: any listed node. Recreates a missing state file."""
    nodes = load_rules(root)["nodes"]
    if destination not in nodes:
        raise Refused(f"Refused: '{destination}' is not a node in the state rules: {', '.join(nodes)}.")
    try:
        existing = read_state(root)
    except Refused:
        if not (feature and milestone and last_completed):
            raise Refused(
                f"Refused: {STATE_FILE} is missing, so a manual move needs --feature, --milestone, and "
                f"--last-completed (use '{NOT_PICKED}' and 'none' where they apply)."
            ) from None
        existing = State("", feature, milestone, last_completed, "")
    if last_completed and last_completed != "none" and last_completed not in nodes:
        raise Refused(f"Refused: Last completed '{last_completed}' is not a node in the state rules.")
    kept_detail = "" if last_completed else existing.detail
    moved = replace(
        existing,
        node=destination,
        feature=feature or existing.feature,
        milestone=milestone or existing.milestone,
        last_completed=last_completed or existing.last_completed,
        detail=detail or kept_detail or "moved by the user",
    )
    write_state(root, moved)
    return moved


def refresh(root: str) -> None:
    """Rewrites the state file with the task list as it is on disk now. No field changes."""
    write_state(root, read_state(root))
