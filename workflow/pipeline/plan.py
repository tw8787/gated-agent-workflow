"""Keeps the spec and the tasks as they were while a run builds from them.

A run is judged by both, and git ignores them, so no other check sees a change.
Of the tasks it may add only "- Found:" lines. Anything else is put back, and
what the run had written is kept in .workflow/changed-plan/ for the user.
"""

import os

from workflow import SCHEMA_VERSION
from workflow.core.files import read_json, read_text, remove, write_json, write_text
from workflow.core.paths import CHANGED_PLAN, PLAN_COPY, SPEC, TASKS
from workflow.core.tasks import add_found, with_status

FOUND = "- Found:"


def keep(root: str, task: str) -> None:
    """Remembers the plan before a run. On disk, so that it outlives a pipeline that is stopped."""
    texts = {name: read_text(os.path.join(root, path)) for name, path in (("spec", SPEC), ("tasks", TASKS))}
    write_json(os.path.join(root, PLAN_COPY), {"schema": SCHEMA_VERSION, "task": task, **texts})


def _without_found(text: str, known: set[str]) -> tuple[list[str], list[str]]:
    """The lines of a task list, without its blank ones, and the faults added to it since."""
    lines, added, inside = [], [], False
    for line in (line.rstrip() for line in text.split("\n")):
        if line.startswith(FOUND) and line not in known:
            added.append(line.removeprefix(FOUND).strip())
            inside = True
        elif inside and line[:1].isspace():  # the fault goes on
            added[-1] += f" {line.strip()}"
        elif line:
            lines.append(line)
            inside = False
    return lines, added


def restore(root: str, task: str) -> list[str]:
    """Undoes what a run changed in the plan. Returns the files it had no business changing.

    A Status the run gave its own task is undone and not counted: the pipeline sets it.
    """
    kept = read_json(os.path.join(root, PLAN_COPY))
    if kept.get("task") != task:
        return []
    changed = []
    spec, tasks = read_text(os.path.join(root, SPEC)), read_text(os.path.join(root, TASKS))
    before, _ = _without_found(kept["tasks"], set(kept["tasks"].split("\n")))
    known = {line.rstrip() for line in kept["tasks"].split("\n")}
    after, found = _without_found(tasks, known)
    if spec != kept["spec"]:
        changed.append(SPEC)
        write_text(os.path.join(root, CHANGED_PLAN, "spec.md"), spec)
        write_text(os.path.join(root, SPEC), kept["spec"])
    if after != before:
        same = "\n".join(before)
        if with_status("\n".join(after), task, "") != with_status(same, task, ""):
            changed.append(TASKS)
            write_text(os.path.join(root, CHANGED_PLAN, "tasks.md"), tasks)
        write_text(os.path.join(root, TASKS), kept["tasks"])
        add_found(root, task, found)
    remove(os.path.join(root, PLAN_COPY))
    return changed
