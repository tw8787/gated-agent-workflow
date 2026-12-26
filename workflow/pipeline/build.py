"""Builds the tasks one at a time, each in a fresh run.

The pipeline, not the run, decides whether a task is done. It checks the
branch, the protected paths, the tests the task may touch, lint, the full
suite, and the commits the run named, then makes them itself (task_check.py).
Work the check refuses goes to another run, with the reason, and is checked
again in full. A task that still fails is Blocked, with the reason in
.workflow/handoff-note.md.

Everything resumes from disk: a task a shutdown left In progress goes back to
To do, its partial work kept.
"""

import os
import time

from workflow.agents.runner import WHY_FAILED, Run, Work, run_agent
from workflow.core import layout, project, reviews, rules, settings, state
from workflow.core.files import GitError, current_branch, git, head, read_text, remove, work_fingerprint, write_text
from workflow.core.paths import CHANGED_PLAN, HANDOFF, SPEC, TASKS, skill
from workflow.core.tasks import Task, add_found, next_task, read_tasks, set_status
from workflow.pipeline import passing, plan
from workflow.pipeline.lock import hold
from workflow.pipeline.stop import Stop
from workflow.pipeline.task_check import Checked, check_already_done, check_done, make_commits
from workflow.reporting import activity, committed, estimate, events
from workflow.reporting.console import say

INSTRUCTIONS = skill("build-tasks", "build-one-task.md")
# How often the check may look at one task before the user is asked.
ATTEMPTS = 3

PROMPT = """\
Read {instructions} and follow it for one task.

Task: {task.id} - {task.goal}
Spec section: {task.spec_section}
Acceptance: {task.acceptance}
Tests: {task.tests}
Documentation to update: {task.docs}
Code files: {task.code_files}
Conventions: {conventions}
{feedback}{handoff}
Do not commit, and do not change a Status line: name the commits in your result, and the pipeline checks the task and \
makes them.
"""

FEEDBACK = """
Feedback for this round. It is work: the Acceptance above may have changed too, so check each criterion and each \
listed test against the code, and build what is missing, test first.
{text}
"""

EARLIER_NOTE = """
An earlier run stopped on this task. Read its note first, follow the user's direction, and do not redo what it tried.
{text}
"""

REFUSED = """
The pipeline checked this task after the run before you and refused it. That run's changes are in the working tree. \
This is attempt {attempt} of {attempts}. Refused because:
{problem}

Find out why, fix that and nothing else, and report the whole task again, with every commit it needs. The same checks \
run again, all of them.
A change to a test the task does not list, or to a helper or a value such a test uses, is undone with an edit; give the \
new tests a helper or a value of their own. Never reach the same change by another way. If the task cannot be done \
without it, report `blocked`, and name each test and the change it needs.
"""

FAILED_AS = {
    "turn_limit": "used all its turns",
    "interrupted": "ended without reporting",
    "usage_limit": "usage limit, retry as is",
    "budget": "token budget used, retry as is",
}


