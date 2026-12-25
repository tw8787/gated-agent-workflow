"""Which stage the work is at, and the only code that moves it.

move() checks the rules and what is on disk, then writes .workflow/state.json.
The pipeline calls it for its moves, and the stage command for a skill's. A
hook refuses every other write to that file.
"""

import os
import re
from dataclasses import dataclass, replace

from workflow import SCHEMA_VERSION
from workflow.core import layout, project, reviews, rules, settings
from workflow.core.files import changed_paths, current_branch, git_ok, read_json, read_text, write_json
from workflow.core.paths import REVIEWS, SPEC, STATE, TASKS
from workflow.reporting import events, requests


class Refused(Exception):
    """A move the rules do not allow, or a state that cannot be read."""


@dataclass(frozen=True)
class State:
    """The state file: the stage, and the feature and milestone documents being worked on."""

    stage: str
    feature: str = ""
    milestone: str = ""
    last_completed: str = ""
    note: str = ""


def read_state(root: str) -> State:
    """The state on disk."""
    found = read_json(os.path.join(root, STATE))
    if not found.get("stage"):
        raise Refused(f"{STATE} is missing or cannot be read.")
    names = State.__dataclass_fields__
    return State(**{name: str(value or "") for name, value in found.items() if name in names})


def write_state(root: str, state: State) -> None:
    """Writes the state file."""
    values = {name: getattr(state, name) for name in State.__dataclass_fields__}
    write_json(os.path.join(root, STATE), {"schema": SCHEMA_VERSION, **values})


def feature_branch(root: str, state: State) -> str:
    """The branch of the feature being worked on, or "" when none is picked."""
    return layout.load(root).branch_of("feature", state.feature)


def milestone_branch(root: str, state: State) -> str:
    """The branch of the milestone being worked on, or "" when none is picked."""
    return layout.load(root).branch_of("milestone", state.milestone)


def _merged_or_gone(root: str, branch: str, target: str) -> bool:
    """True when the branch is merged into the target, or deleted.

    `git branch -d` deletes only a merged branch, and -D is never used.
    """
    if not git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"):
        return True
    return git_ok(root, "merge-base", "--is-ancestor", branch, target)


def _new_constants(root: str) -> list[str]:
    """The names the spec's Constants table marks (new), in its order."""
    spec = read_text(os.path.join(root, SPEC))
    table = re.search(r"^## Constants[ \t]*$(.*?)(?=^## |\Z)", spec, re.MULTILINE | re.DOTALL)
    rows = re.findall(r"^\|([^|]*\(new\)[^|]*)\|", table.group(1), re.MULTILINE) if table else []
    return [name for row in rows for name in re.findall(r"`(\w+)`", row)]


def check(root: str, name: str, feature: str, milestone: str) -> str:
    """Returns "" when a move's check holds on disk, or why not. An unknown check fails."""
    tasks = read_text(os.path.join(root, TASKS))
    places = layout.load(root)
    feature_branch, milestone_branch = places.branch_of("feature", feature), places.branch_of("milestone", milestone)
    documents = {"milestone": places.path("milestones", milestone), "feature": places.path("features", feature)}
    main = settings.load(root).get("main_branch")

    def exists(relative: str) -> bool:
        return os.path.isfile(os.path.join(root, relative))

    def branch_exists(branch: str) -> bool:
        return bool(branch) and git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")

    if name == "milestone-file":
        return "" if milestone and exists(documents["milestone"]) else f"{documents['milestone']} does not exist"
    if name == "milestone-branch":
        return "" if branch_exists(milestone_branch) else f"the milestone branch '{milestone_branch}' does not exist"
    if name == "feature-file":
        return "" if feature and exists(documents["feature"]) else f"{documents['feature']} does not exist"
    if name == "feature-branch":
        return "" if branch_exists(feature_branch) else f"the feature branch '{feature_branch}' does not exist"
    if name == "spec-exists":
        return "" if exists(SPEC) else f"{SPEC} does not exist"
    if name == "tasks-exist":
        return "" if exists(TASKS) else f"{TASKS} does not exist"
    if name == "constants-in-tasks":  # a task run reads its own section, not the spec's Constants table
        missing = [constant for constant in _new_constants(root) if not re.search(rf"\b{constant}\b", tasks)]
        return f"no task names the spec's new constants {', '.join(missing)}" if missing else ""
    if name == "spec-and-tasks-deleted":
        if exists(SPEC) or exists(TASKS):
            return f"{SPEC} or {TASKS} still exists"
        return ""
    if name == "docs-committed":  # a change left in a document would block the first task, which did not make it
        changed = [path for path in changed_paths(root) if places.is_document(path)]
        return f"these documents are not committed: {', '.join(changed)}" if changed else ""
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
    if name == "spec-recheck-started":
        return "" if reviews.is_recheck(root, "spec") else "the changed spec has no recheck: run review recheck spec"
    if name == "documentation-verified":
        return "" if exists(f"{REVIEWS}/documentation/verified.json") else "the documentation is not verified"
    if name in ("spec-reviewed", "build-reviewed", "documentation-reviewed"):
        kind = name.removesuffix("-reviewed")
        if not reviews.is_finished(root, kind):
            return f"the review of the {kind} is not finished"
        changed = reviews.changed_since(root, kind)
        if not changed:
            return ""
        return (
            f"{', '.join(changed)} changed after the review of the {kind}, which no longer holds. Undo or commit the "
            f"change, run `reviews {kind} recheck`, and start the pipeline again: it checks only what changed"
        )
    if name == "no-open-questions-documentation":
        return (
            "the review of the documentation has open questions"
            if reviews.open_questions(root, "documentation")
            else ""
        )
    if name == "feature-branch-merged":
        if not feature_branch or not milestone_branch:
            return "no feature or milestone is picked"
        if _merged_or_gone(root, feature_branch, milestone_branch):
            return ""
        return f"the feature branch '{feature_branch}' is not merged into '{milestone_branch}'"
    if name == "milestone-merged-to-main":
        if not milestone_branch:
            return "no milestone is picked"
        if _merged_or_gone(root, milestone_branch, main):
            return ""
        return f"the milestone branch '{milestone_branch}' is not merged into {main}"
    if name == "release-tag":
        version_file = project.load(root).version_file
        version = project.load(root).version_on(root, main)
        if not version:
            return f"{main}'s {version_file} has no version"
        if version.endswith("-dev"):
            return f"{main} still carries the -dev version {version}"
        if git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/tags/v{version}"):
            return ""
        return f"the tag v{version} does not exist"
    return f"the rules name an unknown check '{name}'"


