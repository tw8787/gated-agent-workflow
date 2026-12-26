"""Runs the release check's steps, one fresh Claude run each, then its scripted checks.

.workflow/release-check/plan.md lists the looks. For each one a run looks,
read-only, and writes its findings; then another run fixes what matters.
When every look is done, checks that use no Claude run: lint, leftovers, and
the full suite, in every variant the project's adapter names and in a clean
clone, with the same test count each time.

Every step is derived from disk, and a run's claim is checked before the next:
same branch, clean tree, no commit from a look. Bug hunts break the code on
purpose, in a clone in the temp folder, never in the repository.

Every end is a request to the user (reporting/requests.py).
"""

import os
import re
import subprocess
import time
from dataclasses import dataclass

from workflow.agents.runner import WHY_FAILED, Work, run_agent
from workflow.core import desktop, looks, project, rules, settings, state
from workflow.core.files import current_branch, git, head, read_text, remove, write_text
from workflow.core.paths import RELEASE_CHECK as FOLDER
from workflow.core.paths import skill
from workflow.pipeline import clean_copy
from workflow.pipeline.lock import Locked, hold
from workflow.reporting import activity, committed, events, requests, suites
from workflow.reporting.begin import begin
from workflow.reporting.console import say

SKILL = skill("release-check")
MAX_CHECK_ROUNDS = 3

PROMPT = """\
Read {skill} and do exactly one step of the release check. No one is here to answer: never ask.

Step: {id}
{instruction}
{notice}
Report succeeded only when the step is done and written to disk. If it cannot be done, report blocked or needs_input, \
with what is needed and what was tried.
"""


class Stop(Exception):
    """Ends the release check for the user."""


@dataclass(frozen=True)
class Step:
    """What to do next: look, fix, tick, checks, checks-fix, ready, or broken."""

    kind: str
    id: str
    look: str = ""
    systems: str = ""
    detail: str = ""


