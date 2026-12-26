"""The status as text, which `status` prints."""

import textwrap
from datetime import datetime

from workflow.reporting.estimate import format_duration
from workflow.reporting.status import seconds_since

BAR_WIDTH = 30
TEXT_WIDTH = 76
MARKS = {"done": "x", "current": ">", "todo": " ", "optional": " "}


def _ago(since: str) -> str:
    seconds = int(max(seconds_since(since), 0))
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60}m"
    return f"{seconds // 60}m {seconds % 60:02d}s"


def usual_text(usual: dict | None) -> str:
    """ "usually 8 to 22 min", or "" when it is not known."""
    if not usual:
        return ""
    low, high = max(round(usual["low"] / 60), 1), max(round(usual["high"] / 60), 1)
    return f"usually {low} min" if low == high else f"usually {low} to {high} min"


def _bar(done: int, total: int, what: str) -> str:
    filled = BAR_WIDTH * done // total
    return f"[{'#' * filled}{'.' * (BAR_WIDTH - filled)}] {done} of {total} {what}"


def _active(one: dict) -> str:
    times = [
        _ago(one["started"]),
        usual_text(one["usual"]),
        f"attempt {one['attempt']}" if (one["attempt"] or 1) > 1 else "",
    ]
    return f"{one['doing']}   ({', '.join(part for part in times if part)})"


def _parts(status: dict) -> list[str]:
    parts = status["parts"]
    if not parts:
        return []
    if status["stage"] == "Feature Closed":  # its number of parts is known, so it can be counted
        return [_bar(sum(one["state"] == "done" for one in parts), len(parts), "parts")]
    lines = []
    for one in parts:
        note = format_duration(one["seconds"]) if one["seconds"] else ""
        note = "only if needed" if one["state"] == "optional" else note
        lines.append(f"[{MARKS[one['state']]}] {one['name']:<28}{note}".rstrip())
    return lines


def as_text(status: dict) -> str:
    """The snapshot as a short text."""
    title = " / ".join(part for part in (status["project"], status["feature"]) if part)
    lines = [title, f"{status['summary']} (stage: {status['stage'] or 'not started'})"]
    tasks = status["tasks"]
    if tasks:
        lines.append(_bar(sum(one["state"] == "done" for one in tasks), len(tasks), "tasks"))
    lines += _parts(status)
    if status["pause"]:
        until = datetime.fromisoformat(status["pause"]["until"])
        lines.append(f"Paused for the usage limit. It goes on at about {until:%H:%M}.")
    elif status["estimate"]:
        found = {name: format_duration(seconds) for name, seconds in status["estimate"].items()}
        lines.append(f"Left:  about {found['seconds']} ({found['low']} to {found['high']}), without pauses")
    if status["active"]:
        current = next((one["title"] for one in tasks if one["id"] == status["active"][0]["task"]), "")
        current = current or next((one["name"] for one in status["parts"] if one["state"] == "current"), "")
        lines += ["", f"Now:   {current}", *(f"       {_active(one)}" for one in status["active"])]
    cut, request = status["cut_off"], status["request"]
    if cut:
        at = (
            next((one["name"] for one in status["parts"] if one["state"] == "current"), "")
            or cut["task"]
            or cut["step"]
        )
        lines += ["", f"Cut off at {cut['last_seen'][11:16]}{f' during: {at}' if at else ''}. Finished work is kept."]
        lines.append(f"  To go on: {cut['continue_with']}")
    elif request:
        lines += ["", f"Action required: {request['title']}"]
        lines += textwrap.wrap(request["message"], TEXT_WIDTH, initial_indent="  ", subsequent_indent="  ")
        if request["command"]:
            lines.append(f"  Then: {request['command']}")
    elif status["state"] in ("running", "paused"):
        lines += ["", "Nothing needs you."]
    return "\n".join(lines)
