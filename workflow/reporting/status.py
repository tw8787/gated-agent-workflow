"""The status: one object that says where the work is, what runs, and who is next.

`status --json` prints it. Everything the status window shows comes from here,
so another front end can show the same. docs/status-api.md describes it, and
schemas/status.schema.json gives its shape.
"""

import os
from datetime import datetime

from workflow import API_VERSION, VERSION
from workflow.core import desktop, project
from workflow.core.files import read_text
from workflow.core.paths import LOCK
from workflow.core.tasks import read_tasks
from workflow.reporting import activity, cut_off, estimate, events, parts, phase, requests

TASK_STATES = {"To do": "todo", "In progress": "in_progress", "Done": "done", "Blocked": "blocked"}
WITHOUT_WORK = {"needs_user": "Waiting for you", "cut_off": "The work was cut off", "idle": "Nothing is running"}


def lock_owner(root: str) -> int:
    """The process that holds the lock, or 0 when none that still runs does."""
    text = read_text(os.path.join(root, LOCK))
    owner = int(text.split()[0]) if text.split() and text.split()[0].isdigit() else 0
    return owner if owner and "py" in desktop.process_name(owner) else 0


def seconds_since(time: str) -> float:
    """Seconds from a logged time until now."""
    return (datetime.now().astimezone() - datetime.fromisoformat(time)).total_seconds()


def _estimate(root: str, log: list[dict], current: dict, stage: str | None) -> dict | None:
    if stage == "Feature Closed":
        started = [one["started"] for one in current.get("active", {}).values()]
        return parts.left_of_release_check(root, log, seconds_since(min(started)) if started else 0)
    left = [task for task in read_tasks(root) if task.status != "Done"]
    if not left:
        return None
    rate = estimate.rate_of(log)
    seconds = rate * sum(estimate.units(task) for task in left)
    mine = next((task for task in left if task.id == current.get("task")), None)
    if mine and current.get("task_started"):
        # A task past its own estimate is still running: never count below a quarter of it.
        share = rate * estimate.units(mine)
        seconds -= min(seconds_since(current["task_started"]), share * 0.75)
    return estimate.around(seconds)


def _active(log: list[dict], current: dict) -> list[dict]:
    """The agents and the test runs at work, oldest first."""
    found = []
    for key, one in current.get("active", {}).items():
        known = {name: one.get(name) for name in ("type", "step", "task", "look", "model", "attempt", "started")}
        found.append({"id": key, **known, "doing": one["doing"], "usual": estimate.usual(log, one["step"])})
    return sorted(found, key=lambda one: one["started"])


def snapshot(root: str) -> dict:
    """The status now."""
    current, request, log, where = activity.read(root), requests.current(root), events.read(root), events.place(root)
    works, stage = bool(lock_owner(root)), where["stage"]
    cut = None if works else cut_off.find(log, current)
    pause = current.get("pause") if works else None
    state = "paused" if pause else "running" if works else "cut_off" if cut else "needs_user" if request else "idle"
    try:
        name = project.load(root).name
    except project.ConfigError:
        name = os.path.basename(os.path.abspath(root))
    checklist = []
    if works or cut:
        closed = stage == "Feature Closed"
        checklist = parts.of_release_check(root, log) if closed else parts.of_feature(log, stage, current)
    return {
        "schema": API_VERSION,
        "workflow": VERSION,
        "project": name,
        **where,
        "state": state,
        "summary": WITHOUT_WORK.get(state) or phase.describe(root, stage, current.get("doing", "")),
        "steps": phase.steps(stage, works),
        "parts": checklist,
        "tasks": [
            {"id": task.id, "title": task.goal, "state": TASK_STATES.get(task.status, "unknown")}
            for task in read_tasks(root)
        ],
        "active": _active(log, current) if works else [],
        "estimate": _estimate(root, log, current, stage) if works else None,
        "pause": pause,
        "cut_off": cut,
        "request": request,
        "updated": current.get("updated") or events.now(),
    }
