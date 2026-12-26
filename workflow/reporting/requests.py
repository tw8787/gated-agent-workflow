"""What the workflow is waiting for the user to do. At most one request is open.

A request says who is next and how: its kind, a message, and the command that
goes on from there. Any front end can show it. It is answered in Claude Code.
"""

import os
import uuid

from workflow import API_VERSION
from workflow.core import desktop, settings
from workflow.core.files import read_json, remove, write_json
from workflow.core.paths import REQUEST
from workflow.reporting import events

# kind: (title, the command that answers it)
KINDS = {
    "approve_spec": ("Read the spec", "/plan-feature"),
    "answer_questions": ("Answer the open questions", "/user-review"),
    "review_feature": ("Review the feature", "/user-review"),
    "unblock_task": ("A task is blocked", "/build-tasks"),
    "close_feature": ("The feature is ready to close", "/close-feature"),
    "unblock_release": ("The release check is stopped", "/release-check"),
    "approve_release": ("The milestone is ready to release", "/release-check"),
    "fix_setup": ("The workflow cannot go on", ""),
}


def current(root: str) -> dict | None:
    """The open request, or None."""
    request = read_json(os.path.join(root, REQUEST))
    return request if request.get("schema") == API_VERSION else None


def _wants_notice(root: str) -> bool:
    try:
        return settings.load(root).get("notifications.desktop")
    except settings.SettingsError:
        return True


def open_request(root: str, kind: str, message: str) -> dict:
    """Opens a request, in place of any other, and tells the user."""
    title, command = KINDS[kind]
    request = {
        "schema": API_VERSION,
        "id": uuid.uuid4().hex[:12],
        "kind": kind,
        "title": title,
        "message": message,
        "command": command or None,
        "opened": events.now(),
    }
    write_json(os.path.join(root, REQUEST), request)
    events.emit(root, "request.opened", {"request": request})
    if _wants_notice(root):
        desktop.notify(title, message)
    return request


def close(root: str) -> None:
    """Closes the open request: the user acted on it."""
    request = current(root)
    if request:
        remove(os.path.join(root, REQUEST))
        events.emit(root, "request.closed", {"id": request["id"], "kind": request["kind"]})
