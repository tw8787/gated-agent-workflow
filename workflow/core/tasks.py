"""Reads and updates the tasks in .workflow/tasks.md."""

import os
import re
from dataclasses import dataclass, field

from workflow.core.files import read_text, write_text
from workflow.core.paths import TASKS

STATUSES = ("To do", "In progress", "Done")


@dataclass(frozen=True)
class Task:
    """One task, as create-tasks writes it."""

    id: str
    goal: str
    acceptance: str
    feedback: str
    spec_section: str
    tests: str
    docs: str
    code_files: str
    status_line: str
    depends_on: list[str] = field(default_factory=list)

    @property
    def short_id(self) -> str:
        """ "task-19" from "task-19-rounding", for progress lines."""
        return re.match(r"task-\d+", self.id).group()

    @property
    def status(self) -> str:
        """To do, In progress, Done, Blocked, or Unknown."""
        if self.status_line in STATUSES:
            return self.status_line
        return "Blocked" if self.status_line.startswith("Blocked") else "Unknown"


def _acceptance(body: str) -> str:
    """The Acceptance, on one line or as indented bullets, one criterion per line."""
    found = re.search(r"^- Acceptance:[ \t]*(.*)\n((?:[ \t]+\S.*(?:\n|\Z))*)", body, re.MULTILINE)
    if not found:
        return ""
    lines = [found.group(1), *found.group(2).splitlines()]
    return "\n".join(line.strip() for line in lines if line.strip())


def read_tasks(root: str) -> list[Task]:
    """Every task, in build order."""
    tasks = []
    pattern = r"^### (task-\d+-[a-z0-9-]+): (.+?)$\n(.*?)(?=^### |\Z)"
    for name, goal, body in re.findall(pattern, read_text(os.path.join(root, TASKS)), re.MULTILINE | re.DOTALL):

        def line(label: str, body: str = body) -> str:
            found = re.search(rf"^- {label}: (.+)$", body, re.MULTILINE)
            return found.group(1).strip() if found else ""

        depends = line("Depends on")
        tasks.append(
            Task(
                id=name,
                goal=goal.strip(),
                acceptance=_acceptance(body),
                feedback="\n".join(found.strip() for found in re.findall(r"^- Feedback\b.*$", body, re.MULTILINE)),
                spec_section=line("Spec section"),
                tests=line("Tests"),
                docs=line("Documentation to update"),
                code_files=line("Code files"),
                status_line=line("Status"),
                depends_on=[]
                if depends in ("", "none")
                else [part.strip() for part in depends.split(",") if part.strip()],
            )
        )
    return tasks


def with_status(text: str, task: str, status: str) -> str:
    """The task list with one task's Status line set. "" when it has no such task or no such line."""
    pattern = rf"(^### {re.escape(task)}:(?:(?!^### ).)*?^- Status: )[^\n]*"
    updated, count = re.subn(
        pattern, lambda found: found.group(1) + status, text, count=1, flags=re.MULTILINE | re.DOTALL
    )
    return updated if count else ""


def set_status(root: str, task: str, status: str) -> None:
    """Sets one task's Status line; no other line changes. Raises KeyError when there is none."""
    path = os.path.join(root, TASKS)
    updated = with_status(read_text(path), task, status)
    if not updated:
        raise KeyError(f"The task list has no task {task} with a Status line.")
    write_text(path, updated)


def add_found(root: str, task: str, faults: list[str]) -> None:
    """Records the faults a run saw in existing code, for the user's review."""
    path = os.path.join(root, TASKS)
    text = read_text(path)
    lines = "".join(f"- Found: {one}\n" for one in (" ".join(fault.split()) for fault in faults) if one not in text)
    pattern = rf"(^### {re.escape(task)}:(?:(?!^### ).)*?^- Status: [^\n]*\n)"
    if lines:
        updated = re.sub(pattern, lambda found: found.group(1) + lines, text, count=1, flags=re.MULTILINE | re.DOTALL)
        write_text(path, updated)


def add_task(root: str, slug: str, goal: str, acceptance: str, feedback: str) -> None:
    """Adds a task the pipeline itself asks for at the end of the list."""
    path = os.path.join(root, TASKS)
    number = max((int(task.id.split("-")[1]) for task in read_tasks(root)), default=0) + 1
    text = (
        f"### task-{number:02d}-{slug}: {goal}\n\n- Acceptance:\n  - {acceptance}\n- Spec section: none, the spec does not "
        "change\n- Tests: none, the existing ones prove it\n- Documentation to update: none, unless the behavior changes\n"
        f"- Feedback (1): {' '.join(feedback.split())}\n- Status: To do\n- Depends on: none\n- Code files: what the "
        "failures lead to\n"
    )
    write_text(path, f"{read_text(path).rstrip()}\n\n{text}")


def next_task(tasks: list[Task]) -> Task | None:
    """The first task To do whose dependencies are all Done."""
    done = {task.id for task in tasks if task.status == "Done"}
    return next((task for task in tasks if task.status == "To do" and done.issuperset(task.depends_on)), None)


def has_work(root: str) -> bool:
    """True when a task is not Done, such as a fix task a triage added or one that is Blocked."""
    return any(task.status != "Done" for task in read_tasks(root))
