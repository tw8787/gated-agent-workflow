"""A clean copy of the project's last commit, in the temp folder.

It holds what git holds and nothing else, so code that needs a file git does not
know fails there. It may be broken on purpose: nothing leads back to the project.
"""

import hashlib
import os
import shutil
import stat
import tempfile
import time
from collections.abc import Callable

from workflow.adapters.base import BaseAdapter, SuiteResult
from workflow.core.files import git
from workflow.reporting.console import say

ATTEMPTS = 10
WAIT_SECONDS = 0.5


def folder(root: str, purpose: str) -> str:
    """Where the project's copy for a purpose is, whether it exists or not."""
    name = hashlib.sha256(os.path.abspath(root).encode()).hexdigest()[:8]
    return os.path.join(tempfile.gettempdir(), f"{purpose}-{name}")


def remove(copy: str) -> None:
    """Deletes the copy. Git marks its object files read-only.

    On Windows a virus scanner may hold a file for a moment, so it is tried again. A copy
    that still cannot be deleted stays in the temp folder: it must not stop the work.
    """

    def writable(function, path, _):
        os.chmod(path, stat.S_IRWXU)
        function(path)

    for _ in range(ATTEMPTS):
        if not os.path.isdir(copy):
            return
        try:
            shutil.rmtree(copy, onerror=writable)
        except OSError:
            time.sleep(WAIT_SECONDS)
    if os.path.isdir(copy):
        say(f"{copy} could not be deleted: another program has it open. It is not needed any more.")


def make(root: str, adapter: BaseAdapter, copy: str) -> str:
    """Makes the copy anew, ready for its tests. Returns the problem, or ""."""
    remove(copy)
    if os.path.isdir(copy):
        return f"{copy} is left from before and cannot be deleted. Close what has it open, and start again."
    git(root, "clone", "--quiet", "--no-hardlinks", root, copy)
    return adapter.prepare(copy)


def run_suite(root: str, adapter: BaseAdapter, purpose: str, run: Callable | None = None) -> SuiteResult:
    """Runs the full suite in a copy that is made for it and deleted again. The report has the name of the purpose.

    run gets the copy, in place of the adapter, when the pipeline reports what it runs.
    """
    copy = folder(root, purpose)
    try:
        problem = make(root, adapter, copy)
        if problem:
            return SuiteResult(0, problem)
        return run(copy) if run else adapter.run_suite(copy, purpose)
    finally:
        remove(copy)
