"""The plan of a release check: which looks it has, and how far each is."""

import os
import re
from dataclasses import dataclass

from workflow.core.files import read_text
from workflow.core.paths import RELEASE_CHECK

NAMES = {"duplication": "Duplication", "docs": "Documents", "decisions": "Decisions"}


@dataclass(frozen=True)
class Look:
    """One line of plan.md."""

    name: str
    looked: bool
    fixed: bool
    systems: str

    @property
    def title(self) -> str:
        """The look in words, such as "Bug hunt: saves"."""
        if self.name.startswith("hunt-"):
            return f"Bug hunt: {self.name.removeprefix('hunt-').replace('-', ' ')}"
        return NAMES.get(self.name, self.name.replace("-", " ").capitalize())


def step_of(look: str, part: str) -> str:
    """The kind of step, which is the same for every bug hunt: "hunt-look", "docs-fix"."""
    return f"{'hunt' if look.startswith('hunt-') else look}-{part}"


def read_plan(root: str) -> list[Look]:
    """The looks of plan.md, in order."""
    found = re.findall(
        r"^- \[([ xX])\] ([a-z0-9-]+) looked[^\[\n]*\[([ xX])\] fixed[ \t]*(?:\S+[ \t]+(.*?))?[ \t]*$",
        read_text(os.path.join(root, RELEASE_CHECK, "plan.md")),
        re.MULTILINE,
    )
    return [Look(name, looked != " ", fixed != " ", systems) for looked, name, fixed, systems in found]


def findings(root: str, look: str) -> list[dict]:
    """The findings of a look, without their text: its file has that."""
    text = read_text(os.path.join(root, RELEASE_CHECK, f"{look}.md"))
    found = []
    for block in re.findall(r"^- F\d+ .*?(?=^- |^#|\Z)", text, re.MULTILINE | re.DOTALL):
        head = re.match(r"- (F\d+) (?:\[([^\]\n]*)\])?[ \t]*(?:`([^`\n]*)`)?", block)
        status = (re.findall(r"Status:[ \t]*([a-z]+)", block) or ["open"])[-1]
        found.append({"id": head[1], "type": head[2] or "", "where": head[3] or "", "status": status})
    return found
