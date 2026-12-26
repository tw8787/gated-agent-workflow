"""Reports the commits unattended work made, and how large the project is."""

import os

from workflow.adapters.base import BaseAdapter
from workflow.core import layout, project
from workflow.core.files import git, read_text
from workflow.reporting import events

KINDS = ("code", "tests", "documents")


def _kind(path: str, adapter: BaseAdapter, places: layout.Layout) -> str:
    if places.is_document(path) or ("/" not in path and path.endswith(".md")):
        return "documents"
    return "tests" if adapter.is_test_file(path) else "code"


def report(root: str, before: str, **about) -> None:
    """Logs what was committed since a commit, if anything. about says whose it is: a task, a step, or a look."""
    shown = git(root, "log", "--reverse", "--format=%H %s", f"{before}..HEAD").splitlines()
    if not shown:
        return
    adapter, places = project.load(root).adapter, layout.load(root)
    changed = git(root, "diff", "--numstat", "--no-renames", "-z", before, "HEAD").split("\0")
    lines = {kind: {"added": 0, "removed": 0} for kind in KINDS}
    for added, removed, path in (line.split("\t") for line in changed if line):
        if added.isdigit():  # "-" for a binary file
            counts = lines[_kind(path, adapter, places)]
            counts["added"] += int(added)
            counts["removed"] += int(removed)
    whose = {"task": None, "step": None, "look": None, **about}
    data = {
        "commits": [{"id": line[:40], "subject": line[41:]} for line in shown],
        "files": len([line for line in changed if line]),
        "lines": lines,
    }
    events.emit(root, "work.committed", {**whose, **data})


def size(root: str) -> dict | None:
    """The lines of code and of tests in the project, or None when its adapter names no source files."""
    adapter, places = project.load(root).adapter, layout.load(root)
    found = dict.fromkeys(KINDS, 0)
    for path in adapter.source_files():
        found[_kind(path, adapter, places)] += read_text(os.path.join(root, path)).count("\n")
    return {"code_lines": found["code"], "test_lines": found["tests"]} if any(found.values()) else None
