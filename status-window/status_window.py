"""A status window for the workflow, built on its status API.

    python status_window.py --root <project>

It uses only `status --json` and `events`, and nothing in the workflow depends
on it. It stays open until it is closed, and follows the next work as well.
Without a terminal, it prints the status once.
"""

import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from datetime import datetime

WORKFLOW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "workflow")
OWN_ID = ".workflow/logs/window.pid"  # the workflow opens no second window while this process runs
POLL_SECONDS = {"running": 2, "waiting": 5, "idle": 10}
WIDEST = 96
BAR_WIDTH = 32
MOST_TASKS = 8
MOST_EVENTS = 5

BOLD, DIM, GREEN, YELLOW, CYAN, MAGENTA = "1", "2", "32", "33", "36", "35"
MARKS = {"done": ("√", GREEN), "current": ("►", CYAN), "to do": ("·", DIM), "blocked": ("!", YELLOW)}
TASK_MARKS = {"Done": "done", "In progress": "current", "Blocked": "blocked"}


# --- Reading ---


def ask(root: str, *arguments: str) -> str:
    """The output of a command of the workflow."""
    command = [sys.executable, WORKFLOW, *arguments, "--root", root]
    return subprocess.run(command, capture_output=True, encoding="utf-8", check=True).stdout


def read(root: str) -> tuple[dict, list[dict]]:
    """The status, and the latest events."""
    status = json.loads(ask(root, "status", "--json"))
    return status, [json.loads(line) for line in ask(root, "events", "--last", "60").splitlines()]


# --- Words ---


def duration(seconds: float) -> str:
    """Such as "45 s", "12 min", or "2 h 05 min"."""
    seconds = max(int(seconds), 0)
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"


def seconds_since(moment: str) -> float:
    """Seconds from a time of the API until now. Negative when it lies ahead."""
    return (datetime.now().astimezone() - datetime.fromisoformat(moment)).total_seconds()


def tell(event: dict) -> str:
    """A finished piece of work in a few words, or "" for an event that is not one."""
    data = event["data"]
    if event["type"] == "task.completed":
        return f"{data['title']} ({data['tests']} tests pass)"
    if event["type"] == "task.blocked":
        return f"Blocked: {data['title']}"
    if event["type"] == "review.completed":
        found = data["accepted"] + data["rejected"] + data["question"]
        counts = f"{data['accepted']} of {found} findings accepted" if found else "no findings"
        return f"Review of the {data['review']}, round {data['round']}: {counts}"
    if event["type"] == "run.waiting":
        return "Paused for the usage limit"
    return ""


# --- Drawing ---


class Screen:
    """Draws over what is there, and only when something changed, so that nothing flickers."""

    def __init__(self):
        self.last, self.title = None, None
        os.system("")  # makes the console of Windows 10 read the codes below
        sys.stdout.write("\x1b[?25l\x1b[2J")

    def draw(self, lines: list[str], title: str) -> None:
        """Shows the lines, cut to the height of the window."""
        lines = lines[: shutil.get_terminal_size().lines - 1]
        if title != self.title:
            sys.stdout.write(f"\x1b]0;{title}\x07")
            self.title = title
        if lines != self.last:
            sys.stdout.write("\x1b[H" + "".join(f"{line}\x1b[K\n" for line in lines) + "\x1b[J")
            self.last = lines
        sys.stdout.flush()

    def close(self) -> None:
        """Gives the cursor back."""
        sys.stdout.write("\x1b[?25h")
        sys.stdout.flush()


def paint(text: str, *codes: str) -> str:
    """The text in a color, unless NO_COLOR is set or there is no terminal."""
    if not codes or "NO_COLOR" in os.environ or not sys.stdout.isatty():
        return text
    return f"\x1b[{';'.join(codes)}m{text}\x1b[0m"


def fit(text: str, width: int) -> str:
    """The text on one line."""
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"


def heading(status: dict) -> tuple[str, str]:
    """The state, and its color."""
    if status["state"] == "running":
        return ("Paused", YELLOW) if status["waiting"] else ("Running", GREEN)
    return ("Waiting for you", MAGENTA) if status["state"] == "waiting" else ("Idle", DIM)


def now_lines(status: dict, width: int) -> list[str]:
    """What runs, or how long it is paused."""
    if status["waiting"]:
        until = status["waiting"]["until"]
        left = duration(-seconds_since(until))
        return [f"Usage limit reached. Work continues at about {until[11:16]}, in {left}.", "Nothing needs to be done."]
    lines, run = [fit(status["activity"], width)], status["run"]
    if run:
        again = f", attempt {run['attempt']}" if run["attempt"] > 1 else ""
        lines.append(
            paint(
                fit(f"{status['step']}  ({run['model']}, {duration(seconds_since(run['started']))}{again})", width), DIM
            )
        )
    if status["estimate"]:
        lines.append(
            paint(f"About {duration(status['estimate']['seconds'] + 59)} of building left, pauses not included", DIM)
        )
    return lines


