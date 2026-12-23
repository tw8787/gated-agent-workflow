"""Builds the kanban's cards, one at a time, each in a fresh Claude run.

The loop, not the run, decides whether a card is done: it checks the branch,
the protected paths, the tests the card may touch, lint, the full suite, and
the commit plan, then makes the commits itself (card_check.py). A card that
fails is Blocked, with its reason in current/handoff-note.md, and the loop
stops for the user.

Everything resumes from disk. A card left In progress by a shutdown goes back
to To do with its partial work kept; the lock of a dead loop is cleared.

The loop never moves the state: the chain does, or the implement-cards skill.

    python scripts/run_agentic_loop.py [--fix-cards]
"""

import argparse
import os
import re
import sys
import time

import desktop
import project
import state
from card_check import COMMIT_PLAN, check_already_done, check_done, make_commits
from files import GitError, current_branch, git, read_text, remove, write_text
from kanban import Card, next_card, read_cards, set_status
from loop_log import card_units, format_estimate, log_card_time, now, say, seconds_per_unit, update_status
from run_claude import Locked, Run, loop_lock, run_claude

HANDOFF = "current/handoff-note.md"
SKILL = ".claude/skills/implement-cards/SKILL.md"
MODEL = "sonnet"
MARKER = r"CARD_DONE\s+card-\S+|CARD_ALREADY_DONE\s+card-\S+|NEEDS_INTERVENTION"

PROMPT = """\
Read {skill} and follow its Per-card process for one card.

Card: {card.id} - {card.goal}
PRD section: {card.prd_section}
Acceptance: {card.acceptance}
Tests: {card.tests}
Documentation to update: {card.docs}
Code files: {card.code_files}
Conventions: {conventions}
{feedback}{handoff}
Work the card. Do not commit and do not change any Status line: write {plan} as the skill describes, \
and the loop checks the card and makes the commits.
When the card is done, print exactly one marker on its own line: CARD_DONE {card.id}.
If an earlier card or round already did all of this card's work, so there is nothing to commit, \
print exactly one marker on its own line: CARD_ALREADY_DONE {card.id}.
If it cannot be done, write {note} as the skill describes and print exactly one marker on its own line: \
NEEDS_INTERVENTION.
"""

FEEDBACK = """
Feedback for this round (this is work; do not assume the Acceptance above is met - a Major update may have \
changed it, so check each criterion and each listed test against the code and build what is missing, test-first):
{text}
"""

EARLIER_NOTE = """
Handoff note for this card (an earlier run stopped on it - read it first, follow the user's fix direction, \
do not redo what it says was tried):
{text}
"""


class Stop(Exception):
    """Ends the loop with a message for the user."""


