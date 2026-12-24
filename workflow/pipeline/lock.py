"""One unattended work at a time, held by .workflow/pipeline.lock."""

import contextlib
import os
import time

from workflow.agents import claude
from workflow.core import desktop
from workflow.core.files import read_text, remove
from workflow.core.paths import LOCK
from workflow.reporting.console import say

ORPHAN_WAIT_SECONDS = 2 * 3600


class Locked(Exception):
    """The lock cannot be taken; the message says why."""


def _owner(path: str) -> int:
    """The process ID in the lock. Waits a moment for one that is just being written."""
    for _ in range(20):
        words = read_text(path).split()
        if words and words[0].isdigit():
            return int(words[0])
        time.sleep(0.1)
    return 0


@contextlib.contextmanager
def hold(root: str, wait_for_orphans: bool = False):
    """Holds the lock. Clears one whose process has provably ended.

    A run that a dead pipeline started may still be working: it is reported, or
    waited for, and never worked beside. The pipeline holds the lock for all it
    runs, so a process that already has it goes straight on.
    """
    path = os.path.join(root, LOCK)
    if read_text(path).split()[:1] == [str(os.getpid())]:
        yield
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for _ in range(2):
        try:
            with open(path, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(f"{os.getpid()}\n")
            break
        except FileExistsError:
            pass
        owner = _owner(path)
        if not owner:
            raise Locked(f"{LOCK} names no process. Check that nothing is running, then delete it and start again.")
        if "py" in desktop.process_name(owner):
            raise Locked(f"Unattended work is already running here (process {owner}).")
        remove(path)
        say(f"Cleared the lock of a process that has ended ({owner}).")
    else:
        raise Locked(f"{LOCK} could not be taken.")
    try:
        _wait_for_orphans(root, wait_for_orphans)
        yield
    finally:
        remove(path)


def _wait_for_orphans(root: str, wait: bool) -> None:
    deadline = time.monotonic() + (ORPHAN_WAIT_SECONDS if wait else 0)
    said = False
    while orphans := claude.orphaned_runs(root):
        if time.monotonic() >= deadline:
            names = ", ".join(map(str, orphans))
            raise Locked(
                f"A run left by a pipeline that stopped is still working (process {names}). Wait for it to end."
            )
        if not said:
            say("A run left by a pipeline that stopped is still working. Waiting for it to finish.")
            said = True
        time.sleep(30)
