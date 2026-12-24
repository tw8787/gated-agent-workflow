"""Runs the cycle's unattended nodes, one after another, and stops only at a user gate.

From the Current node on disk it runs, in order:

    Planning Session      the spec critic loop                    -> gate: the user reads the spec
    Task list                a spec recheck if one is due, then create-tasks
    Implement Tasks       the task loop
    User Review           the implementation critic loop         -> gate: the user reviews
    Verify Documentation  verify-documentation, its critic loop  -> done: ready to close

It derives every step from disk, so it resumes after any stop. The chain moves
the state itself, by the moves the state rules list for it; no Claude run may.

The last line printed is "CHAIN_RESULT: <gate spec | gate review | gate calls
<loop> | done | intervention>". Exit codes: 0 done or a gate, 1 intervention.

    python scripts/run_chain.py [--no-watch]
"""

import argparse
import os
import re
import sys

import desktop
import state
from files import read_text, write_text
from loop_log import say, update_status
from run_claude import Locked, loop_lock, run_claude
from run_critic_loop import folder_of, open_calls, rounds_done, run_round
from run_task_loop import run_loop
from task_list import has_task_to_do

CRITIC_NAMES = {
    "spec": "Spec critic",
    "implementation": "Implementation critic",
    "documentation": "Documentation critic",
}
VERIFIED = ".workflow/critic/documentation/verified"

NODE_PROMPT = """\
{instruction}

This run is unattended, started by scripts/run_chain.py, in a fresh context: there is no user to ask. Where the \
skill would stop to ask the user, stop instead: write what is needed to .workflow/chain-handoff.md and print exactly \
one marker on its own line: NEEDS_INTERVENTION
When the node is done and written to disk, print exactly one marker on its own line: NODE_DONE
"""


class Stop(Exception):
    """Ends the chain: at a gate, at the end, or for an intervention."""

    def __init__(self, result: str, message: str):
        super().__init__(message)
        self.result = result


def intervention(message: str) -> Stop:
    """A stop because something went wrong."""
    return Stop("intervention", message)


