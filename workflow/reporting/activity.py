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


def update(root: str, reset: bool = False, **fields) -> None:
    """Changes some fields. Reviewers run side by side, so the write holds a lock."""
    path = os.path.join(root, ACTIVITY)
    with file_lock(path):
        activity = {} if reset else read_json(path)
        activity.update(fields, updated=now())
        write_json(path, activity)
