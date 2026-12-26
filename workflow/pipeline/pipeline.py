"""Runs the unattended stages one after another, and stops where the user decides.

    Planning        reviews the spec                       then the user reads it
    Tasks           reviews a changed spec, writes tasks   then goes on
    Build           builds the tasks, tests a clean copy   then goes on
    User Review     reviews the build                      then the user reviews it
    Documentation   verifies and reviews the documents     then the user closes it

Every step is derived from disk, so it goes on from wherever it stopped. The
pipeline moves the stage itself, by the moves the rules give it.
"""

import os
import re

from workflow import SCHEMA_VERSION
from workflow.agents.runner import Work, run_agent
from workflow.core import desktop, layout, project, reviews, settings, state
from workflow.core.files import changed_paths, current_branch, head, read_text, remove, write_json, write_text
from workflow.core.paths import HANDOFF, REVIEWS, SPEC, TASKS, skill
from workflow.core.tasks import add_task, has_work, read_tasks, set_status
from workflow.pipeline import clean_copy, passing
from workflow.pipeline.build import Build, build_tasks
from workflow.pipeline.lock import Locked, hold
from workflow.pipeline.passing import family
from workflow.pipeline.review import run_round
from workflow.pipeline.stop import Stop
from workflow.reporting import activity, committed, events, requests, suites
from workflow.reporting.begin import begin
from workflow.reporting.console import say

CLEAN_COPY_TASK = "clean-copy"
VERIFIED = f"{REVIEWS}/documentation/verified.json"

STEP_PROMPT = """\
{instruction}
No one is here to answer: never ask, and never wait. If the step cannot be done, say in your result what is needed.
"""


