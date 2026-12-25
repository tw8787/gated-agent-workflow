"""Where the workflow keeps its files in a project."""

import os

FOLDER = ".workflow"
STATE = f"{FOLDER}/state.json"
SPEC = f"{FOLDER}/spec.md"
TASKS = f"{FOLDER}/tasks.md"
HANDOFF = f"{FOLDER}/handoff-note.md"
PASSING_TESTS = f"{FOLDER}/passing-tests.json"
PLAN_COPY = f"{FOLDER}/plan-before-run.json"
CHANGED_PLAN = f"{FOLDER}/changed-plan"
COMMIT_PLAN = f"{FOLDER}/commit-plan.json"
REQUEST = f"{FOLDER}/request.json"
LOCK = f"{FOLDER}/pipeline.lock"
REVIEWS = f"{FOLDER}/reviews"
RELEASE_CHECK = f"{FOLDER}/release-check"
LOGS = f"{FOLDER}/logs"
ACTIVITY = f"{LOGS}/activity.json"
EVENTS = f"{LOGS}/events.jsonl"
RUNNING = f"{LOGS}/running"
WINDOW = f"{LOGS}/window.pid"
PERSONAL_SETTINGS = f"{FOLDER}/settings.json"
PROJECT_FILE = "workflow.json"
SKILLS = ".claude/skills"


def skill(name: str, file: str = "SKILL.md") -> str:
    """A skill's file, relative to the project."""
    return f"{SKILLS}/{name}/{file}"


def under(root: str, relative: str) -> str:
    """An absolute path in the project."""
    return os.path.join(root, relative)
