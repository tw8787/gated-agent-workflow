"""Shows the unattended work live, from .workflow/logs/status.json.

The chain and the release check open it in its own window, which closes itself
when they end. Run by hand, it stays until Ctrl+C.

    python scripts/watch_loop.py
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

from desktop import process_name
from files import read_text
from loop_log import format_estimate, log_path

BAR_WIDTH = 30
CLOSE_AFTER_SECONDS = 10


def elapsed(since: str) -> str:
    """ "2m 10s" since a time, or "" when there is none."""
    if not since:
        return ""
    seconds = int((datetime.now() - datetime.fromisoformat(since)).total_seconds())
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60}m"
    return f"{seconds // 60}m {seconds % 60:02d}s"


def frame(status: dict, owned: bool) -> str:
    """One screen of the status."""
    if not status:
        return "No status yet. It appears when a loop starts (.workflow/logs/status.json)."
    running = status.get("state") == "running"
    lines = [f"{status.get('node') or 'Unattended work'} - {status.get('state', '')}"]
    total = status.get("progress_total") or 0
    if total:
        percent = status.get("progress_percent", 0)
        filled = BAR_WIDTH * percent // 100
        bar = "#" * filled + "." * (BAR_WIDTH - filled)
        lines.append(f"[{bar}] {percent}%   {status.get('progress_done')} of {total} {status.get('progress_unit', '')}")
        if running and status.get("eta_from"):
            since = (datetime.now() - datetime.fromisoformat(status["eta_from"])).total_seconds()
            left = max(status["eta_seconds"] - since, status["eta_floor_seconds"])
            lines.append(f"Left:  {format_estimate(left)} on a clean run, {status.get('eta_note', '')}")
    if running and status.get(".workflow"):
        attempt = status.get("run_attempt", 1)
        again = f"  (attempt {attempt})" if attempt > 1 else ""
        lines += [
            "",
            f"Now:   {status['current']}   {elapsed(status.get('run_started', ''))}{again}",
            f"       {status.get('step', '')}",
        ]
    if status.get("last_result"):
        lines += ["", f"Last:  {status['last_result']}"]
    closing = "Closes by itself when the loop ends." if owned else "Ctrl+C to close; the loop keeps running."
    lines += [
        "",
        f"Needs attention: {status.get('needs_user') or 'nothing'}",
        "",
        f"Updated {elapsed(status['updated'])} ago. {closing}",
    ]
    return "\n".join(lines)


def show(root: str, owned: bool) -> None:
    """Draws the current status."""
    try:
        status = json.loads(read_text(log_path(root, "status.json")) or "{}")
    except ValueError:
        return  # being replaced; the next frame has it
    os.system("cls" if os.name == "nt" else "clear")
    print(frame(status, owned), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=os.getcwd())
    parser.add_argument("--interval", type=int, default=3, help="seconds between redraws")
    parser.add_argument("--owner", type=int, default=0, help="close once this process has ended")
    options = parser.parse_args()
    while not options.owner or process_name(options.owner):
        show(options.root, bool(options.owner))
        time.sleep(options.interval)
    show(options.root, True)
    print(f"\nThe loop has ended. This window closes in {CLOSE_AFTER_SECONDS} s.")
    time.sleep(CLOSE_AFTER_SECONDS)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
