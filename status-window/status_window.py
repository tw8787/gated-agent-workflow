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
POLL_SECONDS = {"running": 2, "paused": 5, "needs_user": 5, "cut_off": 10, "idle": 10}
WIDEST = 96
BAR_WIDTH = 32
MOST_TASKS = 8
MOST_EVENTS = 5

BOLD, DIM, GREEN, YELLOW, CYAN, MAGENTA = "1", "2", "32", "33", "36", "35"
MARKS = {
    "done": ("√", GREEN),
    "current": ("►", CYAN),
    "in_progress": ("►", CYAN),
    "todo": ("·", DIM),
    "optional": ("·", DIM),
    "blocked": ("!", YELLOW),
    "unknown": ("?", YELLOW),
}
HEADINGS = {
    "running": ("Running", GREEN),
    "paused": ("Paused", YELLOW),
    "needs_user": ("Waiting for you", MAGENTA),
    "cut_off": ("Cut off", YELLOW),
    "idle": ("Idle", DIM),
}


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


def usual(seconds: dict | None) -> str:
    """How long it took before, such as "usually 8 to 22 min", or "" when that is not known."""
    if not seconds:
        return ""
    low, high = max(round(seconds["low"] / 60), 1), max(round(seconds["high"] / 60), 1)
    return f"usually {low} min" if low == high else f"usually {low} to {high} min"


def seconds_since(moment: str) -> float:
    """Seconds from a time of the API until now. Negative when it lies ahead."""
    return (datetime.now().astimezone() - datetime.fromisoformat(moment)).total_seconds()


def tell(event: dict) -> str:
    """A finished piece of work in a few words, or "" for an event that is not one."""
    data = event["data"]
    if event["type"] == "task.completed":
        return f"{data['title']} ({data['tests']} tests pass)"
    if event["type"] == "task.refused":
        return f"Repairing, attempt {data['attempt'] + 1} of {data['attempts']}: {data['title']}"
    if event["type"] == "task.blocked":
        return f"Blocked: {data['title']}"
    if event["type"] == "review.completed":
        found = [one["verdict"] for one in data["findings"]]
        counts = f"{found.count('accepted')} of {len(found)} findings accepted" if found else "no findings"
        return f"Review of the {data['review']}, round {data['round']}: {counts}"
    if event["type"] == "look.completed":
        breaks = data["breaks"]
        tests = f", the tests noticed {breaks['noticed']} of {breaks['tried']} breaks" if breaks else ""
        return f"{name_of(data['look'])}: {len(data['findings'])} findings{tests}"
    if event["type"] == "checks.completed":
        return "Final checks passed" if data["passed"] else f"Final checks: {data['problems']} problems to fix"
    if event["type"] == "run.paused":
        return "Paused for the usage limit"
    if event["type"] == "pipeline.cut_off":
        return "The work was cut off"
    return ""


def name_of(look: str) -> str:
    """A look of the release check in words."""
    words = look.replace("-", " ")
    return f"Bug hunt {words.removeprefix('hunt ')}" if look.startswith("hunt-") else words.capitalize()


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


def bar(done: int, total: int, what: str) -> str:
    """How much of a known number is done."""
    filled = BAR_WIDTH * done // total
    return f"{paint('█' * filled, GREEN)}{paint('░' * (BAR_WIDTH - filled), DIM)}  {done} of {total} {what}"


def now_lines(status: dict, width: int) -> list[str]:
    """What runs, or how long it is paused."""
    if status["pause"]:
        until = status["pause"]["until"]
        left = duration(-seconds_since(until))
        return [f"Usage limit reached. Work continues at about {until[11:16]}, in {left}.", "Nothing needs to be done."]
    lines, titles = [], {task["id"]: task["title"] for task in status["tasks"]}
    for one in status["active"]:
        if one["task"] in titles:
            lines.append(fit(titles[one["task"]], width))
        again = f"attempt {one['attempt']}" if (one["attempt"] or 1) > 1 else ""
        notes = [one["model"], duration(seconds_since(one["started"])), usual(one["usual"]), again]
        lines.append(paint(fit(f"{one['doing']}  ({', '.join(note for note in notes if note)})", width), DIM))
    left = status["estimate"]
    if left:
        about, low, high = (duration(left[name] + 59) for name in ("seconds", "low", "high"))
        lines.append(paint(f"About {about} left ({low} to {high}), pauses not included", DIM))
    return lines


