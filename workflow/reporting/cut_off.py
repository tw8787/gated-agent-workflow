"""Work that ended without saying so: the session closed, the computer restarted, or a program stopped it."""

from workflow.reporting import activity, events

CONTINUE = {"feature": "python .claude/workflow run", "release_check": "/release-check"}


def find(log: list[dict], doing: dict) -> dict | None:
    """What was cut off, or None. doing is the last activity. Ask only while nothing runs."""
    ends = [one for one in log if one["type"] in ("pipeline.started", "pipeline.stopped", "pipeline.cut_off")]
    if not ends or ends[-1]["type"] != "pipeline.started":
        return None
    active = list(doing.get("active", {}).values())
    first = active[0] if active else {}
    work = ends[-1]["data"]["work"]
    return {
        "work": work,
        "step": first.get("step"),
        "task": first.get("task"),
        "look": first.get("look"),
        "last_seen": doing.get("updated") or ends[-1]["time"],
        "continue_with": CONTINUE[work],
    }


def record(root: str) -> None:
    """Logs it, before new work starts."""
    found = find(events.read(root), activity.read(root))
    if found:
        events.emit(root, "pipeline.cut_off", {key: one for key, one in found.items() if key != "continue_with"})