class Loop:
    """One run of the loop over the kanban."""

    def __init__(self, root: str, fix_cards: bool):
        self.root = root
        self.fix_cards = fix_cards
        self.started = now()

    def path(self, relative: str) -> str:
        """An absolute path in the project."""
        return os.path.join(self.root, relative)

    # --- Before the first card ---

    def check_ready(self) -> None:
        """Raises Stop unless the loop may run here and now."""
        try:
            self.project = project.load(self.root)
            current = state.read_state(self.root)
            allowed = state.loop_nodes(self.root, "agentic-fix-cards" if self.fix_cards else "agentic")
        except (project.ConfigError, state.Refused) as error:
            raise Stop(f"{error} Stop.") from error
        for needed in ("current/kanban.md", "current/prd.md", SKILL):
            if not os.path.isfile(self.path(needed)):
                raise Stop(f"{needed} is missing. Stop.")
        if not os.path.isfile(self.path(self.project.conventions)):
            raise Stop(f"{self.project.conventions}, the conventions workflow.json names, is missing. Stop.")
        problem = self.project.adapter.missing()
        if problem:
            raise Stop(f"{problem} Stop.")
        if current.node not in allowed:
            raise Stop(
                f".state.md says Current node: '{current.node}'. The state rules let this loop run only at: "
                f"{', '.join(allowed)}. Stop."
            )
        self.branch = state.branch_of(current.scope)
        if not self.branch or not state.branch_of(current.milestone):
            raise Stop(".state.md has no scope or milestone picked. Stop.")
        for document in (f"docs/scopes/{current.scope}", f"docs/milestones/{current.milestone}"):
            if not os.path.isfile(self.path(document)):
                raise Stop(f"{document} is missing. Stop. Files on disk win.")
        actual = current_branch(self.root)
        if actual != self.branch:
            raise Stop(f"Not on the scope branch. Expected {self.branch}, on {actual}. Stop.")

    def recover(self) -> None:
        """Puts a card a stopped loop left In progress back to To do, its partial work kept."""
        for card in read_cards(self.root):
            if card.status != "In progress":
                continue
            set_status(self.root, card.id, "To do")
            tree = git(self.root, "status", "--short").strip("\n")
            if tree:
                self.add_to_note(
                    card,
                    "## Partial attempt in the working tree\n\n"
                    f"A loop stopped while {card.id} was In progress (a shutdown, an update restart, or a closed "
                    f"session). Its uncommitted changes are still in the working tree:\n\n```\n{tree}\n```\n\n"
                    "Read git diff first. Keep what is right, finish the rest; nothing was deleted.\n",
                )
            say(f"Recovered {card.id}: it was left In progress; set back to To do.")

    # --- The handoff note ---

    def note_for(self, card: Card) -> str:
        """The handoff note when it is about this card, else ""."""
        text = read_text(self.path(HANDOFF))
        return text if card.id in text else ""

    def add_to_note(self, card: Card, section: str, header: str = "") -> None:
        """Adds a section to the card's note, starting the note when there is none."""
        start = self.note_for(card)
        if not start:
            start = f"# Handoff note - {card.id}\n\nCard: {card.id} - {card.goal}\n{header}"
        write_text(self.path(HANDOFF), f"{start}\n{section}")

    def block(self, card: Card, reason: str, detail: str, output: str) -> Stop:
        """Blocks the card, its reason in the handoff note. Returns the Stop to raise."""
        tree = git(self.root, "status", "--short").strip("\n") or "None."
        tail = "\n".join(output.splitlines()[-40:])
        self.add_to_note(
            card,
            f"## Stopped by the loop: {reason}\n\n{detail}\n\n"
            f"### Uncommitted changes in the working tree\n\n```\n{tree}\n```\n\n"
            f"### Run output (last 40 lines)\n\n```\n{tail}\n```\n",
            header=(
                f"Status: Blocked (failure-blocked) - {reason}\nPRD section: {card.prd_section}\n\n"
                "## Needed from the user\n\nA fix direction for this card, or 'retry as is'.\n"
            ),
        )
        set_status(self.root, card.id, f"Blocked (failure-blocked) - {reason} - see {HANDOFF}")
        return Stop(
            f"Card {card.id} is Blocked: {reason}. The reason is in {HANDOFF}. "
            "Next: invoke /implement-cards and give a fix direction."
        )

    # --- Progress ---

    def progress(self, card: Card | None = None, result: str = "") -> str:
        """Writes the progress to the status. Returns the time left, for a progress line."""
        cards = read_cards(self.root)
        done = sum(one.status == "Done" for one in cards)
        rate = seconds_per_unit(self.root)
        left = rate * sum(card_units(one.tests, one.code_files) for one in cards if one.status != "Done")
        mine = rate * card_units(card.tests, card.code_files) if card else 0
        fields = {
            "node": "Implement Cards", "state": "running", "needs_user": "",
            "progress_done": done, "progress_total": len(cards), "progress_unit": "cards",
            "progress_percent": 100 * done // len(cards) if cards else 0,
            # A card past its own estimate is still running: never count below a quarter of it.
            "eta_seconds": int(left), "eta_floor_seconds": int(left - mine * 0.75), "eta_from": now(),
            "eta_note": "then the Post-Implementation critic loop",
            "loop_started": self.started,
        }  # fmt: skip
        if card:
            fields["current"] = f"{card.id} - {card.goal}"
        if result:
            fields["last_result"] = result
        update_status(self.root, **fields)
        return format_estimate(left)

    # --- One card ---

    def pick(self) -> Card | None:
        """The next card to build, or None when all are Done. Raises Stop when none can be built."""
        cards = read_cards(self.root)
        if not cards:
            raise Stop("current/kanban.md has no cards. Stop. The kanban is malformed or empty.")
        unknown = [f"{card.id} (Status: {card.status_line})" for card in cards if card.status == "Unknown"]
        if unknown:
            raise Stop(
                f"Loop stopped: card(s) with an unknown Status: {', '.join(unknown)}. "
                "Status must be To do, In progress, Done, or Blocked."
            )
        card = next_card(cards)
        if card is None and any(one.status != "Done" for one in cards):
            blocked = ", ".join(one.id for one in cards if one.status == "Blocked")
            raise Stop(
                f"Loop stopped: no unblocked cards left, but not all cards are done. Blocked: {blocked}. "
                f"Next: read {HANDOFF}, then invoke /implement-cards and give a fix direction."
            )
        return card

    def reject_unfinished(self, card: Card, run: Run) -> None:
        """Raises Stop when the run did not report the card finished."""
        if run.outcome == "TurnCap":
            detail = "The run used its turns without finishing. A run that long is stuck: it is not retried."
            raise self.block(card, "reached the turn cap", detail, run.raw)
        if run.outcome == "Interrupted":
            detail = f"The run ended with no marker {run.attempts} times in a row. It was not a usage limit and not the turn cap."
            raise self.block(card, "ended without reporting", detail, run.raw)
        if run.outcome == "UsageLimit":
            detail = "The Claude usage limit stopped the run again and again. Nothing in the card failed."
            raise self.block(card, "usage limit, retry as is", detail, run.raw)
        if run.workflow_changes:
            detail = (
                f"These workflow files changed while the run worked: {', '.join(run.workflow_changes)}. A run never "
                "changes them. If the change was made by hand meanwhile, unblock the card and retry as is."
            )
            raise self.block(card, "workflow files changed during the run", detail, run.output)
        if run.marker("NEEDS_INTERVENTION"):
            if not self.note_for(card):
                detail = "The run printed NEEDS_INTERVENTION but wrote no handoff note for this card. Its last output is below."
                raise self.block(card, "asked for intervention without a handoff note", detail, run.raw)
            set_status(self.root, card.id, f"Blocked (failure-blocked) - see {HANDOFF}")
            raise Stop(
                f"Card {card.id} is Blocked: the run asked for intervention. The reason is in {HANDOFF}. "
                "Next: invoke /implement-cards and give a fix direction."
            )

    def build(self, card: Card) -> None:
        """Runs one card, checks it, and commits it. Raises Stop when it is not done."""
        note = self.note_for(card)
        resumed = bool(note or card.feedback)
        prompt = PROMPT.format(
            skill=SKILL, card=card, plan=COMMIT_PLAN, note=HANDOFF, conventions=self.project.conventions,
            feedback=FEEDBACK.format(text=card.feedback) if card.feedback else "",
            handoff=EARLIER_NOTE.format(text=note) if note else "",
        )  # fmt: skip
        set_status(self.root, card.id, "In progress")
        left = self.progress(card)
        cards = read_cards(self.root)
        number = sum(one.status == "Done" for one in cards) + 1
        say(f"{card.short_id} started ({number} of {len(cards)}, {left} left): {card.goal}")
        remove(self.path(COMMIT_PLAN))
        started = time.monotonic()
        run = run_claude(self.root, prompt, MODEL, card.id, "card", MARKER)
        self.reject_unfinished(card, run)

        update_status(self.root, step="Loop check: verifying the card and running the full suite")
        adapter = self.project.adapter
        if run.marker(rf"CARD_ALREADY_DONE\s+{re.escape(card.id)}"):
            marker, commits = "CARD_ALREADY_DONE", []
            problem, tests = check_already_done(self.root, adapter, self.branch, resumed)
        elif run.marker(rf"CARD_DONE\s+{re.escape(card.id)}"):
            marker = "CARD_DONE"
            problem, commits, tests = check_done(self.root, adapter, card, self.branch)
        else:
            raise self.block(card, "reported the wrong card", f"The run's marker does not name {card.id}.", run.raw)
        if problem:
            detail = f"The run reported {marker}, but the loop's own check found: {problem}"
            raise self.block(card, "failed the loop's check", detail, run.output)
        if commits:
            try:
                make_commits(self.root, commits)
            except GitError as error:
                detail = (
                    f"The card passed every check, but making its commits failed: {error}. "
                    "A commit hook may have refused it; it is never bypassed."
                )
                raise self.block(card, "a commit failed", detail, run.output) from error

        set_status(self.root, card.id, "Done")
        state.refresh(self.root)
        if self.note_for(card):
            remove(self.path(HANDOFF))
        seconds = time.monotonic() - started - run.wait_seconds
        if commits and not resumed:  # a resumed card is only part of one
            log_card_time(self.root, card.id, card_units(card.tests, card.code_files), seconds)
        how = f"done in {seconds / 60:.0f} min" if commits else "closed with nothing to commit (already done)"
        result = f"{card.short_id} {how}, suite {tests}/{tests} green"
        self.progress(result=result)
        say(result)

    def run(self) -> None:
        """Builds every card. Raises Stop when one is not done."""
        self.check_ready()
        try:
            with loop_lock(self.root):
                update_status(self.root, reset=True, node="Implement Cards", state="running", needs_user="")
                self.recover()
                while True:
                    card = self.pick()
                    if card is None:
                        return
                    self.build(card)
        except Locked as error:
            raise Stop(str(error)) from error


def run_loop(root: str, fix_cards: bool = False) -> bool:
    """Runs the loop, tells the user how it ended, and returns True when every card is Done."""
    desktop.keep_awake()
    try:
        Loop(root, fix_cards).run()
    except Stop as stop:
        say(str(stop))
        update_status(root, state="stopped", needs_user=str(stop), step="")
        desktop.notify("The loop needs attention", str(stop))
        return False
    say("Loop ended: all cards done.")
    update_status(root, state="finished", needs_user="User Review: playtest and review the scope.", step="")
    desktop.notify("All cards done", "Loop ended: all cards done.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fix-cards", action="store_true", help="build the fix cards a critic loop added")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    return 0 if run_loop(options.root, options.fix_cards) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