def _rules() -> dict:
    try:
        return rules.load()
    except rules.RulesError as error:
        raise Refused(f"The rules cannot be read: {error}.") from error


def move(root: str, destination: str, by: str) -> State:
    """Moves to a stage by a move the rules list for this mover ("pipeline" or "skill").

    Every check the move names must hold on disk. Raises Refused, writing
    nothing, when the move is not allowed.
    """
    state = read_state(root)
    exits = [rule for rule in _rules()["moves"] if rule["from"] == state.stage]
    rule = next((rule for rule in exits if rule["to"] == destination), None)
    if rule is None:
        targets = ", ".join(rule["to"] for rule in exits) or "none"
        raise Refused(f"There is no move from '{state.stage}' to '{destination}'. The moves from there are: {targets}.")
    if by not in rule["by"]:
        raise Refused(
            f"The move from '{state.stage}' to '{destination}' is made by the {' or the '.join(rule['by'])}, not by the {by}."
        )
    feature, milestone = state.feature, state.milestone
    checked_feature, checked_milestone = feature, milestone
    setter = rule.get("set", "")
    if setter == "milestone-from-branch":
        milestone = checked_milestone = layout.load(root).document_of(current_branch(root))
    elif setter == "feature-from-branch":
        feature = checked_feature = layout.load(root).document_of(current_branch(root))
    elif setter == "reset":  # its checks are about the milestone being released
        feature = milestone = ""
    elif setter:
        raise Refused(f"The rules name an unknown set rule '{setter}'.")
    failed = [reason for name in rule["checks"] if (reason := check(root, name, checked_feature, checked_milestone))]
    if failed:
        raise Refused(
            f"'{state.stage}' is not finished, so the work cannot move to '{destination}': {'; '.join(failed)}."
        )
    moved = State(destination, feature, milestone, rule.get("last_completed", state.stage), rule["note"])
    _save(root, state.stage, moved, by)
    return moved


def move_manually(root: str, destination: str, feature="", milestone="", last_completed="") -> State:
    """A move the user directs, to any stage. Recreates a missing state."""
    stages = _rules()["stages"]
    for stage in filter(None, (destination, last_completed)):
        if stage not in stages:
            raise Refused(f"'{stage}' is not a stage. The stages are: {', '.join(stages)}.")
    try:
        existing = read_state(root)
    except Refused:
        existing = State("")
    moved = replace(
        existing,
        stage=destination,
        feature=feature or existing.feature,
        milestone=milestone or existing.milestone,
        last_completed=last_completed or existing.last_completed,
        note="moved by the user",
    )
    _save(root, existing.stage, moved, "user")
    return moved


def _save(root: str, before: str, moved: State, by: str) -> None:
    write_state(root, moved)
    events.emit(root, "stage.changed", {"from": before, "to": moved.stage, "by": by})
    requests.close(root)  # whatever was asked for has been done
