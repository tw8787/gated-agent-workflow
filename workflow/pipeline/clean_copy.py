"""A clean copy of the project's last commit, in the temp folder.

It holds what git holds and nothing else, so code that needs a file git does not
know fails there. It may be broken on purpose: nothing leads back to the project.
"""

import hashlib
import os
import shutil
import stat
import tempfile

from workflow.adapters.base import BaseAdapter, SuiteResult
from workflow.core.files import git


def folder(root: str, purpose: str) -> str:
    """Where the project's copy for a purpose is, whether it exists or not."""
    name = hashlib.sha256(os.path.abspath(root).encode()).hexdigest()[:8]
    return os.path.join(tempfile.gettempdir(), f"{purpose}-{name}")


def remove(copy: str) -> None:
    """Deletes the copy. Git marks its object files read-only."""

    def writable(function, path, _):
        os.chmod(path, stat.S_IRWXU)
        function(path)

    if os.path.isdir(copy):
        shutil.rmtree(copy, onerror=writable)


def make(root: str, adapter: BaseAdapter, copy: str) -> str:
    """Makes the copy anew, ready for its tests. Returns the problem, or ""."""
    remove(copy)
    git(root, "clone", "--quiet", "--no-hardlinks", root, copy)
    return adapter.prepare(copy)


def run_suite(root: str, adapter: BaseAdapter, purpose: str) -> SuiteResult:
    """Runs the full suite in a copy that is made for it and deleted again. The report has the name of the purpose."""
    copy = folder(root, purpose)
    try:
        problem = make(root, adapter, copy)
        return SuiteResult(0, problem) if problem else adapter.run_suite(copy, purpose)
    finally:
        remove(copy)