class Pipeline:
    """The stages between the user's gates."""

    def __init__(self, root: str):
        self.root = root

    def exists(self, relative: str) -> bool:
        """True when the project has this file."""
        return os.path.isfile(os.path.join(self.root, relative))

    def move(self, destination: str) -> None:
        """Moves to the next stage, or stops with the reason it cannot."""
        try:
            state.move(self.root, destination, by="pipeline")
        except state.Refused as error:
            raise Stop("fix_setup", str(error)) from error

    def step(self, name: str, instruction: str) -> dict:
        """Runs one skill in a fresh run. Returns its result. A step that stops leaves a note for the next try."""
        activity.update(self.root, doing=name)
        say(f"{name} started")
        model = settings.load(self.root).get("models.plan")
        note, title = os.path.join(self.root, HANDOFF), f"# Handoff note: {name}"
        start, prompt = head(self.root), STEP_PROMPT.format(instruction=instruction)
        run = run_agent(self.root, prompt, "result-step", model, name, Work("step", name))
        committed.report(self.root, start, step=name)
        if run.outcome != "succeeded":
            found = "\n".join(run.result.get(part, "") for part in ("needs", "tried"))
            write_text(note, f"{title}\n\n{run.summary}\n{found}\n")
            raise Stop("fix_setup", f"{name} did not finish. {run.summary} {run.result.get('needs', '')}".strip())
        if run.workflow_changes:
            raise Stop("fix_setup", f"Workflow files changed while {name} ran: {', '.join(run.workflow_changes)}.")
        say(f"{name} done")
        if read_text(note).startswith(title):
            remove(note)
        return run.result

    def build_fixes(self, kind: str) -> None:
        """Builds the fix tasks a review added."""
        if kind != "spec" and has_work(self.root):
            build_tasks(self.root, fixes=True)

    def check_tree(self) -> None:
        """Raises Stop unless the feature branch is checked out with its two documents."""
        now, places = state.read_state(self.root), layout.load(self.root)
        branch, actual = state.feature_branch(self.root, now), current_branch(self.root)
        if actual != branch:
            raise Stop("fix_setup", f"The branch {branch} is not checked out: the branch is {actual or 'detached'}.")
        for document in (places.path("features", now.feature), places.path("milestones", now.milestone)):
            if not self.exists(document):
                raise Stop("fix_setup", f"{document} is missing.")

    def review(self, kind: str) -> None:
        """Runs a review to its end. Fixes still to build come first, so nothing unbuilt is checked."""
        self.check_tree()
        while not reviews.is_finished(self.root, kind):
            self.build_fixes(kind)
            self.check_committed(kind)
            run_round(self.root, kind)
        self.build_fixes(kind)

    def check_committed(self, kind: str) -> None:
        """Raises Stop when the built work is not all committed: a review would not see it as it is."""
        left = changed_paths(self.root) if kind != "spec" else []
        if left:
            raise Stop("fix_setup", f"These files are not committed: {', '.join(left)}.")

    def questions(self, kind: str) -> str:
        """A sentence about the review's open questions, or ""."""
        count = len(reviews.open_questions(self.root, kind))
        what = "a question" if count == 1 else f"{count} questions"
        return f" The review left {what} for you to answer." if count else ""

    # --- The stages ---

    def planning(self) -> None:
        """The review of the spec, then the user reads it."""
        spec = read_text(os.path.join(self.root, SPEC))
        if not spec:
            raise Stop("fix_setup", "There is no spec yet. Invoke /plan-feature.")
        if re.search(r"^Status: draft[ \t]*$", spec, re.MULTILINE):
            raise Stop("fix_setup", "The spec is a draft: its planning is not finished. Invoke /plan-feature.")
        self.review("spec")
        message = f"The spec is reviewed. Read {SPEC}, then approve it or ask for changes.{self.questions('spec')}"
        raise Stop("approve_spec", message, expected=True)

    def tasks(self) -> None:
        """Writes the tasks from the spec. A spec the user changed is reviewed first."""
        if reviews.is_recheck(self.root, "spec"):
            self.review("spec")
            if reviews.open_questions(self.root, "spec"):
                message = f"The review of the changed spec needs you.{self.questions('spec')}"
                raise Stop("answer_questions", message, expected=True)
        spec = read_text(os.path.join(self.root, SPEC))
        self.step(
            "create-tasks",
            f"Write the tasks from the spec. Read {skill('create-tasks')} and follow it, up to its self-check. Do not "
            "move the stage: the pipeline does.",
        )
        if not self.exists(TASKS):
            raise Stop("fix_setup", f"create-tasks finished but wrote no {TASKS}.")
        if read_text(os.path.join(self.root, SPEC)) != spec:
            write_text(os.path.join(self.root, SPEC), spec)
            raise Stop("fix_setup", "create-tasks changed the spec you approved. The spec is as before. Run it again.")
        self.move("Build")

    def build(self) -> None:
        """Builds the tasks."""
        build_tasks(self.root)
        self.check_committed("build")
        while problem := self.clean_copy_problem():
            self.repair(problem)
            build_tasks(self.root)
            self.check_committed("build")
        self.move("User Review")

    def clean_copy_problem(self) -> str:
        """What fails in a clean copy of the last commit and not here, or "". Raises Stop when no test can run there."""
        say("Running the full suite in a clean copy")
        activity.update(self.root, doing="task")
        adapter = project.load(self.root).adapter
        suite = clean_copy.run_suite(
            self.root,
            adapter,
            "clean-copy",
            lambda copy: suites.run(self.root, adapter, "clean_copy", "clean-copy", copy),
        )
        if not suite.tests:
            message = (
                f"No test could run in a clean copy of the project: {suite.problem} The log is artifacts/clean-copy.log. "
                "A copy holds only what git holds. When it needs packages first, give the commands in workflow.json "
                'under "command", as "prepare".'
            )
            raise Stop("fix_setup", message)
        ran = {family(test) for test in suite.passed | suite.skipped}
        gone = sorted(test for test in passing.load(self.root, adapter) if family(test) not in ran)
        return suite.problem or (f"These tests run here and not there: {'; '.join(gone[:10])}" if gone else "")

    def repair(self, problem: str) -> None:
        """Adds a task for what fails in the clean copy. Raises Stop when the last task was one already."""
        last = read_tasks(self.root)[-1]
        problem = f"In a clean copy of the last commit, which holds only what git holds: {problem}"
        say(problem)
        if not last.id.endswith(CLEAN_COPY_TASK):
            goal, holds = "The project works in a clean copy", "The full suite passes in a new clone of the repository"
            hint = "Look for a file that git ignores or that was never added. The log is artifacts/clean-copy.log."
            add_task(self.root, CLEAN_COPY_TASK, goal, holds, f"{problem} {hint}")
            return
        reason, needs = "still fails in a clean copy", "A direction for this task, or 'retry as is'."
        Build(self.root, fixes=False).add_to_note(
            last, f"## Stopped: {reason}\n\n{problem}\n\n## Needed from the user\n\n{needs}\n"
        )
        set_status(self.root, last.id, f"Blocked - {reason}")
        data = {"task": last.id, "title": last.goal, "code": "clean_copy", "message": problem}
        events.emit(self.root, "task.blocked", data)
        raise Stop("unblock_task", f"{last.short_id} ({last.goal}): {reason}. {needs}")

    def user_review(self) -> None:
        """The review of the build, then the user's."""
        self.review("build")
        message = f"Every task is built and reviewed. Use the feature, then give feedback or accept it.{self.questions('build')}"
        raise Stop("review_feature", message, expected=True)

    def documentation(self) -> None:
        """Verifies the documentation, has it reviewed, and ends."""
        if not self.exists(VERIFIED):
            verified = self.step(
                "verify-documentation",
                f"Verify the documentation. Read {skill('verify-documentation')} and follow it, up to its commits. Do "
                "not move the stage: the pipeline reviews the documentation next.",
            )
            found = {"schema": SCHEMA_VERSION, "time": events.now(), "problems": verified["problems"]}
            write_json(os.path.join(self.root, VERIFIED), found)
        self.review("documentation")
        if reviews.result(self.root, "documentation") == "skipped":
            for problem in reviews.verified_problems(self.root):
                say(f"The documentation has a problem nobody reviewed: {problem}")
        if reviews.open_questions(self.root, "documentation"):
            message = f"The review of the documentation needs you.{self.questions('documentation')}"
            raise Stop("answer_questions", message, expected=True)
        self.move("Close")
        raise Stop("close_feature", "The feature is built, reviewed, and documented.", expected=True)

    def run(self) -> None:
        """Runs stage after stage until one raises Stop."""
        stages = {
            "Planning": self.planning,
            "Tasks": self.tasks,
            "Build": self.build,
            "User Review": self.user_review,
            "Documentation": self.documentation,
        }
        while True:
            try:
                stage = state.read_state(self.root).stage
            except state.Refused as error:
                raise Stop("fix_setup", str(error)) from error
            if stage not in stages:
                raise Stop("fix_setup", f"Nothing runs unattended at the stage '{stage}'. You start the next step.")
            stages[stage]()


def run(root: str, window: bool = True) -> int:
    """Runs the pipeline and tells the user how it ended. Exit code 0 when it got to a gate, 1 when it did not."""
    chosen = settings.load(root)
    if chosen.get("keep_awake"):
        desktop.keep_awake()
    try:
        with hold(root):
            if window and chosen.get("status_window"):
                desktop.open_window(root)
            begin(root, "feature")
            stop = None
            try:
                Pipeline(root).run()
            except Stop as reached:
                stop = reached
            finally:
                outcome = "error" if not stop else "gate" if stop.expected else "blocked"
                events.emit(root, "pipeline.stopped", {"work": "feature", "outcome": outcome})
    except Locked as error:  # the request on disk belongs to the pipeline that holds the lock
        print(error)
        return 1
    request = requests.open_request(root, stop.kind, str(stop))
    say(f"{request['title']}. {stop}" + (f" Next: {request['command']}" if request["command"] else ""))
    return 0 if stop.expected else 1