def part_lines(status: dict, width: int) -> list[str]:
    """The checklist of a review, the documentation, or the release check."""
    parts = status["parts"]
    if not parts:
        return []
    lines = [""]
    if not any(one["state"] == "optional" for one in parts):  # the number is known, so it can be counted
        lines.append(bar(sum(one["state"] == "done" for one in parts), len(parts), "parts done"))
    for one in parts:
        mark, color = MARKS[one["state"]]
        note = "only if needed" if one["state"] == "optional" else usual(one["usual"])
        note = duration(one["seconds"]) if one["seconds"] and one["state"] == "done" else note
        name = paint(f"{one['name']:<30}", *([BOLD] if one["state"] == "current" else []))
        lines.append(f"  {paint(mark, color)} {name} {paint(note, DIM)}".rstrip())
    return lines


def task_lines(status: dict, width: int) -> list[str]:
    """The progress, and the tasks around the current one."""
    tasks = status["tasks"]
    if not tasks:
        return []
    lines = ["", bar(sum(task["state"] == "done" for task in tasks), len(tasks), "tasks done")]
    first_open = next((index for index, task in enumerate(tasks) if task["state"] != "done"), len(tasks))
    start = max(0, min(first_open - 2, len(tasks) - MOST_TASKS))
    for task in tasks[start : start + MOST_TASKS]:
        mark, color = MARKS[task["state"]]
        strong = [BOLD] if task["state"] == "in_progress" else []
        lines.append(f"  {paint(mark, color)} {paint(fit(task['title'], width - 4), *strong)}")
    hidden = len(tasks) - MOST_TASKS
    return [*lines, paint(f"    and {hidden} more", DIM)] if hidden > 0 else lines


def step_lines(steps: list[dict], width: int) -> list[str]:
    """The steps of the feature, on more than one line when the window is narrow."""
    lines, used = [""], 0
    for step in steps:
        needed = len(step["name"]) + 4
        if used and used + needed > width:
            lines, used = [*lines, ""], 0
        mark, color = MARKS[step["state"]]
        lines[-1] += f"{paint(mark, color)} {paint(step['name'], *([BOLD] if step['state'] == 'current' else []))}  "
        used += needed
    return lines


def render(status: dict, events: list[dict], width: int) -> list[str]:
    """The whole window."""
    word, color = HEADINGS[status["state"]]
    project = fit(status["project"], width - len(word) - 2)
    lines = [paint(project, BOLD) + " " * (width - len(project) - len(word)) + paint(word, BOLD, color)]
    names = [name for name in (status["milestone"], status["feature"]) if name]
    lines.append(paint(fit(" / ".join(names) or "No feature is open", width), DIM))
    if status["steps"]:
        lines += ["", *step_lines(status["steps"], width)]
    request = status["request"]
    asked = request and status["state"] == "needs_user"
    lines += ["", paint(request["title"] if asked else status["summary"], BOLD, color)]
    lines += now_lines(status, width) if status["state"] in ("running", "paused") else []
    cut = status["cut_off"]
    if cut:
        lines += [f"The last sign was at {cut['last_seen'][11:16]}. Finished work is kept."]
        lines += ["", f"To go on: {paint(cut['continue_with'], BOLD, CYAN)}"]
    if asked:
        lines += textwrap.wrap(request["message"], width)
        if request["command"]:
            lines += ["", f"Next: {paint(request['command'], BOLD, CYAN)}"]
    lines += part_lines(status, width)
    if status["stage"] in ("Build", "User Review", "Documentation"):
        lines += task_lines(status, width)
    recent = [
        (event["time"][11:16], tell(event))
        for event in events
        if (event["feature"], event["milestone"]) == (status["feature"], status["milestone"]) and tell(event)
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
        word = HEADINGS[status["state"]][0]
        if status["state"] == "needs_user" and before and before != word:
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
