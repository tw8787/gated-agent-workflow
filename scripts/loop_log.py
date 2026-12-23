"""The live status, the run log, the task times, and the time estimate.

    .workflow/logs/status.json   the live status, read by watch_loop.py
    .workflow/logs/runs.csv      one row per Claude run: turns, time, tokens, outcome
    .workflow/logs/tasks.csv     one row per timed task, for the estimate

Critics run in parallel and share these files, so every write holds a lock.
"""

import csv
import io
import json
import math
import os
import re
from datetime import datetime, timedelta

from files import file_lock, read_text, write_text

RUN_LOG_MAX_ROWS = 2000
TASK_TIMES_MAX_ROWS = 300

# A task's size: a fixed share for reading it and for the loop's own checks,
# plus one per test and per code file it lists. The rate starts at a default,
# weighted as about two tasks, and only the latest tasks move it.
TASK_BASE_UNITS = 3
DEFAULT_SECONDS_PER_UNIT = 15.0
DEFAULT_RATE_WEIGHT_UNITS = 40
RATE_WINDOW_CARDS = 30
# Tasks overrun more often than they underrun.
ESTIMATE_LOW, ESTIMATE_HIGH = 0.75, 1.5


def now() -> str:
    """The local time, to the second."""
    return datetime.now().isoformat(timespec="seconds")


def log_path(root: str, name: str) -> str:
    """A file in the log folder."""
    return os.path.join(root, ".workflow/logs", name)


def say(message: str) -> None:
    """Prints one progress line: the time, then the message."""
    print(f"{datetime.now():%H:%M}  {message}", flush=True)


def update_status(root: str, reset: bool = False, **fields) -> None:
    """Merges fields into the live status. A loop that starts resets it first."""
    path = log_path(root, "status.json")
    with file_lock(path):
        status = {}
        if not reset:
            try:
                status = json.loads(read_text(path) or "{}")
            except ValueError:
                status = {}  # a corrupt file is replaced, not trusted
        status.update(fields, updated=now())
        write_text(path, json.dumps(status, indent=2) + "\n")


def _append_row(path: str, row: dict, max_rows: int) -> None:
    """Appends one CSV row, then trims the file to its latest rows."""
    with file_lock(path):
        existing = read_text(path)
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(row), quoting=csv.QUOTE_ALL, lineterminator="\n")
        if not existing:
            writer.writeheader()
        writer.writerow(row)
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(buffer.getvalue())
        lines = (existing + buffer.getvalue()).splitlines()
        if len(lines) > max_rows * 1.1 + 1:
            write_text(path, "\n".join([lines[0], *lines[-max_rows:]]) + "\n")


def log_run(
    root: str, label: str, kind: str, model: str, outcome: str, turns=0, seconds=0.0, tokens_read=0, tokens_written=0
) -> None:
    """Records one Claude run."""
    row = {
        "started": (datetime.now() - timedelta(seconds=seconds)).isoformat(timespec="seconds"),
        "label": label,
        "kind": kind,
        "model": model,
        "outcome": outcome,
        "turns": turns,
        "duration_s": round(seconds, 1),
        "tokens_read": tokens_read,
        "tokens_written": tokens_written,
    }
    _append_row(log_path(root, "runs.csv"), row, RUN_LOG_MAX_ROWS)


def log_task_time(root: str, task: str, units: int, seconds: float) -> None:
    """Records one timed task, for the rate."""
    row = {"finished": now(), "task": task, "units": units, "work_s": round(seconds, 1)}
    _append_row(log_path(root, "tasks.csv"), row, TASK_TIMES_MAX_ROWS)


def task_units(tests: str, code_files: str) -> int:
    """A task's size, from its Tests and Code files lines."""
    names = set(re.findall(r"\btest_\w+", tests))
    files = [name for name in code_files.split(",") if name.strip() not in ("", "none")]
    return TASK_BASE_UNITS + len(names) + len(files)


def seconds_per_unit(root: str) -> float:
    """The default rate, blended with the latest timed tasks."""
    seconds = DEFAULT_SECONDS_PER_UNIT * DEFAULT_RATE_WEIGHT_UNITS
    units = float(DEFAULT_RATE_WEIGHT_UNITS)
    rows = list(csv.DictReader(io.StringIO(read_text(log_path(root, "tasks.csv")))))
    for row in rows[-RATE_WINDOW_CARDS:]:
        seconds += float(row["work_s"])
        units += float(row["units"])
    return seconds / units


def format_duration(seconds: float) -> str:
    """ "45 min" or "2h 10m", rounded up to the minute."""
    minutes = math.ceil(max(seconds, 0) / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes >= 60 else f"{minutes} min"


def format_estimate(seconds: float) -> str:
    """An estimate with its range."""
    low, high = format_duration(seconds * ESTIMATE_LOW), format_duration(seconds * ESTIMATE_HIGH)
    return f"about {format_duration(seconds)} ({low} to {high})"