class Build:
    """One pass over the task list."""

    def __init__(self, root: str, fixes: bool):
        self.root = root
        self.fixes = fixes

    def path(self, relative: str) -> str:
        """An absolute path in the project."""
        return os.path.join(self.root, relative)

    # --- Before the first task ---

    def check_ready(self) -> None:
        """Raises Stop unless tasks may be built here and now."""

        def refuse(reason: str) -> Stop:
            return Stop("fix_setup", reason)

        try:
            self.project = project.load(self.root)
            current, places = state.read_state(self.root), layout.load(self.root)
            allowed = rules.command_stages("build-fixes" if self.fixes else "build")
        except (project.ConfigError, layout.LayoutError, state.Refused, rules.RulesError) as error:
            raise refuse(str(error)) from error
        if current.stage not in allowed:
            raise refuse(f"Tasks are built only at {', '.join(allowed)}. The work is at '{current.stage}'.")
        documents = (places.path("features", current.feature), places.path("milestones", current.milestone))
        for needed in (TASKS, SPEC, INSTRUCTIONS, self.project.conventions, *documents):
            if not os.path.isfile(self.path(needed)):
                raise refuse(f"{needed} is missing.")
        problem = self.project.adapter.missing()
        if problem:
            raise refuse(problem)
        self.branch = state.feature_branch(self.root, current)
        actual = current_branch(self.root)
        if actual != self.branch:
            raise refuse(f"The feature branch {self.branch} is not checked out: the branch is {actual or 'detached'}.")

    def recover(self) -> None:
        """Puts a task that a stopped pipeline left In progress back to To do, its work kept."""
        for task in read_tasks(self.root):
            if task.status != "In progress":
                continue
            changed = plan.restore(self.root, task.id)
            if changed:
                say(f"The run that was cut off had changed {', '.join(changed)}. It is as before; see {CHANGED_PLAN}/.")
            set_status(self.root, task.id, "To do")
            tree = git(self.root, "status", "--short").strip("\n")
            if tree:
                self.add_to_note(
                    task,
                    "## Partial work in the working tree\n\n"
                    f"The pipeline stopped while {task.id} was In progress. Its changes are still there:\n\n"
                    f"```\n{tree}\n```\n\nRead git diff first. Keep what is right and finish the rest.\n",
                )
            say(f"{task.short_id} was left In progress. It is To do again.")

    # --- The handoff note ---

    def note_for(self, task: Task) -> str:
        """The handoff note when it is about this task, else ""."""
        text = read_text(self.path(HANDOFF))
        return text if task.id in text else ""

    def add_to_note(self, task: Task, section: str) -> None:
        """Adds a section to the task's note, starting the note when there is none."""
        start = self.note_for(task) or f"# Handoff note: {task.id}\n\n{task.goal}\n"
        write_text(self.path(HANDOFF), f"{start}\n{section}")

    def block(self, task: Task, reason: str, detail: str, run: Run, code: str) -> Stop:
        """Blocks the task, its reason in the handoff note, and as a code for a program. Returns the Stop to raise."""
        tree = git(self.root, "status", "--short").strip("\n") or "None."
        needs = run.result.get("needs") or "A direction for this task, or 'retry as is'."
        parts = [f"## Stopped: {reason}", detail, "## Needed from the user", needs]
        if run.result.get("tried"):
            parts += ["## What was tried", run.result["tried"]]
        parts += ["## Changes left in the working tree", f"```\n{tree}\n```"]
        if not run.result:
            parts += ["## The last lines the run printed", f"```\n{run.tail(40)}\n```"]
        self.add_to_note(task, "\n\n".join(parts) + "\n")
        add_found(self.root, task.id, run.result.get("found", []))
        set_status(self.root, task.id, f"Blocked - {reason}")
        data = {"task": task.id, "title": task.goal, "code": code, "message": detail}
        events.emit(self.root, "task.blocked", data)
        return Stop("unblock_task", f"{task.short_id} ({task.goal}): {reason}. {needs}")

    # --- One task ---

    def pick(self) -> Task | None:
        """The next task, or None when all are Done. Raises Stop when none can be built."""
        tasks = read_tasks(self.root)
        if not tasks:
            raise Stop("fix_setup", f"{TASKS} holds no task that can be read.")
        unknown = [f"{task.id} ({task.status_line})" for task in tasks if task.status == "Unknown"]
        if unknown:
            raise Stop("fix_setup", f"A Status must be To do, In progress, Done, or Blocked: {', '.join(unknown)}.")
        task = next_task(tasks)
        if task is None and any(one.status != "Done" for one in tasks):
            blocked = ", ".join(one.id for one in tasks if one.status == "Blocked") or "none"
            raise Stop("unblock_task", f"No task can be built until a blocked one is resolved. Blocked: {blocked}.")
        return task

    def reject_unfinished(self, task: Task, run: Run) -> None:
        """Raises Stop when the run did not report the task done."""
        if run.outcome == "failed":
            raise self.block(task, FAILED_AS[run.reason], WHY_FAILED[run.reason], run, run.reason)
        if run.workflow_changes:
            detail = (
                f"These workflow files changed while the run worked: {', '.join(run.workflow_changes)}. A run never "
                "changes them. If you changed them yourself, retry as is."
            )
            raise self.block(task, "workflow files changed during the run", detail, run, "workflow_changed")
        if run.outcome != "succeeded":
            reason = "needs a decision" if run.outcome == "needs_input" else "the run could not finish it"
            raise self.block(task, reason, run.summary, run, run.outcome)

    def build(self, task: Task) -> None:
        """Runs one task, checks it, and commits it. Raises Stop when it is not done."""
        adapter = self.project.adapter
        before = passing.load(self.root, adapter)
        note = self.note_for(task)
        resumed = bool(note or task.feedback)
        prompt = PROMPT.format(
            instructions=INSTRUCTIONS, task=task, conventions=self.project.conventions,
            feedback=FEEDBACK.format(text=task.feedback) if task.feedback else "",
            handoff=EARLIER_NOTE.format(text=note) if note else "",
        )  # fmt: skip
        tasks = read_tasks(self.root)
        number = sum(one.status == "Done" for one in tasks) + 1
        left = estimate.seconds_per_unit(self.root) * sum(estimate.units(one) for one in tasks if one.status != "Done")
        set_status(self.root, task.id, "In progress")
        began = events.emit(self.root, "task.started", {"task": task.id, "title": task.goal, "resumed": resumed})
        activity.update(self.root, doing="task", task=task.id, task_started=began["time"])
        say(f"{task.short_id} started ({number} of {len(tasks)}, {estimate.format_range(left)} left): {task.goal}")
        clock, start, waited = time.monotonic(), head(self.root), 0.0
        refused, red = "", None
        for attempt in range(1, ATTEMPTS + 1):
            run = self.run(task, prompt + refused)
            waited += run.wait_seconds
            checked = self.check(task, run, start, before, resumed)
            if not checked.problem:
                if red and red[1] == work_fingerprint(self.root):
                    chance = f"tests that fail by chance: red, then green without a change Git sees. {red[0]}"
                    add_found(self.root, task.id, [chance])
                break
            if attempt == ATTEMPTS or not checked.repairable:
                detail = f"The run reported the task done, but the check found: {checked.problem}"
                raise self.block(task, "failed the check", detail, run, checked.code)
            self.refuse(task, run, checked, attempt)
            red = (checked.suite.problem, work_fingerprint(self.root)) if checked.suite else None
            refused = REFUSED.format(attempt=attempt + 1, attempts=ATTEMPTS, problem=checked.problem)
        try:
            make_commits(self.root, checked.commits)
        except GitError as error:
            detail = f"The task passed every check, but a commit failed. A commit hook is never bypassed. {error}"
            raise self.block(task, "a commit failed", detail, run, "commit_failed") from error
        reviews.carry_over(self.root, start)
        committed.report(self.root, start, task=task.id, step="build-task")
        if checked.commits:
            passing.save(self.root, checked.suite.passed)
        timed = bool(checked.commits) and not resumed and attempt == 1
        self.finish(task, run, checked.suite.tests, time.monotonic() - clock - waited, timed)

    def run(self, task: Task, prompt: str) -> Run:
        """One run of the task, the plan kept as it was. Raises Stop when the run did not report the task done."""
        plan.keep(self.root, task.id)
        model, work = settings.load(self.root).get("models.build"), Work("task", "build-task", task=task.id)
        run = run_agent(self.root, prompt, "result-task", model, task.id, work)
        changed_plan = plan.restore(self.root, task.id)
        self.reject_unfinished(task, run)
        if changed_plan:
            detail = (
                f"The run changed {', '.join(changed_plan)}, which it is judged by. The plan is as it was before, and "
                f"what the run wrote is in {CHANGED_PLAN}/. If the plan is wrong, change it with a direction. If only "
                "the run was wrong, retry as is."
            )
            raise self.block(task, "the run changed the plan", detail, run, "plan_changed")
        return run

    def check(self, task: Task, run: Run, start: str, before: frozenset, resumed: bool) -> Checked:
        """The pipeline's own look at a task the run reported done."""
        adapter = self.project.adapter
        if run.result["already_done"]:
            return check_already_done(self.root, adapter, self.branch, resumed, start)
        return check_done(self.root, adapter, task, self.branch, start, run.result["commits"], before)

    def refuse(self, task: Task, run: Run, checked: Checked, attempt: int) -> None:
        """Records why the check refused the work. The note outlives a pipeline that is stopped."""
        self.add_to_note(task, f"## Refused by the check, attempt {attempt} of {ATTEMPTS}\n\n{checked.problem}\n")
        add_found(self.root, task.id, run.result["found"])
        why = {"code": checked.code, "message": checked.problem, "tests": list(checked.tests)}
        data = {"task": task.id, "title": task.goal, "attempt": attempt, "attempts": ATTEMPTS, **why}
        events.emit(self.root, "task.refused", data)
        say(
            f"{task.short_id} failed the check, attempt {attempt} of {ATTEMPTS}. Another run repairs it: {checked.problem}"
        )

    def finish(self, task: Task, run: Run, tests: int, seconds: float, timed: bool) -> None:
        """Marks the task Done and says so."""
        add_found(self.root, task.id, run.result["found"])
        set_status(self.root, task.id, "Done")
        if self.note_for(task):
            remove(self.path(HANDOFF))
        how = "had been done already" if run.result["already_done"] else f"done in {estimate.format_duration(seconds)}"
        result = f"{task.short_id} {how}, {tests} tests green"
        data = {"task": task.id, "title": task.goal, "summary": run.summary, "tests": tests}
        # A resumed task is only part of one, so it says nothing about how long a task takes.
        timing = {"seconds": round(seconds, 1), "size": estimate.units(task), "measured": timed}
        events.emit(self.root, "task.completed", {**data, **timing})
        say(result)


def build_tasks(root: str, fixes: bool = False) -> None:
    """Builds every task. Raises Stop when one is not done."""
    build = Build(root, fixes)
    build.check_ready()
    with hold(root):
        build.recover()
        while task := build.pick():
            build.build(task)
