"""Runs the cycle's unattended nodes, one after another, and stops only at a user gate.

From the Current node on disk it runs, in order:

    Planning Session      the PRD critic loop                    -> gate: the user reads the PRD
    Kanban                a PRD recheck if one is due, then create-kanban
    Implement Cards       the agentic loop
    User Review           the implementation critic loop         -> gate: the user reviews
    Verify Documentation  verify-documentation, its critic loop  -> done: ready to close

It derives every step from disk, so it resumes after any stop. The chain moves
the state itself, by the moves the state rules list for it; no Claude run may.

The last line printed is "CHAIN_RESULT: <gate prd | gate review | gate calls
<loop> | done | intervention>". Exit codes: 0 done, 2 a gate, 1 intervention.

    python scripts/run_chain.py [--no-watch]
"""

import argparse
import os
import sys

import desktop
import state
from files import read_text, write_text
from kanban import has_card_to_do
from loop_log import say, update_status
from run_agentic_loop import run_loop
from run_claude import run_claude
from run_critic_loop import folder_of, open_calls, rounds_done, run_round

CRITIC_NAMES = {
    "prd": "PRD critic",
    "implementation": "Post-Implementation critic",
    "documentation": "Documentation critic",
}
VERIFIED = "current/critic/documentation/verified"

NODE_PROMPT = """\
{instruction}

This run is unattended, started by scripts/run_chain.py, in a fresh context: there is no user to ask. Where the \
skill would stop to ask the user, stop instead: write what is needed to current/chain-handoff.md and print exactly \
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
                f"The {label} node did not finish ({run.outcome}). What it needs is in current/chain-handoff.md, "
                f"or in its last output: {run.tail(5)}"
            )
        if run.workflow_changes:
            raise intervention(f"Workflow files changed while {label} ran: {', '.join(run.workflow_changes)}.")
        say(f"{label} done")

    def fix_cards(self, loop: str) -> None:
        """Builds the fix cards a critic round added."""
        if loop != "prd" and has_card_to_do(self.root) and not run_loop(self.root, fix_cards=True):
            raise intervention(
                f"A fix card from the {loop} critic is Blocked. Next: invoke /implement-cards and give a fix direction."
            )

    def critics(self, loop: str) -> None:
        """Runs a critic loop's rounds until one is clean or 3 have run.

        Fix cards still To do when it starts are built first, so a resumed
        round never checks work that is not committed yet.
        """
        if not os.path.isfile(self.done_file(loop)):
            self.fix_cards(loop)
        while not os.path.isfile(self.done_file(loop)):
            number = rounds_done(self.root, loop) + 1
            say(f"{CRITIC_NAMES[loop]} round {number} started")
            result = run_round(self.root, loop)
            if result.kind == "failed":
                raise intervention(f"The {loop} critic loop failed: {result.problem}")
            say(f"{CRITIC_NAMES[loop]} round {number}: {result.kind}")
            self.fix_cards(loop)
            if result.kind in ("clean", "max-rounds"):
                write_text(self.done_file(loop), result.kind + "\n")

    # --- The nodes ---

    def planning_session(self) -> None:
        """The PRD critic loop, then the user reads the PRD."""
        if not self.exists("current/prd.md"):
            raise intervention("No PRD on disk: the Planning Session has not written it. Nothing for the chain to run.")
        self.critics("prd")
        result = read_text(self.done_file("prd")).strip()
        calls = f" Open calls are in {folder_of('prd')}/open-calls.md." if open_calls(self.root, "prd") else ""
        raise Stop(
            "gate prd",
            f"The PRD critic loop is done ({result}). Read current/prd.md, then approve it or ask for changes in the "
            f"Planning Session.{calls}",
        )

    def kanban(self) -> None:
        """Slices the PRD into cards. A Major update's PRD changes get a critic round first."""
        if self.exists("current/critic/prd/recheck-base.md") and not os.path.isfile(self.done_file("prd")):
            self.critics("prd")
            if open_calls(self.root, "prd"):
                raise Stop(
                    "gate calls prd",
                    "The PRD critic holds findings on the Major update that need a decision: "
                    f"{folder_of('prd')}/open-calls.md. Answer them in /user-review.",
                )
        self.node(
            "create-kanban",
            "Read .claude/skills/create-kanban/SKILL.md and follow it for this scope, up to its self-check. "
            "Do not invoke update-state: the chain moves the state when the kanban is written.",
        )
        if not self.exists("current/kanban.md"):
            raise intervention("create-kanban finished but wrote no current/kanban.md.")
        self.move("Implement Cards")

    def implement_cards(self) -> None:
        """Builds the cards."""
        if not run_loop(self.root):
            raise intervention(
                "A card is Blocked. Next: invoke /implement-cards, read current/handoff-note.md, and give a fix direction."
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
            "All cards are built and the Post-Implementation critic loop is done. Next: playtest and review the "
            f"scope, then invoke /user-review.{calls}",
        )

    def verify_documentation(self) -> None:
        """Verifies the Documentation, has it checked, and ends the chain."""
        if not self.exists(VERIFIED):
            self.node(
                "verify-documentation",
                "Read .claude/skills/verify-documentation/SKILL.md and follow it for this scope, up to and including "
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
        self.fix_cards("documentation")  # from the user's answers to the open calls
        self.move("Delete PRD + Kanban")
        raise Stop("done", "The scope is built, reviewed, and documented. Next: invoke /finish-scope to merge it.")

    def run(self) -> None:
        """Runs node after node until one raises Stop."""
        steps = {
            "Planning Session": self.planning_session,
            "Kanban": self.kanban,
            "Implement Cards": self.implement_cards,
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
                raise intervention(f"Current node is '{node}': nothing for the chain to run. The user starts the next step.")
            steps[node]()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-watch", action="store_true", help="do not open the watch window")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    desktop.keep_awake()
    if not options.no_watch:
        desktop.open_watcher(options.root)
    try:
        Chain(options.root).run()
    except Stop as stop:
        print(stop)
        needs = "Scope ready to close: invoke /finish-scope." if stop.result == "done" else str(stop)
        waiting = stop.result.startswith("gate")
        update_status(options.root, state="waiting for the user" if waiting else "stopped", needs_user=needs, step="")
        desktop.notify("The chain needs attention", str(stop))
        print(f"CHAIN_RESULT: {stop.result}")
        return 2 if waiting else 0 if stop.result == "done" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
