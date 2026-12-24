"""The rules in rules.json: where a skill or a command may run, and why one may not.

The hooks and the pipeline ask here, so a rule is read one way only. Whatever
cannot be read (the file, a condition, a stage) is a refusal, never a pass.
"""

import json
import os

from workflow import PACKAGE
from workflow.core import reviews
from workflow.core.files import read_text
from workflow.core.paths import SKILLS, STATE
from workflow.core.tasks import read_tasks

FILE = "workflow/rules.json"
SECTIONS = ("stages", "moves", "commands", "skills")


class RulesError(Exception):
    """The rules are missing, malformed, or name something unknown."""


def load() -> dict:
    """The parsed rules."""
    try:
        rules = json.loads(read_text(os.path.join(PACKAGE, "rules.json")))
    except ValueError as error:
        raise RulesError(f"{FILE} is not valid JSON: {error}") from error
    for section in SECTIONS:
        if section not in rules:
            raise RulesError(f"{FILE} has no '{section}'")
    return rules


def command_stages(command: str) -> list[str]:
    """The stages an unattended command may run at."""
    commands = load()["commands"]
    if command not in commands:
        raise RulesError(f"{FILE} lists no command '{command}'")
    return commands[command]


def holds(condition: str, root: str, last_completed: str) -> bool:
    """True when a condition holds on disk."""
    name, _, value = condition.partition(":")
    if name == "blocked-task":
        return any(task.status == "Blocked" for task in read_tasks(root))
    if name == "open-questions" and value in reviews.KINDS:
        return bool(reviews.open_questions(root, value))
    if name == "spec-recheck":
        return reviews.is_recheck(root, "spec") and not reviews.is_finished(root, "spec")
    if name == "last-completed":
        return last_completed == value
    raise RulesError(f"unknown condition '{condition}'")


def _where(entries: list) -> str:
    parts = []
    for entry in entries:
        stages = "any stage" if entry["stages"] == ["*"] else " or ".join(entry["stages"])
        parts.append(f"{stages} when {entry['when']}" if entry.get("when") else stages)
    return "; ".join(parts) or "nowhere"


def is_workflow_skill(root: str, name: str) -> bool:
    """True for a skill of this workflow. A project's own skills are not its business."""
    name = name.strip().lstrip("/")
    if not name or not os.path.isdir(os.path.join(root, SKILLS, name)):
        return False
    return os.path.isdir(os.path.join(os.path.dirname(PACKAGE), "skills", name))


def refusal(root: str, skill: str, state, unattended: bool) -> str:
    """Why a skill may not run now, or "". state is None when the project has none."""
    try:
        rules = load()
        entry = rules["skills"].get(skill)
        if entry is None:
            return f"{skill} has no entry in {FILE}, so it runs nowhere."
        if state is None:
            if skill in rules.get("allowed_without_state", []):
                return ""
            return f"{STATE} is missing, so {skill} cannot run. Recreate the state first."
        if state.stage not in rules["stages"]:
            return f"{STATE} names the stage '{state.stage}', which {FILE} does not list."
        entries = entry["unattended" if unattended else "invoke"]
        for one in entries:
            if state.stage not in one["stages"] and "*" not in one["stages"]:
                continue
            if not one.get("when") or holds(one["when"], root, state.last_completed):
                return ""
        who = "an unattended run may use it" if unattended else "it runs"
        return (
            f"{skill} cannot run at the stage '{state.stage}': {who} only at {_where(entries)}. "
            "The stage and the rules are not to be worked around. Stop and tell the user."
        )
    except (RulesError, KeyError, TypeError) as error:
        return f"the rules cannot be read ({error}), so no workflow skill may run."
