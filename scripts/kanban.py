"""Reads and updates the cards in current/kanban.md."""

import os
import re
from dataclasses import dataclass, field

from files import read_text, write_text

FILE = "current/kanban.md"
STATUSES = ("To do", "In progress", "Done")


@dataclass(frozen=True)
class Card:
    """One card, as create-kanban writes it."""

    id: str
    goal: str
    acceptance: str
    feedback: str
    prd_section: str
    tests: str
    docs: str
    code_files: str
    status_line: str
    depends_on: list[str] = field(default_factory=list)

    @property
    def short_id(self) -> str:
        """ "card-19" from "card-19-gold-widening", for progress lines."""
        return re.match(r"card-\d+", self.id).group()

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


def read_cards(root: str) -> list[Card]:
    """Every card, in build order."""
    cards = []
    pattern = r"^### (card-\d+-[a-z0-9-]+): (.+?)$\n(.*?)(?=^### |\Z)"
    for name, goal, body in re.findall(pattern, read_text(os.path.join(root, FILE)), re.MULTILINE | re.DOTALL):

        def line(label: str, body: str = body) -> str:
            found = re.search(rf"^- {label}: (.+)$", body, re.MULTILINE)
            return found.group(1).strip() if found else ""

        depends = line("Depends on")
        cards.append(
            Card(
                id=name,
                goal=goal.strip(),
                acceptance=_acceptance(body),
                feedback="\n".join(found.strip() for found in re.findall(r"^- Feedback\b.*$", body, re.MULTILINE)),
                prd_section=line("PRD section"),
                tests=line("Tests"),
                docs=line("Documentation to update"),
                code_files=line("Code files"),
                status_line=line("Status"),
                depends_on=[] if depends in ("", "none") else [part.strip() for part in depends.split(",") if part.strip()],
            )
        )
    return cards


def set_status(root: str, card: str, status: str) -> None:
    """Sets one card's Status line; no other line changes. Raises KeyError when there is none."""
    path = os.path.join(root, FILE)
    text = read_text(path)
    pattern = rf"(^### {re.escape(card)}:(?:(?!^### ).)*?^- Status: )[^\n]*"
    updated, count = re.subn(pattern, lambda found: found.group(1) + status, text, count=1, flags=re.MULTILINE | re.DOTALL)
    if not count:
        raise KeyError(f"The kanban has no card {card} with a Status line.")
    write_text(path, updated)


def next_card(cards: list[Card]) -> Card | None:
    """The first card To do whose dependencies are all Done."""
    done = {card.id for card in cards if card.status == "Done"}
    return next((card for card in cards if card.status == "To do" and done.issuperset(card.depends_on)), None)


def has_card_to_do(root: str) -> bool:
    """True when a card is To do, such as a fix card a triage added."""
    return any(card.status == "To do" for card in read_cards(root))
