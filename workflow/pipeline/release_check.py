"""Runs the release check's steps, one fresh Claude run each, then its scripted checks.

.workflow/release-check/plan.md lists the looks. For each one a run looks (Opus,
read-only) and writes its findings; then a run fixes what matters (Sonnet).
When every look is done, checks that use no Claude run: lint, leftovers, and
the full suite, in every variant the project's adapter names and in a clean
clone, with the same test count each time.

Every step is derived from disk, and a run's claim is checked before the next:
same branch, clean tree, no commit from a look. Bug hunts break the code on
purpose, in a clone in the temp folder, never in the repository.

The last line printed is "LOOP_RESULT: ready" or "LOOP_RESULT: intervention".

    python scripts/run_release_check.py [--dry-run] [--no-watch]
"""

import argparse
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass

import desktop
import project
import state
from files import current_branch, git, head, read_text, remove, write_text
from loop_log import say, update_status
from run_claude import Locked, loop_lock, run_claude

FOLDER = ".workflow/release-check"
SKILL = ".claude/skills/release-check/SKILL.md"
MAX_CHECK_ROUNDS = 3

PROMPT = """\
Release check step run: read {skill} and do exactly one step, as its section 'A step run' describes.

Step: {id}
{instruction}
{notice}
When the step is done and written to disk, print exactly one marker on its own line: RELEASE_STEP_DONE {id}
If it cannot be done, write {folder}/handoff-note.md from the skill's template and print exactly one marker on its \
own line: NEEDS_INTERVENTION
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
        name = hashlib.sha256(os.path.abspath(root).encode()).hexdigest()[:8]
        self.clone = os.path.join(tempfile.gettempdir(), f"release-check-{name}")

    def path(self, name: str) -> str:
        """A file in the release check's folder."""
        return os.path.join(self.root, FOLDER, name)

    def check_ready(self) -> None:
        """Raises Stop unless the release check may run here and now."""
        try:
            self.adapter = project.load(self.root).adapter
            current = state.read_state(self.root)
            allowed = state.loop_nodes(self.root, "release-check")
        except (project.ConfigError, state.Refused) as error:
            raise Stop(str(error)) from error
        if not os.path.isfile(self.path("plan.md")):
            raise Stop(f"{FOLDER}/plan.md is missing: invoke /release-check, which writes it.")
        if current.node not in allowed:
            raise Stop(
                f"Current node is '{current.node}'. The state rules let the release check run only at: {', '.join(allowed)}."
            )
        self.branch = state.branch_of(current.milestone)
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

    def finding_statuses(self, look: str) -> list[str]:
        """The last Status word of every finding in a look's file."""
        blocks = re.findall(r"^- F\d+ .*?(?=^- |^#|\Z)", read_text(self.path(f"{look}.md")), re.MULTILINE | re.DOTALL)
        return [(re.findall(r"Status:[ \t]*([a-z]+)", block) or ["open"])[-1] for block in blocks]

    def next_step(self) -> Step:
        """The first thing not done, from the files on disk."""
        looks = re.findall(
            r"^- \[([ xX])\] ([a-z0-9-]+) looked[^\[\n]*\[([ xX])\] fixed[ \t]*(?:\S+[ \t]+(.*?))?[ \t]*$",
            read_text(self.path("plan.md")),
            re.MULTILINE,
        )
        if not looks:
            return Step("broken", "checks-fix", detail="plan.md lists no looks in the template's shape.")
        for looked, name, fixed, systems in looks:
            if looked == " ":
                return Step("look", f"{name}-look", name, systems)
            if fixed != " ":
                continue
            statuses = self.finding_statuses(name)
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
            directed = re.search(r"^## Fix direction from the user\s*\S", self.handoff("checks-fix"), re.MULTILINE)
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
            f"Written by the loop, from what it saw.\n\n{detail}\n\n## Needed from the user\n\nA fix direction for this "
            "step, or 'retry as is'.\n\n## Fix direction from the user\n",
        )

    # --- The clone ---

    def remove_clone(self) -> None:
        """Deletes the clone. Git marks its object files read-only."""

        def writable(function, path, _):
            os.chmod(path, stat.S_IRWXU)
            function(path)

        if os.path.isdir(self.clone):
            shutil.rmtree(self.clone, onerror=writable)

    def make_clone(self) -> str:
        """A fresh clone of this commit, ready for its tests. Returns the problem, or ""."""
        self.remove_clone()
        git(self.root, "clone", "--quiet", "--no-hardlinks", self.root, self.clone)
        return self.adapter.prepare(self.clone)

    # --- The scripted checks ---

    def run_checks(self) -> None:
        """Runs every check and writes checks.md."""
        commit, rounds = head(self.root), self.checks()["rounds"]
        update_status(
            self.root, state="running", needs_user="", current="scripted checks", step="Checking lint and leftovers"
        )
        say("scripted checks started")
        problems = [
            self.adapter.lint(self.adapter.source_files())[:2000],
            *self.adapter.leftovers(),
            self.adapter.prepare(self.root),
        ]
        counts = {}
        for variant in self.adapter.variants():
            update_status(self.root, step=f"Running the full suite: {variant.label}")
            suite = self.adapter.run_suite(self.root, f"release-{variant.name}", **variant.options)
            counts[variant.label] = suite.tests
            problems.append(suite.problem and f"{variant.label}: {suite.problem}")
        update_status(self.root, step="Running the full suite in a clean clone")
        problem = self.make_clone()
        if not problem:
            suite = self.adapter.run_suite(self.clone, "release-clone")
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
                "Do not edit checks.md: the loop runs the checks again."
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
            )
        return text

    def problem_after(self, step: Step, run, before: str) -> str:
        """Why a run's claim does not hold, or ""."""
        if run.marker("NEEDS_INTERVENTION"):
            return "the step asked for the user"
        if not run.marker(rf"RELEASE_STEP_DONE\s+{re.escape(step.id)}"):
            return {
                "TurnCap": "the run reached the turn cap: it is stuck, so it is not run again",
                "UsageLimit": "the usage limit stopped the run again and again",
            }.get(run.outcome, "the run ended without reporting this step")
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
        model = "opus" if step.kind == "look" else "sonnet"
        if step.kind == "look" and step.look.startswith("hunt-"):
            problem = self.make_clone()
            if problem:
                self.write_handoff(step.id, problem)
                raise Stop(f"The release check stopped: {problem}")
        notice = ""
        tree = git(self.root, "status", "--porcelain").strip()
        if tree:
            notice += (
                "\nThe working tree has uncommitted changes, most likely partial work from a cut-off run of this step. Read "
                "git status and git diff first, then finish or redo it. If the changes do not belong to this step, stop with "
                f"NEEDS_INTERVENTION and name them.\n{tree}\n"
            )
        note = self.handoff(step.id)
        if note:
            notice += f"\nAn earlier run stopped on this step. Follow the fix direction, and do not redo what was tried:\n{note}\n"
        say(f"{step.id} started ({model})")
        update_status(self.root, state="running", needs_user="", current=step.id)
        before = head(self.root)
        prompt = PROMPT.format(
            skill=SKILL, id=step.id, instruction=self.instruction(step), notice=notice, folder=FOLDER
        )
        run = run_claude(
            self.root, prompt, model, step.id, "release-check", r"RELEASE_STEP_DONE\s+\S+|NEEDS_INTERVENTION"
        )
        problem = self.problem_after(step, run, before)
        if problem:
            if self.handoff(step.id) in ("", note):
                self.write_handoff(step.id, problem, "\n".join(run.raw.splitlines()[-5:]))
            raise Stop(f"The release check stopped at {step.id}: {problem}. Next: invoke /release-check.")
        if note:
            remove(self.path("handoff-note.md"))
        if head(self.root) != before:
            publisher = os.path.join(os.path.dirname(os.path.abspath(__file__)), "git_publish.py")
            if subprocess.run([sys.executable, publisher, "push", self.branch], cwd=self.root, check=False).returncode:
                print(
                    f"Warning: pushing {self.branch} failed. The commits are safe locally; the next fix pushes again."
                )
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
            with loop_lock(self.root, wait_for_orphans=True):
                update_status(self.root, reset=True, node="Release check", state="running", needs_user="")
                while True:
                    step = self.next_step()
                    if step.kind == "ready":
                        return
                    if step.kind == "broken":
                        if not read_text(self.path("handoff-note.md")):
                            self.write_handoff(step.id, step.detail)
                        raise Stop(f"The release check stopped: {step.detail} Next: invoke /release-check.")
                    if step.kind == "tick":
                        self.tick_fixed(step.look)
                    elif step.kind == "checks":
                        self.run_checks()
                    else:
                        self.run_step(step)
        except Locked as error:
            raise Stop(str(error)) from error
        finally:
            self.remove_clone()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print the next step and stop")
    parser.add_argument("--no-watch", action="store_true", help="do not open the watch window")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    check = ReleaseCheck(options.root)
    message, code = (
        "The release check is done. Next: the release question, in the session that launched it, or /release-check.",
        0,
    )
    try:
        check.check_ready()
        if options.dry_run:
            step = check.next_step()
            print(f"Next step: {step.id}" + (f" - {step.detail}" if step.detail else ""))
            return 0
        desktop.keep_awake()
        if not options.no_watch:
            desktop.open_watcher(options.root)
        check.run()
    except Stop as stop:
        message, code = str(stop), 1
    print(message)
    update_status(options.root, node="Release check", state="stopped", needs_user=message, step="")
    desktop.notify("The release check needs attention", message)
    print(f"LOOP_RESULT: {'intervention' if code else 'ready'}")
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
