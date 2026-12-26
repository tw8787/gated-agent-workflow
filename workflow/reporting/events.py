"""The event log: what happened, one JSON object per line, oldest first.

.workflow/logs/events.jsonl is only ever added to, so anything may follow it: a
dashboard, a chat bot, a desktop companion. docs/status-api.md lists the event
types, and schemas/event.schema.json describes the data of each. New types and
new fields may appear within a version; a reader skips what it does not know.
Lines of another version are not read.
"""

import json
import os
import time
import uuid
from collections.abc import Iterator
from datetime import datetime

from workflow import API_VERSION
from workflow.core.files import file_lock, read_json, read_text
from workflow.core.paths import EVENTS, STATE

# The log is moved to events.1.jsonl at this size; the one before that is dropped.
MAX_BYTES = 5_000_000
FEATURE_STAGES = ("Planning", "Tasks", "Build", "User Review", "Documentation", "Close")
TYPES = (
    "pipeline.started",
    "pipeline.stopped",
    "pipeline.cut_off",
    "stage.changed",
    "run.started",
    "run.finished",
    "run.paused",
    "action.refused",
    "tests.finished",
    "work.committed",
    "task.started",
    "task.refused",
    "task.completed",
    "task.blocked",
    "review.started",
    "review.completed",
    "look.completed",
    "look.fixed",
    "checks.completed",
    "feedback.received",
    "request.opened",
    "request.closed",
)


def now() -> str:
    """The local time with its offset, to the second."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def place(root: str) -> dict:
    """The milestone and the feature the work belongs to. A closed feature is not worked on any more."""
    state = read_json(os.path.join(root, STATE))
    feature = state.get("feature", "") if state.get("stage") in FEATURE_STAGES else ""
    names = {"milestone": state.get("milestone", ""), "feature": feature}
    return {"stage": state.get("stage") or None, **{key: one.removesuffix(".md") or None for key, one in names.items()}}


def emit(root: str, type: str, data: dict) -> dict:
    """Adds an event to the log and returns it."""
    if type not in TYPES:
        raise ValueError(f"unknown event type {type!r}")
    event = {
        "schema": API_VERSION,
        "id": uuid.uuid4().hex,
        "time": now(),
        "type": type,
        **place(root),
        "data": data,
    }
    path = os.path.join(root, EVENTS)
    with file_lock(path):
        if os.path.isfile(path) and os.path.getsize(path) > MAX_BYTES:
            os.replace(path, _older(path))
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def _older(path: str) -> str:
    return path.replace(".jsonl", ".1.jsonl")


def _parse(text: str) -> Iterator[dict]:
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue  # cut off by a shutdown
        if isinstance(event, dict) and event.get("schema") == API_VERSION and "type" in event:
            yield event


def read(root: str, *types: str) -> list[dict]:
    """The logged events, oldest first, of the given types or of all."""
    return read_until(root, None, *types)


def end(root: str) -> int:
    """The place in the log where the next event will be."""
    path = os.path.join(root, EVENTS)
    return os.path.getsize(path) if os.path.isfile(path) else 0


def read_until(root: str, position: int | None, *types: str) -> list[dict]:
    """The events logged before a place in the log. follow() from the same place gives the rest, and misses none."""
    path = os.path.join(root, EVENTS)
    text = read_text(path)
    if position is not None:
        text = text.encode("utf-8")[:position].decode("utf-8", errors="replace")
    found = [*_parse(read_text(_older(path))), *_parse(text)]
    return [event for event in found if not types or event["type"] in types]


def follow(root: str, position: int, interval: float = 1.0) -> Iterator[dict]:
    """Every event from a place in the log on, as it is logged. Never ends by itself."""
    path = os.path.join(root, EVENTS)
    while True:
        size = os.path.getsize(path) if os.path.isfile(path) else 0
        if size < position:  # the log was started again
            position = 0
        if size > position:
            with open(path, "rb") as handle:
                handle.seek(position)
                block = handle.read()
            whole = block[: block.rfind(b"\n") + 1]
            position += len(whole)
            yield from _parse(whole.decode("utf-8", errors="replace"))
        time.sleep(interval)