class Chain:
    """The chain in one project."""

    def __init__(self, root: str):
        self.root = root

    def exists(self, relative: str) -> bool:
        """True when the project has the file."""
        return os.path.isfile(os.path.join(self.root, relative))

    def done_file(self, loop: str) -> str:
        """The file that marks a critic loop finished."""
        return os.path.join(self.root, folder_of(loop), "done")

    def move(self, destination: str) -> None:
        """Moves the state, or stops the chain with the reason it cannot."""
        try:
            state.move(self.root, destination, by="chain")
        except state.Refused as error:
            raise intervention(f"The chain could not move the state to {destination}: {error}") from error

    def node(self, label: str, instruction: str) -> None:
        """Runs one node's skill in a fresh run."""
        update_status(self.root, node=label, state="running", current=label, needs_user="")
        say(f"{label} started")
        prompt = NODE_PROMPT.format(instruction=instruction)
        run = run_claude(self.root, prompt, "opus", label, "chain", "NODE_DONE|NEEDS_INTERVENTION")
        if run.outcome != "Reported" or not run.marker("NODE_DONE"):
            raise intervention(
                f"The {label} node did not finish ({run.outcome}). What it needs is in .workflow/chain-handoff.md, "
                f"or in its last output: {run.tail(5)}"
            )
        if run.workflow_changes:
            raise intervention(f"Workflow files changed while {label} ran: {', '.join(run.workflow_changes)}.")
        say(f"{label} done")

    def fix_tasks(self, loop: str) -> None:
        """Builds the fix tasks a critic round added."""
        if loop != "spec" and has_task_to_do(self.root) and not run_loop(self.root, fix_tasks=True):
            raise intervention(
                f"A fix task from the {loop} critic is Blocked. Next: invoke /implement-tasks and give a fix direction."
            )

    def critics(self, loop: str) -> None:
        """Runs a critic loop's rounds until one is clean or 3 have run.

        Fix tasks still To do when it starts are built first, so a resumed
        round never checks work that is not committed yet.
        """
        if not os.path.isfile(self.done_file(loop)):
            self.fix_tasks(loop)
        while not os.path.isfile(self.done_file(loop)):
            number = rounds_done(self.root, loop) + 1
            say(f"{CRITIC_NAMES[loop]} round {number} started")
            result = run_round(self.root, loop)
            if result.kind == "failed":
                raise intervention(f"The {loop} critic loop failed: {result.problem}")
            say(f"{CRITIC_NAMES[loop]} round {number}: {result.kind}")
            self.fix_tasks(loop)
            if result.kind in ("clean", "max-rounds"):
                write_text(self.done_file(loop), result.kind + "\n")

    # --- The nodes ---

    def planning_session(self) -> None:
        """The spec critic loop, then the user reads the spec."""
        if not self.exists(".workflow/spec.md"):
            raise intervention(
                "No spec on disk: the Planning Session has not written it. Nothing for the chain to run."
            )
        if re.search(r"^Status: draft[ \t]*$", read_text(os.path.join(self.root, ".workflow/spec.md")), re.MULTILINE):
            raise intervention(
                "The spec is a draft: the Planning Session has not finished it. Invoke /planning-session."
            )
        self.critics("spec")
        result = read_text(self.done_file("spec")).strip()
        calls = f" Open calls are in {folder_of('spec')}/open-calls.md." if open_calls(self.root, "spec") else ""
        raise Stop(
            "gate spec",
            f"The spec critic loop is done ({result}). Read .workflow/spec.md, then approve it or ask for changes in the "
            f"Planning Session.{calls}",
        )

    def tasks(self) -> None:
        """Slices the spec into tasks. A Major update's spec changes get a critic round first."""
        if self.exists(".workflow/critic/spec/recheck-base.md") and not os.path.isfile(self.done_file("spec")):
            self.critics("spec")
            if open_calls(self.root, "spec"):
                raise Stop(
                    "gate calls spec",
                    "The spec critic holds findings on the Major update that need a decision: "
                    f"{folder_of('spec')}/open-calls.md. Answer them in /user-review.",
                )
        self.node(
            "create-tasks",
            "Read .claude/skills/create-tasks/SKILL.md and follow it for this feature, up to its self-check. "
            "Do not invoke update-state: the chain moves the state when the task list is written.",
        )
        if not self.exists(".workflow/tasks.md"):
            raise intervention("create-tasks finished but wrote no .workflow/tasks.md.")
        self.move("Implement Tasks")

    def implement_tasks(self) -> None:
        """Builds the tasks."""
        if not run_loop(self.root):
            raise intervention(
                "A task is Blocked. Next: invoke /implement-tasks, read .workflow/handoff-note.md, and give a fix direction."
            )
        self.move("User Review")

    def user_review(self) -> None:
        """The implementation critic loop, then the user reviews."""
        self.critics("implementation")
        calls = ""
        if open_calls(self.root, "implementation"):
            calls = f" The critic holds findings that need a decision in {folder_of('implementation')}/open-calls.md."
        raise Stop(
            "gate review",
            "All tasks are built and the Implementation critic loop is done. Next: playtest and review the "
            f"feature, then invoke /user-review.{calls}",
        )

    def verify_documentation(self) -> None:
        """Verifies the Documentation, has it checked, and ends the chain."""
        if not self.exists(VERIFIED):
            self.node(
                "verify-documentation",
                "Read .claude/skills/verify-documentation/SKILL.md and follow it for this feature, up to and including "
                "committing the verified Documentation. Do not move the state: the chain runs the Documentation "
                f"critic loop next. When done, write {VERIFIED}.",
            )
            if not self.exists(VERIFIED):
                raise intervention(f"verify-documentation finished but did not write {VERIFIED}.")
        self.critics("documentation")
        if open_calls(self.root, "documentation"):
            raise Stop(
                "gate calls documentation",
                "The Documentation critic holds findings that need a decision: "
                f"{folder_of('documentation')}/open-calls.md. Answer them in /user-review.",
            )
        self.fix_tasks("documentation")  # from the user's answers to the open calls
        self.move("Close Feature")
        raise Stop("done", "The feature is built, reviewed, and documented. Next: invoke /finish-feature to merge it.")

    def run(self) -> None:
        """Runs node after node until one raises Stop."""
        steps = {
            "Planning Session": self.planning_session,
            "Tasks": self.tasks,
            "Implement Tasks": self.implement_tasks,
            "User Review": self.user_review,
            "Verify Documentation": self.verify_documentation,
        }
        while True:
            try:
                node = state.read_state(self.root).node
            except state.Refused as error:
                raise intervention(f"{error} Stop.") from error
            update_status(self.root, reset=True, node=node, state="running", needs_user="")
            if node not in steps:
                raise intervention(
                    f"Current node is '{node}': nothing for the chain to run. The user starts the next step."
                )
            steps[node]()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-watch", action="store_true", help="do not open the watch window")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    desktop.keep_awake()
    try:
        with loop_lock(options.root):
            if not options.no_watch:
                desktop.open_watcher(options.root)
            Chain(options.root).run()
    except Locked as error:  # the status on disk belongs to the loop that holds the lock
        print(error)
        print("CHAIN_RESULT: intervention")
        return 1
    except Stop as stop:
        print(stop)
        needs = "Feature ready to close: invoke /finish-feature." if stop.result == "done" else str(stop)
        waiting = stop.result.startswith("gate")
        update_status(options.root, state="waiting for the user" if waiting else "stopped", needs_user=needs, step="")
        desktop.notify("The chain needs attention", str(stop))
        print(f"CHAIN_RESULT: {stop.result}")
        return 0 if waiting or stop.result == "done" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
