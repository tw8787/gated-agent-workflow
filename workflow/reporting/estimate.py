"""How long work should take, from how long it took before. The event log is the only source.

A task's size is a fixed share, for reading it and for checking it, plus one
for each test and code file it lists. The seconds per unit start at a default
and follow the latest tasks that were measured. Every other step is compared
with the latest runs of the same step.
"""

import math
import re
from datetime import datetime

from workflow.core.tasks import Task
from workflow.reporting import events

BASE_UNITS = 3
DEFAULT_SECONDS_PER_UNIT = 15.0
DEFAULT_WEIGHT_UNITS = 40  # the default counts as about two tasks
LATEST_TASKS = 30
LATEST_RUNS = 10
# Fewer runs than this say too little about the next one.
FEWEST_RUNS = 2
# Work overruns more often than it underruns.
LOW, HIGH = 0.75, 1.5


def units(task: Task) -> int:
    """A task's size, from its Tests and Code files lines."""
    files = [name for name in task.code_files.split(",") if name.strip() not in ("", "none")]
    return BASE_UNITS + len(set(re.findall(r"\btest_\w+", task.tests))) + len(files)


def seconds_per_unit(root: str) -> float:
    """The default rate, blended with the latest measured tasks."""
    return rate_of(events.read(root, "task.completed"))


def rate_of(log: list[dict]) -> float:
    """The same, from events that were read already."""
    done = [one["data"] for one in log if one["type"] == "task.completed" and one["data"].get("measured")]
    seconds = DEFAULT_SECONDS_PER_UNIT * DEFAULT_WEIGHT_UNITS + sum(one["seconds"] for one in done[-LATEST_TASKS:])
    return seconds / (DEFAULT_WEIGHT_UNITS + sum(one["size"] for one in done[-LATEST_TASKS:]))


def past(log: list[dict], step: str) -> list[float]:
    """The seconds of the latest runs of a step that did their work."""
    done = [
        one["data"]["seconds"]
        for one in log
        if one["type"] == "run.finished" and one["data"]["step"] == step and one["data"]["outcome"] == "succeeded"
    ]
    if step == "checks":
        done = [one["data"]["seconds"] for one in log if one["type"] == "checks.completed"]
    return done[-LATEST_RUNS:]


def usual(log: list[dict], step: str) -> dict | None:
    """The shortest and the longest of the latest runs of a step, or None when there are too few."""
    seconds = past(log, step)
    return {"low": round(min(seconds)), "high": round(max(seconds))} if len(seconds) >= FEWEST_RUNS else None


def around(seconds: float) -> dict:
    """An estimate with its range."""
    return {"seconds": round(seconds), "low": round(seconds * LOW), "high": round(seconds * HIGH)}


def worked(runs: list[dict]) -> float:
    """The seconds at least one of these finished runs was at work. Runs side by side count once."""
    total, last = 0.0, 0.0
    spans = [(datetime.fromisoformat(one["time"]).timestamp(), one["data"]["seconds"]) for one in runs]
    for start, end in sorted((end - seconds, end) for end, seconds in spans):
        total += max(end - max(start, last), 0)
        last = max(last, end)
    return total


def format_duration(seconds: float) -> str:
    """ "45 min" or "2h 10m", rounded up to the minute."""
    minutes = math.ceil(max(seconds, 0) / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes >= 60 else f"{minutes} min"


def format_range(seconds: float) -> str:
    """ "about 30 min (23 min to 45 min)"."""
    return f"about {format_duration(seconds)} ({format_duration(seconds * LOW)} to {format_duration(seconds * HIGH)})"
