"""The status: one object that says where the work is, what runs, and who is next.

`status --json` prints it. Everything the status window shows comes from here,
so another front end can show the same. docs/status-api.md describes it, and
schemas/status.schema.json gives its shape.
"""

import os
from datetime import datetime

from workflow import SCHEMA_VERSION
from workflow.core import desktop, project, state
from workflow.core.files import read_text
from workflow.core.paths import LOCK
from workflow.core.tasks import read_tasks
from workflow.reporting import activity, estimate, events, phase, requests


def lock_owner(root: str) -> int:
    """The process that holds the lock, or 0 when none that still runs does."""
    text = read_text(os.path.join(root, LOCK))
    owner = int(text.split()[0]) if text.split() and text.split()[0].isdigit() else 0
    return owner if owner and "py" in desktop.process_name(owner) else 0


def seconds_since(time: str) -> float:
    """Seconds from a logged time until now."""
    return (datetime.now().astimezone() - datetime.fromisoformat(time)).total_seconds()


def _estimate(root: str, current: dict, running: bool) -> dict | None:
    left = [task for task in read_tasks(root) if task.status != "Done"]
    if not left:
        return None
    rate = estimate.seconds_per_unit(root)
    seconds = rate * sum(estimate.units(task) for task in left)
    mine = next((task for task in left if task.id == current.get("task")), None)
    if running and mine and current.get("task_started"):
        # A task past its own estimate is still running: never count below a quarter of it.
        share = rate * estimate.units(mine)
        seconds -= min(seconds_since(current["task_started"]), share * 0.75)
    return {
        "seconds": round(seconds),
        "low": round(seconds * estimate.LOW),
        "high": round(seconds * estimate.HIGH),
        "covers": "the tasks that are left, not the review after them",
    }


def snapshot(root: str) -> dict:
    """The status now."""
    current = activity.read(root)
    request = requests.current(root)
    running = bool(lock_owner(root))
    try:
        where = state.read_state(root)
    except state.Refused:
        where = state.State("")
    try:
        name = project.load(root).name
    except project.ConfigError:
        name = os.path.basename(os.path.abspath(root))
    tasks = read_tasks(root)
    done = sum(task.status == "Done" for task in tasks)
    run = {key: current.get(f"run_{key}") for key in ("label", "kind", "model", "started", "attempt")}
    return {
        "schema": SCHEMA_VERSION,
        "project": name,
        "stage": where.stage,
        "feature": where.feature.removesuffix(".md"),
        "milestone": where.milestone.removesuffix(".md"),
        "state": "running" if running else "waiting" if request else "idle",
        "phase": phase.describe(root, where, current.get("doing", ""), running, bool(request)),
        "steps": phase.steps(where, running),
        "waiting": current.get("waiting") if running else None,
        "activity": current.get("activity", "") if running else "",
        "step": current.get("step", "") if running else "",
        "run": run if running and run["label"] else None,
        "tasks": [{"id": task.id, "title": task.goal, "status": task.status} for task in tasks],
        "progress": {"done": done, "total": len(tasks), "percent": 100 * done // len(tasks)} if tasks else None,
        "estimate": _estimate(root, current, running),
        "last_result": current.get("last_result", ""),
        "request": request,
        "updated": current.get("updated") or events.now(),
    }