class ReleaseCheck:
    """The release check of one project."""

    def __init__(self, root: str):
        self.root = root
        self.clone = clean_copy.folder(root, "release-check")

    def path(self, name: str) -> str:
        """A file in the release check's folder."""
        return os.path.join(self.root, FOLDER, name)

    def check_ready(self) -> None:
        """Raises Stop unless the release check may run here and now."""
        try:
            self.adapter = project.load(self.root).adapter
            current = state.read_state(self.root)
            allowed = rules.command_stages("release-check")
        except (project.ConfigError, state.Refused, rules.RulesError) as error:
            raise Stop(str(error)) from error
        if not os.path.isfile(self.path("plan.md")):
            raise Stop(f"{FOLDER}/plan.md is missing: invoke /release-check, which writes it.")
        if current.stage not in allowed:
            raise Stop(f"The release check runs only at {', '.join(allowed)}. The work is at '{current.stage}'.")
        self.branch = state.milestone_branch(self.root, current)
        actual = current_branch(self.root)
        if not self.branch or actual != self.branch:
            raise Stop(f"Not on the milestone branch: expected '{self.branch}', on '{actual}'.")

    # --- What the files say ---

    def checks(self) -> dict:
        """The scripted checks' last result: status, commit, and failed rounds in a row."""
        text = read_text(self.path("checks.md"))

        def value(label: str, default: str) -> str:
            found = re.search(rf"^{label}:[ \t]*(\w+)", text, re.MULTILINE)
            return found.group(1) if found else default

        return {
            "status": value("Status", "Missing"),
            "commit": value("Commit", ""),
            "rounds": int(value("Failed rounds", "0")),
        }

    def next_step(self) -> Step:
        """The first thing not done, from the files on disk."""
        planned = looks.read_plan(self.root)
        if not planned:
            return Step("broken", "checks-fix", detail="plan.md lists no looks in the template's shape.")
        for look in planned:
            name, systems = look.name, look.systems
            if not look.looked:
                return Step("look", f"{name}-look", name, systems)
            if look.fixed:
                continue
            statuses = [one["status"] for one in looks.findings(self.root, name)]
            if "blocked" in statuses:
                return Step("broken", f"{name}-fix", name, detail=f"a finding in {name}.md is blocked.")
            if "open" in statuses:
                return Step("fix", f"{name}-fix", name, systems)
            return Step("tick", f"{name}-tick", name)
        checks = self.checks()
        current = checks["commit"] == head(self.root)
        if current and checks["status"] == "Passed":
            return Step("ready", "ready")
        if current and checks["status"] == "Failed":
            directed = re.search(r"^## Direction from the user\s*\S", self.handoff("checks-fix"), re.MULTILINE)
            if checks["rounds"] >= MAX_CHECK_ROUNDS and not directed:
                detail = f"the scripted checks failed {checks['rounds']} times; see {FOLDER}/checks.md."
                return Step("broken", "checks-fix", detail=detail)
            return Step("checks-fix", "checks-fix")
        return Step("checks", "checks")

    def tick_fixed(self, look: str) -> None:
        """Ticks a look's fix: it has no open finding left."""
        text = read_text(self.path("plan.md"))
        pattern = rf"(^- \[[xX]\] {re.escape(look)} looked[^\[\n]*\[) (\] fixed)"
        write_text(self.path("plan.md"), re.sub(pattern, r"\1x\2", text, count=1, flags=re.MULTILINE))

    # --- The handoff note ---

    def handoff(self, step: str) -> str:
        """The handoff note when it belongs to the step, else ""."""
        note = read_text(self.path("handoff-note.md"))
        return note if re.search(rf"^# Handoff note \S+ {re.escape(step)}\s*$", note, re.MULTILINE) else ""

    def write_handoff(self, step: str, reason: str, detail: str = "") -> None:
        """The loop's own note, when a run wrote none."""
        write_text(
            self.path("handoff-note.md"),
            f"# Handoff note - {step}\n\nStatus: Blocked - {reason}\n\n## What failed, and what was tried\n\n{reason}. "
            f"Written by the pipeline, from what it saw.\n\n{detail}\n\n## Needed from the user\n\nA fix direction for this "
            "step, or 'retry as is'.\n\n## Direction from the user\n",
        )

    # --- The scripted checks ---

    def run_checks(self) -> None:
        """Runs every check and writes checks.md."""
        commit, rounds, clock = head(self.root), self.checks()["rounds"], time.monotonic()
        activity.update(self.root, doing="checks")
        say("scripted checks started")
        problems = [
            self.adapter.lint(self.adapter.source_files())[:2000],
            *self.adapter.leftovers(),
            self.adapter.prepare(self.root),
        ]
        counts = {}
        for variant in self.adapter.variants():
            report = f"release-{variant.name}"
            suite = suites.run(self.root, self.adapter, "release_check", report, **variant.options)
            counts[variant.label] = suite.tests
            problems.append(suite.problem and f"{variant.label}: {suite.problem}")
        problem = clean_copy.make(self.root, self.adapter, self.clone)
        if not problem:
            suite = suites.run(self.root, self.adapter, "release_check", "release-clone", self.clone)
            counts["a clean clone"] = suite.tests
            problem = suite.problem and f"a clean clone: {suite.problem}"
        problems.append(problem)
        if len(set(counts.values())) > 1:
            problems.append(
                "the test counts differ: " + ", ".join(f"{label} {count}" for label, count in counts.items())
            )
        tree = git(self.root, "status", "--porcelain").strip()
        problems.append(tree and f"the checks left changes in the tree: {tree}")
        problems = [problem for problem in problems if problem]
        tests = next(iter(counts.values()), 0)
        body = (
            "\n".join(f"- {problem}" for problem in problems)
            or f"All clean: lint, leftovers, and the suite in {', '.join(counts)}."
        )
        write_text(
            self.path("checks.md"),
            f"# Scripted checks\n\nStatus: {'Failed' if problems else 'Passed'}\nCommit: {commit}\nTests: {tests}\n"
            f"Failed rounds: {rounds + 1 if problems else 0}\n\n{body}\n",
        )
        data = {"passed": not problems, "problems": len(problems), "seconds": round(time.monotonic() - clock, 1)}
        events.emit(self.root, "checks.completed", data)
        say(
            f"scripted checks failed: {len(problems)} problems"
            if problems
            else f"scripted checks passed, {tests} tests"
        )

    # --- A step run ---

    def instruction(self, step: Step) -> str:
        """What the run is asked to do."""
        if step.kind == "checks-fix":
            return (
                f"Fix what failed in {FOLDER}/checks.md, following 'checks-fix' in the section 'A fix'. "
                "Do not edit checks.md: the checks run again after you."
            )
        if step.kind == "fix":
            return (
                f"Fix the open findings in {FOLDER}/{step.look}.md, following the section 'A fix'. "
                f"When none is open, tick the look fixed in {FOLDER}/plan.md."
            )
        text = (
            f"Do the look '{step.look}', following the section 'A look'. Write {FOLDER}/{step.look}.md (if it exists, an "
            f"earlier run was cut off: go on from it), then tick the look looked in {FOLDER}/plan.md."
        )
        if step.look.startswith("hunt-"):
            junit = os.path.join(self.clone, "artifacts", "hunt.xml")
            os.makedirs(os.path.dirname(junit), exist_ok=True)
            command = subprocess.list2cmdline(self.adapter.suite_command(self.clone, junit)).replace("\\", "/")
            text += (
                f"\nSystems to hunt in: {step.systems}\nThe copy to experiment in and break: {self.clone}"
                f"\nIts full suite: {command}"
                "\nReport in `breaks` how many breaks you tried, and how many of them the tests noticed."
            )
        return text

    def problem_after(self, step: Step, run, before: str) -> str:
        """Why a run's claim does not hold, or ""."""
        if run.outcome == "failed":
            return WHY_FAILED[run.reason]
        if run.outcome != "succeeded":
            return f"{run.summary} {run.result['needs']}".strip()
        if run.workflow_changes:
            return f"workflow files changed while it ran: {', '.join(run.workflow_changes)}"
        if current_branch(self.root) != self.branch:
            return "the run left the milestone branch"
        if git(self.root, "status", "--porcelain").strip():
            return "the run reported done but left uncommitted changes"
        if step.kind == "look" and head(self.root) != before:
            return "a look made a commit; looks are read-only"
        if step.kind != "checks-fix" and self.next_step().id == step.id:
            return "the run reported done but the files on disk do not show it"
        return ""

    def run_step(self, step: Step) -> None:
        """Runs one step and checks its claim. Raises Stop when it is not done."""
        model = settings.load(self.root).get("models.review" if step.kind == "look" else "models.build")
        if step.kind == "look" and step.look.startswith("hunt-"):
            problem = clean_copy.make(self.root, self.adapter, self.clone)
            if problem:
                self.write_handoff(step.id, problem)
                raise Stop(f"The release check stopped: {problem}")
        notice = ""
        tree = git(self.root, "status", "--porcelain").strip()
        if tree:
            notice += (
                "\nThe working tree has uncommitted changes, most likely partial work from a cut-off run of this step. Read "
                "git status and git diff first, then finish or redo it. If the changes do not belong to this step, report "
                f"blocked and name them.\n{tree}\n"
            )
        note = self.handoff(step.id)
        if note:
            notice += f"\nAn earlier run stopped on this step. Follow the fix direction, and do not redo what was tried:\n{note}\n"
        say(f"{step.id} started ({model})")
        activity.update(self.root, doing=step.kind)
        before = head(self.root)
        prompt = PROMPT.format(
            skill=SKILL, id=step.id, instruction=self.instruction(step), notice=notice, folder=FOLDER
        )
        name = looks.step_of(step.look, step.kind) if step.look else step.id
        work = Work("release-check", name, look=step.look or None)
        run = run_agent(self.root, prompt, "result-step", model, step.id, work)
        committed.report(self.root, before, step=name, look=work.look)
        problem = self.problem_after(step, run, before)
        if problem:
            if self.handoff(step.id) in ("", note):
                self.write_handoff(step.id, problem, run.result.get("tried") or run.tail(5))
            raise Stop(f"{step.id} stopped: {problem}")
        if note:
            remove(self.path("handoff-note.md"))
        if step.look:
            data = {"look": step.look, "findings": looks.findings(self.root, step.look)}
            if step.kind == "look":
                data["breaks"] = run.result.get("breaks")
            events.emit(self.root, "look.completed" if step.kind == "look" else "look.fixed", data)
        if head(self.root) != before:
            has_remote = "origin" in git(self.root, "remote").split()
            push = ["git", "-C", self.root, "push", "origin", self.branch]
            if has_remote and subprocess.run(push, check=False).returncode:
                say(f"Pushing {self.branch} failed. The commits are safe here, and the next fix pushes again.")
        if step.kind == "checks-fix":  # the checks run again even when the fix needed no commit
            text = read_text(self.path("checks.md"))
            write_text(self.path("checks.md"), re.sub(r"^Status: Failed", "Status: Retry", text, flags=re.MULTILINE))
        say(f"{step.id} done")

    def run(self) -> None:
        """Runs step after step until the check is ready. Raises Stop when the user is needed."""
        problem = self.adapter.missing()
        if problem:
            raise Stop(problem)
        try:
            with hold(self.root, wait_for_orphans=True):
                begin(self.root, "release_check")
                outcome = "error"
                try:
                    self.go_on()
                    outcome = "gate"
                except Stop:
                    outcome = "blocked"
                    raise
                finally:
                    events.emit(self.root, "pipeline.stopped", {"work": "release_check", "outcome": outcome})
        finally:
            clean_copy.remove(self.clone)

    def go_on(self) -> None:
        """Does what is not done yet, one step at a time."""
        while True:
            step = self.next_step()
            if step.kind == "ready":
                return
            if step.kind == "broken":
                if not read_text(self.path("handoff-note.md")):
                    self.write_handoff(step.id, step.detail)
                raise Stop(f"The release check stopped: {step.detail}")
            if step.kind == "tick":
                self.tick_fixed(step.look)
            elif step.kind == "checks":
                self.run_checks()
            else:
                self.run_step(step)


def run(root: str, window: bool = True) -> int:
    """Runs the release check and tells the user how it ended. Exit code 0 when the milestone is ready."""
    check, chosen = ReleaseCheck(root), settings.load(root)
    kind, message = "approve_release", "Every look and every check is done."
    try:
        check.check_ready()
        if chosen.get("keep_awake"):
            desktop.keep_awake()
        if window and chosen.get("status_window"):
            desktop.open_window(root)
        check.run()
    except Locked as error:  # the request on disk belongs to the pipeline that holds the lock
        print(error)
        return 1
    except Stop as stop:
        kind, message = "unblock_release", str(stop)
    ready = kind == "approve_release"
    request = requests.open_request(root, kind, message)
    say(f"{request['title']}. {message} Next: {request['command']}")
    return 0 if ready else 1


def next_step(root: str) -> str:
    """The step a run would start with, for --dry-run."""
    check = ReleaseCheck(root)
    check.check_ready()
    step = check.next_step()
    return step.id + (f": {step.detail}" if step.detail else "")
