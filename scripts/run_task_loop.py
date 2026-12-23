"""Builds the task list's tasks, one at a time, each in a fresh Claude run.

The loop, not the run, decides whether a task is done: it checks the branch,
the protected paths, the tests the task may touch, lint, the full suite, and
the commit plan, then makes the commits itself (task_check.py). A task that
fails is Blocked, with its reason in .workflow/handoff-note.md, and the loop
stops for the user.

Everything resumes from disk. A task left In progress by a shutdown goes back
to To do with its partial work kept; the lock of a dead loop is cleared.

The loop never moves the state: the chain does, or the implement-tasks skill.

    python scripts/run_task_loop.py [--fix-tasks]
"""

import argparse
import os
import re
import sys
import time

import desktop
import project
import state
from files import GitError, current_branch, git, head, read_text, remove, write_text
from loop_log import format_estimate, log_task_time, now, say, seconds_per_unit, task_units, update_status
from run_claude import Locked, Run, loop_lock, run_claude
from task_check import COMMIT_PLAN, check_already_done, check_done, make_commits
from task_list import Task, next_task, read_tasks, set_status

HANDOFF = ".workflow/handoff-note.md"
PROCESS = ".claude/skills/implement-tasks/TASK-RUN.md"
MODEL = "sonnet"
MARKER = r"TASK_DONE\s+task-\S+|TASK_ALREADY_DONE\s+task-\S+|NEEDS_INTERVENTION"

PROMPT = """\
Read {process} and follow it for one task.

Task: {task.id} - {task.goal}
Spec section: {task.spec_section}
Acceptance: {task.acceptance}
Tests: {task.tests}
Documentation to update: {task.docs}
Code files: {task.code_files}
Conventions: {conventions}
{feedback}{handoff}
Work the task. Do not commit and do not change any Status line: write {plan} as it describes, \
and the loop checks the task and makes the commits.
When the task is done, print exactly one marker on its own line: TASK_DONE {task.id}.
If an earlier task or round already did all of this task's work, so there is nothing to commit, \
print exactly one marker on its own line: TASK_ALREADY_DONE {task.id}.
If it cannot be done, write {note} as it describes and print exactly one marker on its own line: \
NEEDS_INTERVENTION.
"""

FEEDBACK = """
Feedback for this round (this is work; do not assume the Acceptance above is met - a Major update may have \
changed it, so check each criterion and each listed test against the code and build what is missing, test-first):
{text}
"""

EARLIER_NOTE = """
Handoff note for this task (an earlier run stopped on it - read it first, follow the user's fix direction, \
do not redo what it says was tried):
{text}
"""


class Stop(Exception):
    """Ends the loop with a message for the user."""


