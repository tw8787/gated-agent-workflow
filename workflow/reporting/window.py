"""The status for a person: one screen of text, redrawn until the work ends.

The first reader of the status API. It knows nothing the snapshot does not say.
"""

import os
import sys
import textwrap
import time

from workflow.core.desktop import process_name
from workflow.reporting.estimate import format_duration
from workflow.reporting.status import seconds_since, snapshot

BAR_WIDTH = 30
TEXT_WIDTH = 76
CLOSE_AFTER_SECONDS = 10


def _ago(since: str | None) -> str:
    seconds = int(max(seconds_since(since), 0)) if since else 0
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60}m"
    return f"{seconds // 60}m {seconds % 60:02d}s"


def as_text(status: dict) -> str:
    """The snapshot as a short text."""
    title = " / ".join(part for part in (status["project"], status["feature"]) if part)
    lines = [title, f"{status['stage'] or 'Not started'} - {status['state']}"]
    progress = status["progress"]
    if progress:
        filled = BAR_WIDTH * progress["percent"] // 100
        bar = "#" * filled + "." * (BAR_WIDTH - filled)
        lines.append(f"[{bar}] {progress['done']} of {progress['total']} tasks")
    if status["state"] == "running":
        if status["estimate"]:
            left = status["estimate"]
            about, low, high = (format_duration(left[name]) for name in ("seconds", "low", "high"))
            lines.append(f"Left:  about {about} ({low} to {high}) for {left['covers']}")
        lines += ["", f"Now:   {status['activity']}"]
        run = status["run"]
        if run:
            again = f", attempt {run['attempt']}" if (run["attempt"] or 1) > 1 else ""
            lines.append(f"       {status['step']}   ({_ago(run['started'])}{again})")
    if status["last_result"]:
        lines += ["", f"Last:  {status['last_result']}"]
    request = status["request"]
    if request:
        lines += ["", f"You are next: {request['title']}"]
        lines += textwrap.wrap(request["message"], TEXT_WIDTH, initial_indent="  ", subsequent_indent="  ")
        if request["command"]:
            lines.append(f"  Then: {request['command']}")
    elif status["state"] == "running":
        lines += ["", "Nothing needs you."]
    return "\n".join(lines)


def _draw(root: str, footer: str) -> None:
    text = as_text(snapshot(root))
    os.system("cls" if os.name == "nt" else "clear")
    print(f"{text}\n\n{footer}", flush=True)


def watch(root: str, interval: float = 3.0, owner: int = 0) -> None:
    """Redraws the status until Ctrl+C, or until the process that opened the window ends."""
    footer = "This window closes when the work ends." if owner else "Ctrl+C closes this; the work goes on."
    try:
        while not owner or process_name(owner):
            _draw(root, footer)
            time.sleep(interval)
        _draw(root, f"The work has stopped. This window closes in {CLOSE_AFTER_SECONDS} s.")
        time.sleep(CLOSE_AFTER_SECONDS)
    except KeyboardInterrupt:
        sys.exit(0)
