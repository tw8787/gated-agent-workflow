"""A status window for the workflow, built on its status API.

    python status_window.py --root <project>

It uses only `status --json`, so it can serve as a starting point for a
dashboard or a notification service. It closes when the work has stopped.
"""

import argparse
import contextlib
import json
import os
import subprocess
import sys
import textwrap
import time

WORKFLOW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "workflow")
BAR_WIDTH = 30
TEXT_WIDTH = 76
CLOSE_AFTER_SECONDS = 10
START_SECONDS = 10  # the window can open shortly before the work begins


def read_status(root: str) -> dict:
    """The status object. docs/status-api.md describes its fields."""
    command = [sys.executable, WORKFLOW, "status", "--json", "--root", root]
    result = subprocess.run(command, capture_output=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def minutes(seconds: float) -> str:
    """A duration, rounded up to the minute."""
    return f"{-(-int(seconds) // 60)} min"


def render(status: dict) -> str:
    """The status as one screen of text."""
    lines = [" / ".join(filter(None, (status["project"], status["feature"]))), f"{status['stage']} - {status['state']}"]
    progress, estimate, run = status["progress"], status["estimate"], status["run"]
    if progress:
        bar = "#" * (BAR_WIDTH * progress["percent"] // 100)
        lines.append(f"[{bar:.<{BAR_WIDTH}}] {progress['done']} of {progress['total']} tasks")
    if status["state"] == "running":
        if estimate:
            lines.append(f"Left:  {minutes(estimate['low'])} to {minutes(estimate['high'])} for {estimate['covers']}")
        lines += ["", f"Now:   {status['activity']}"]
        if run:
            lines.append(f"       {status['step']} ({run['model']}, attempt {run['attempt']})")
    if status["last_result"]:
        lines += ["", f"Last:  {status['last_result']}"]
    request = status["request"]
    if request:
        lines += ["", f"Action required: {request['title']}", *textwrap.wrap(request["message"], TEXT_WIDTH)]
        if request["command"]:
            lines.append(f"Next: {request['command']}")
    return "\n".join(lines)


def draw(text: str) -> None:
    """Replaces the contents of the window."""
    os.system("cls" if os.name == "nt" else "clear")
    print(text, flush=True)


def main() -> None:
    """Redraws the status until the work has stopped."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=os.getcwd(), help="the project (default: the current folder)")
    parser.add_argument("--interval", type=float, default=3.0, help="seconds between updates (default: 3)")
    options = parser.parse_args()
    opened, started = time.monotonic(), False
    while True:
        status = read_status(options.root)
        running = status["state"] == "running"
        if running or (not started and time.monotonic() - opened < START_SECONDS):
            started = started or running
            draw(render(status))
            time.sleep(options.interval)
            continue
        time.sleep(1)  # the request for the user is written just after the work ends
        draw(f"{render(read_status(options.root))}\n\nThe work has stopped. This window closes shortly.")
        time.sleep(CLOSE_AFTER_SECONDS)
        return


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with contextlib.suppress(KeyboardInterrupt):
        main()