class Loop:
    """One run of the loop over the task list."""

    def __init__(self, root: str, fix_tasks: bool):
        self.root = root
        self.fix_tasks = fix_tasks
        self.started = now()

    def path(self, relative: str) -> str:
        """An absolute path in the project."""
        return os.path.join(self.root, relative)

    # --- Before the first task ---

    def check_ready(self) -> None:
        """Raises Stop unless the loop may run here and now."""
        try:
            self.project = project.load(self.root)
            current = state.read_state(self.root)
            allowed = state.loop_nodes(self.root, "task-loop-fixes" if self.fix_tasks else "task-loop")
        except (project.ConfigError, state.Refused) as error:
            raise Stop(f"{error} Stop.") from error
        for needed in (".workflow/tasks.md", ".workflow/spec.md", PROCESS):
            if not os.path.isfile(self.path(needed)):
                raise Stop(f"{needed} is missing. Stop.")
        if not os.path.isfile(self.path(self.project.conventions)):
            raise Stop(f"{self.project.conventions}, the conventions workflow.json names, is missing. Stop.")
        problem = self.project.adapter.missing()
        if problem:
            raise Stop(f"{problem} Stop.")
        if current.node not in allowed:
            raise Stop(
                f".workflow/state.md says Current node: '{current.node}'. The state rules let this loop run only at: "
                f"{', '.join(allowed)}. Stop."
            )
        self.branch = state.branch_of(current.feature)
        if not self.branch or not state.branch_of(current.milestone):
            raise Stop(".workflow/state.md has no feature or milestone picked. Stop.")
        for document in (f"docs/features/{current.feature}", f"docs/milestones/{current.milestone}"):
            if not os.path.isfile(self.path(document)):
                raise Stop(f"{document} is missing. Stop. Files on disk win.")
        actual = current_branch(self.root)
        if actual != self.branch:
            raise Stop(f"Not on the feature branch. Expected {self.branch}, on {actual}. Stop.")

    def recover(self) -> None:
        """Puts a task a stopped loop left In progress back to To do, its partial work kept."""
        for task in read_tasks(self.root):
            if task.status != "In progress":
                continue
            set_status(self.root, task.id, "To do")
            tree = git(self.root, "status", "--short").strip("\n")
            if tree:
                self.add_to_note(
                    task,
                    "## Partial attempt in the working tree\n\n"
                    f"A loop stopped while {task.id} was In progress (a shutdown, an update restart, or a closed "
                    f"session). Its uncommitted changes are still in the working tree:\n\n```\n{tree}\n```\n\n"
                    "Read git diff first. Keep what is right, finish the rest; nothing was deleted.\n",
                )
            say(f"Recovered {task.id}: it was left In progress; set back to To do.")

    # --- The handoff note ---

    def note_for(self, task: Task) -> str:
        """The handoff note when it is about this task, else ""."""
        text = read_text(self.path(HANDOFF))
        return text if task.id in text else ""

    def add_to_note(self, task: Task, section: str, header: str = "") -> None:
        """Adds a section to the task's note, starting the note when there is none."""
        start = self.note_for(task)
        if not start:
            start = f"# Handoff note - {task.id}\n\nTask: {task.id} - {task.goal}\n{header}"
        write_text(self.path(HANDOFF), f"{start}\n{section}")

    def block(self, task: Task, reason: str, detail: str, output: str) -> Stop:
        """Blocks the task, its reason in the handoff note. Returns the Stop to raise."""
        tree = git(self.root, "status", "--short").strip("\n") or "None."
        tail = "\n".join(output.splitlines()[-40:])
        self.add_to_note(
            task,
            f"## Stopped by the loop: {reason}\n\n{detail}\n\n"
            f"### Uncommitted changes in the working tree\n\n```\n{tree}\n```\n\n"
            f"### Run output (last 40 lines)\n\n```\n{tail}\n```\n",
            header=(
                f"Status: Blocked (failure-blocked) - {reason}\nSpec section: {task.spec_section}\n\n"
                "## Needed from the user\n\nA fix direction for this task, or 'retry as is'.\n"
            ),
        )
        set_status(self.root, task.id, f"Blocked (failure-blocked) - {reason} - see {HANDOFF}")
        return Stop(
            f"Task {task.id} is Blocked: {reason}. The reason is in {HANDOFF}. "
            "Next: invoke /implement-tasks and give a fix direction."
        )

    # --- Progress ---

    def progress(self, task: Task | None = None, result: str = "") -> str:
        """Writes the progress to the status. Returns the time left, for a progress line."""
        tasks = read_tasks(self.root)
        done = sum(one.status == "Done" for one in tasks)
        rate = seconds_per_unit(self.root)
        left = rate * sum(task_units(one.tests, one.code_files) for one in tasks if one.status != "Done")
        mine = rate * task_units(task.tests, task.code_files) if task else 0
        fields = {
            "node": "Implement Tasks", "state": "running", "needs_user": "",
            "progress_done": done, "progress_total": len(tasks), "progress_unit": "tasks",
            "progress_percent": 100 * done // len(tasks) if tasks else 0,
            # A task past its own estimate is still running: never count below a quarter of it.
            "eta_seconds": int(left), "eta_floor_seconds": int(left - mine * 0.75), "eta_from": now(),
            "eta_note": "then the Implementation critic loop",
            "loop_started": self.started,
        }  # fmt: skip
        if task:
            fields[".workflow"] = f"{task.id} - {task.goal}"
        if result:
            fields["last_result"] = result
        update_status(self.root, **fields)
        return format_estimate(left)

    # --- One task ---

    def pick(self) -> Task | None:
        """The next task to build, or None when all are Done. Raises Stop when none can be built."""
        tasks = read_tasks(self.root)
        if not tasks:
            raise Stop(".workflow/tasks.md has no tasks. Stop. The task list is malformed or empty.")
        unknown = [f"{task.id} (Status: {task.status_line})" for task in tasks if task.status == "Unknown"]
        if unknown:
            raise Stop(
                f"Loop stopped: task(s) with an unknown Status: {', '.join(unknown)}. "
                "Status must be To do, In progress, Done, or Blocked."
            )
        task = next_task(tasks)
        if task is None and any(one.status != "Done" for one in tasks):
            blocked = ", ".join(one.id for one in tasks if one.status == "Blocked")
            raise Stop(
                f"Loop stopped: no unblocked tasks left, but not all tasks are done. Blocked: {blocked}. "
                f"Next: read {HANDOFF}, then invoke /implement-tasks and give a fix direction."
            )
        return task

    def reject_unfinished(self, task: Task, run: Run) -> None:
        """Raises Stop when the run did not report the task finished."""
        if run.outcome == "TurnCap":
            detail = "The run used its turns without finishing. A run that long is stuck: it is not retried."
            raise self.block(task, "reached the turn cap", detail, run.raw)
        if run.outcome == "Interrupted":
            detail = f"The run ended with no marker {run.attempts} times in a row. It was not a usage limit and not the turn cap."
            raise self.block(task, "ended without reporting", detail, run.raw)
        if run.outcome == "UsageLimit":
            detail = "The Claude usage limit stopped the run again and again. Nothing in the task failed."
            raise self.block(task, "usage limit, retry as is", detail, run.raw)
        if run.workflow_changes:
            detail = (
                f"These workflow files changed while the run worked: {', '.join(run.workflow_changes)}. A run never "
                "changes them. If the change was made by hand meanwhile, unblock the task and retry as is."
            )
            raise self.block(task, "workflow files changed during the run", detail, run.output)
        if run.marker("NEEDS_INTERVENTION"):
            if not self.note_for(task):
                detail = "The run printed NEEDS_INTERVENTION but wrote no handoff note for this task. Its last output is below."
                raise self.block(task, "asked for intervention without a handoff note", detail, run.raw)
            set_status(self.root, task.id, f"Blocked (failure-blocked) - see {HANDOFF}")
            raise Stop(
                f"Task {task.id} is Blocked: the run asked for intervention. The reason is in {HANDOFF}. "
                "Next: invoke /implement-tasks and give a fix direction."
            )

    def build(self, task: Task) -> None:
        """Runs one task, checks it, and commits it. Raises Stop when it is not done."""
        note = self.note_for(task)
        resumed = bool(note or task.feedback)
        prompt = PROMPT.format(
            process=PROCESS, task=task, plan=COMMIT_PLAN, note=HANDOFF, conventions=self.project.conventions,
            feedback=FEEDBACK.format(text=task.feedback) if task.feedback else "",
            handoff=EARLIER_NOTE.format(text=note) if note else "",
        )  # fmt: skip
        set_status(self.root, task.id, "In progress")
        left = self.progress(task)
        tasks = read_tasks(self.root)
        number = sum(one.status == "Done" for one in tasks) + 1
        say(f"{task.short_id} started ({number} of {len(tasks)}, {left} left): {task.goal}")
        remove(self.path(COMMIT_PLAN))
        started = time.monotonic()
        start = head(self.root)
        run = run_claude(self.root, prompt, MODEL, task.id, "task", MARKER)
        self.reject_unfinished(task, run)

        update_status(self.root, step="Loop check: verifying the task and running the full suite")
        adapter = self.project.adapter
        if run.marker(rf"TASK_ALREADY_DONE\s+{re.escape(task.id)}"):
            marker, commits = "TASK_ALREADY_DONE", []
            problem, tests = check_already_done(self.root, adapter, self.branch, resumed, start)
        elif run.marker(rf"TASK_DONE\s+{re.escape(task.id)}"):
            marker = "TASK_DONE"
            problem, commits, tests = check_done(self.root, adapter, task, self.branch, start)
        else:
            raise self.block(task, "reported the wrong task", f"The run's marker does not name {task.id}.", run.raw)
        if problem:
            detail = f"The run reported {marker}, but the loop's own check found: {problem}"
            raise self.block(task, "failed the loop's check", detail, run.output)
        if commits:
            try:
                make_commits(self.root, commits)
            except GitError as error:
                detail = (
                    f"The task passed every check, but making its commits failed: {error}. "
                    "A commit hook may have refused it; it is never bypassed."
                )
                raise self.block(task, "a commit failed", detail, run.output) from error

        set_status(self.root, task.id, "Done")
        state.refresh(self.root)
        if self.note_for(task):
            remove(self.path(HANDOFF))
        seconds = time.monotonic() - started - run.wait_seconds
        if commits and not resumed:  # a resumed task is only part of one
            log_task_time(self.root, task.id, task_units(task.tests, task.code_files), seconds)
        how = f"done in {seconds / 60:.0f} min" if commits else "closed with nothing to commit (already done)"
        result = f"{task.short_id} {how}, suite {tests}/{tests} green"
        self.progress(result=result)
        say(result)

    def run(self) -> None:
        """Builds every task. Raises Stop when one is not done."""
        self.check_ready()
        try:
            with loop_lock(self.root):
                update_status(self.root, reset=True, node="Implement Tasks", state="running", needs_user="")
                self.recover()
                while True:
                    task = self.pick()
                    if task is None:
                        return
                    self.build(task)
        except Locked as error:
            raise Stop(str(error)) from error


def run_loop(root: str, fix_tasks: bool = False) -> bool:
    """Runs the loop, tells the user how it ended, and returns True when every task is Done."""
    desktop.keep_awake()
    try:
        Loop(root, fix_tasks).run()
    except Stop as stop:
        say(str(stop))
        update_status(root, state="stopped", needs_user=str(stop), step="")
        desktop.notify("The loop needs attention", str(stop))
        return False
    say("Loop ended: all tasks done.")
    update_status(root, state="finished", needs_user="User Review: playtest and review the feature.", step="")
    desktop.notify("All tasks done", "Loop ended: all tasks done.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fix-tasks", action="store_true", help="build the fix tasks a critic loop added")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    return 0 if run_loop(options.root, options.fix_tasks) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
