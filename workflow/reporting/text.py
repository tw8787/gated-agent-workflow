"""The status as text, which `status` prints."""

import textwrap
from datetime import datetime

from workflow.reporting.estimate import format_duration
from workflow.reporting.status import seconds_since

BAR_WIDTH = 30
TEXT_WIDTH = 76


def _ago(since: str | None) -> str:
    seconds = int(max(seconds_since(since), 0)) if since else 0
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60}m"
    return f"{seconds // 60}m {seconds % 60:02d}s"


def as_text(status: dict) -> str:
    """The snapshot as a short text."""
    title = " / ".join(part for part in (status["project"], status["feature"]) if part)
    lines = [title, f"{status['phase']} (stage: {status['stage'] or 'not started'})"]
    progress = status["progress"]
    if progress:
        filled = BAR_WIDTH * progress["percent"] // 100
        bar = "#" * filled + "." * (BAR_WIDTH - filled)
        lines.append(f"[{bar}] {progress['done']} of {progress['total']} tasks")
    if status["state"] == "running":
        if status["waiting"]:
            until = datetime.fromisoformat(status["waiting"]["until"])
            lines.append(f"Paused for the usage limit. It goes on at about {until:%H:%M}.")
        elif status["estimate"]:
            lines.append(f"Left:  about {format_duration(status['estimate']['seconds'])} of building, without pauses")
        lines += ["", f"Now:   {status['activity']}"]
        run = status["run"]
        if run:
            again = f", attempt {run['attempt']}" if (run["attempt"] or 1) > 1 else ""
            lines.append(f"       {status['step']}   ({_ago(run['started'])}{again})")
    if status["last_result"]:
        lines += ["", f"Last:  {status['last_result']}"]
    request = status["request"]
    if request:
        lines += ["", f"Action required: {request['title']}"]
        lines += textwrap.wrap(request["message"], TEXT_WIDTH, initial_indent="  ", subsequent_indent="  ")
        if request["command"]:
            lines.append(f"  Then: {request['command']}")
    elif status["state"] == "running":
        lines += ["", "Nothing needs you."]
    return "\n".join(lines)
