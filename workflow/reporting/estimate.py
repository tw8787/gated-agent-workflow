"""How long the tasks that are left should take.

A task's size is a fixed share, for reading it and for checking it, plus one
for each test and code file it lists. The seconds per unit start at a default
and follow the latest tasks that were timed, from the event log.
"""

import math
import re

from workflow.core.tasks import Task
from workflow.reporting import events

BASE_UNITS = 3
DEFAULT_SECONDS_PER_UNIT = 15.0
DEFAULT_WEIGHT_UNITS = 40  # the default counts as about two tasks
LATEST_TASKS = 30
# Tasks overrun more often than they underrun.
LOW, HIGH = 0.75, 1.5


def units(task: Task) -> int:
    """A task's size, from its Tests and Code files lines."""
    files = [name for name in task.code_files.split(",") if name.strip() not in ("", "none")]
    return BASE_UNITS + len(set(re.findall(r"\btest_\w+", task.tests))) + len(files)


def seconds_per_unit(root: str) -> float:
    """The default rate, blended with the latest timed tasks."""
    timed = [one["data"] for one in events.read(root, "task.completed") if one["data"].get("timed")][-LATEST_TASKS:]
    seconds = DEFAULT_SECONDS_PER_UNIT * DEFAULT_WEIGHT_UNITS + sum(one["seconds"] for one in timed)
    return seconds / (DEFAULT_WEIGHT_UNITS + sum(one["units"] for one in timed))


def format_duration(seconds: float) -> str:
    """ "45 min" or "2h 10m", rounded up to the minute."""
    minutes = math.ceil(max(seconds, 0) / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes >= 60 else f"{minutes} min"


def format_range(seconds: float) -> str:
    """ "about 30 min (23 min to 45 min)"."""
    return f"about {format_duration(seconds)} ({format_duration(seconds * LOW)} to {format_duration(seconds * HIGH)})"