def task_lines(status: dict, width: int) -> list[str]:
    """The progress, and the tasks around the current one."""
    tasks, progress = status["tasks"], status["progress"]
    if not progress:
        return []
    filled = BAR_WIDTH * progress["done"] // progress["total"]
    bar = paint("█" * filled, GREEN) + paint("░" * (BAR_WIDTH - filled), DIM)
    lines = ["", f"{bar}  {progress['done']} of {progress['total']} tasks done"]
    first_open = next((index for index, task in enumerate(tasks) if task["status"] != "Done"), len(tasks))
    start = max(0, min(first_open - 2, len(tasks) - MOST_TASKS))
    for task in tasks[start : start + MOST_TASKS]:
        kind = TASK_MARKS.get(task["status"], "to do")
        mark, color = MARKS[kind]
        lines.append(
            f"  {paint(mark, color)} {paint(fit(task['title'], width - 4), *([BOLD] if kind == 'current' else []))}"
        )
    hidden = len(tasks) - MOST_TASKS
    return [*lines, paint(f"    and {hidden} more", DIM)] if hidden > 0 else lines


def step_lines(steps: list[dict], width: int) -> list[str]:
    """The steps of the feature, on more than one line when the window is narrow."""
    lines, used = [""], 0
    for step in steps:
        needed = len(step["name"]) + 4
        if used and used + needed > width:
            lines, used = [*lines, ""], 0
        mark, color = MARKS[step["status"]]
        lines[-1] += f"{paint(mark, color)} {paint(step['name'], *([BOLD] if step['status'] == 'current' else []))}  "
        used += needed
    return lines


def render(status: dict, events: list[dict], width: int) -> list[str]:
    """The whole window."""
    word, color = heading(status)
    project = fit(status["project"], width - len(word) - 2)
    lines = [paint(project, BOLD) + " " * (width - len(project) - len(word)) + paint(word, BOLD, color)]
    names = [name for name in (status["milestone"], status["feature"]) if name]
    lines.append(paint(fit(" / ".join(names) or "No feature is open", width), DIM))
    if status["steps"]:
        lines += ["", *step_lines(status["steps"], width)]
    request = status["request"]
    lines += ["", paint(request["title"] if request else status["phase"], BOLD, color)]
    if status["state"] == "running":
        lines += now_lines(status, width)
    if request:
        lines += textwrap.wrap(request["message"], width)
        if request["command"]:
            lines += ["", f"Next: {paint(request['command'], BOLD, CYAN)}"]
    if status["stage"] in ("Build", "User Review", "Documentation"):
        lines += task_lines(status, width)
    recent = [
        (event["time"][11:16], tell(event)) for event in events if event["feature"] == status["feature"] and tell(event)
    ]
    if recent:
        lines += ["", paint("Recent", BOLD)]
        lines += [f"  {paint(at, DIM)}  {fit(text, width - 9)}" for at, text in reversed(recent[-MOST_EVENTS:])]
    return lines


# --- Running ---


def watch(root: str, screen: Screen) -> None:
    """Draws every second, so that the times move, and asks the workflow less often."""
    status, events = read(root)
    asked, before = time.monotonic(), ""
    while True:
        if time.monotonic() - asked >= POLL_SECONDS[status["state"]]:
            with contextlib.suppress(subprocess.CalledProcessError, ValueError):  # keep the last one, and ask again
                status, events = read(root)
            asked = time.monotonic()
        word = heading(status)[0]
        if status["state"] == "waiting" and before and before != word:
            sys.stdout.write("\a")
        before = word
        width = min(shutil.get_terminal_size().columns - 1, WIDEST)
        screen.draw(render(status, events, width), f"{word} - {status['feature'] or status['project']}")
        time.sleep(1)


def main() -> None:
    """Shows the status."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=os.getcwd(), help="the project (default: the current folder)")
    root = os.path.abspath(parser.parse_args().root)
    if not sys.stdout.isatty():
        print("\n".join(render(*read(root), WIDEST)))
        return
    own_id = os.path.join(root, OWN_ID)
    os.makedirs(os.path.dirname(own_id), exist_ok=True)
    with open(own_id, "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
    screen = Screen()
    try:
        watch(root, screen)
    except KeyboardInterrupt:
        pass
    finally:
        screen.close()
        with contextlib.suppress(OSError):
            os.remove(own_id)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
