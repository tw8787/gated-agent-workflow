"""What the unattended work is doing right now. Overwritten many times a minute.

status.py is what others read: it puts this together with the stage, the
tasks, and the open request.
"""

import os

from workflow.core.files import file_lock, read_json, write_json
from workflow.core.paths import ACTIVITY
from workflow.reporting.events import now


def read(root: str) -> dict:
    """The last activity written, or {}."""
    return read_json(os.path.join(root, ACTIVITY))


def _change(root: str, change) -> None:
    """Changes the file under a lock: reviewers run side by side."""
    path = os.path.join(root, ACTIVITY)
    with file_lock(path):
        activity = read_json(path)
        change(activity)
        activity["updated"] = now()
        write_json(path, activity)


def update(root: str, reset: bool = False, **fields) -> None:
    """Changes some fields."""

    def change(activity: dict) -> None:
        if reset:
            activity.clear()
        activity.update(fields)

    _change(root, change)


def begin(root: str, key: str, **entry) -> None:
    """Adds an agent or a run of the tests to what is active."""
    _change(root, lambda activity: activity.setdefault("active", {}).update({key: {"started": now(), **entry}}))


def doing(root: str, key: str, words: str) -> None:
    """Says what something active does this moment."""

    def change(activity: dict) -> None:
        if key in activity.get("active", {}):
            activity["active"][key]["doing"] = words

    _change(root, change)


def end(root: str, key: str) -> None:
    """Takes it out again."""
    _change(root, lambda activity: activity.get("active", {}).pop(key, None))
