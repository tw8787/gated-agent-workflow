"""Where a project keeps its documents, and how it names its branches.

workflow.json may change both. What it leaves out has the default:

    "documents": {"features": "planning/features", "decisions": "planning/decisions.md"},
    "branches": {"feature": "feature/{name}"}

A pattern holds {nn} for a number, {slug} for lower-case words with hyphens, or
{name} for any name without a slash. The document is named after the last part
of the branch: the branch feature/login has the document login.md.
"""

import json
import os
import re
from dataclasses import dataclass

from workflow.core.files import read_text
from workflow.core.paths import PROJECT_FILE

DOCUMENTS = {
    "milestones": "docs/milestones",
    "features": "docs/features",
    "documentation": "docs/documentation",
    "decisions": "docs/decisions.md",
    "system_map": "docs/system-map.md",
}
FOLDERS = ("milestones", "features", "documentation")
BRANCHES = {"milestone": "milestone-{nn}-{slug}", "feature": "feature-{nn}-{slug}"}
PARTS = {"{nn}": (r"\d+", "01"), "{slug}": (r"[a-z0-9-]+", "example"), "{name}": (r"[A-Za-z0-9][\w.-]*", "example")}
ABOUT = {
    "milestones": "the milestone documents",
    "features": "the feature documents",
    "documentation": "the documentation of each system",
    "decisions": "the decisions",
    "system_map": "the system map",
}


class LayoutError(Exception):
    """workflow.json describes a layout that cannot be used."""


def _filled(pattern: str, which: int) -> str:
    """The pattern as a regular expression (0) or as an example (1)."""
    pieces = re.split(r"(\{\w+\})", pattern)
    return "".join(PARTS[one][which] if one in PARTS else re.escape(one) if which == 0 else one for one in pieces)


@dataclass(frozen=True)
class Layout:
    """The project's documents and branch patterns."""

    documents: dict
    branches: dict

    def path(self, name: str, file: str = "") -> str:
        """A document or folder, relative to the project, or a file in the folder."""
        return f"{self.documents[name]}/{file}" if file else self.documents[name]

    def kind(self, branch: str) -> str:
        """milestone, feature, or "" for a branch the workflow did not make."""
        return next((kind for kind, one in self.branches.items() if re.fullmatch(_filled(one, 0), branch)), "")

    def branch_of(self, kind: str, document: str) -> str:
        """The branch of a feature or milestone document, or "" when none is picked."""
        name = document.removesuffix(".md")
        return self.branches[kind].rpartition("/")[0] + "/" + name if name and "/" in self.branches[kind] else name

    def document_of(self, branch: str) -> str:
        """The name of the document a branch belongs to."""
        return f"{branch.rpartition('/')[2]}.md"

    def is_document(self, path: str) -> bool:
        """True for documentation, which goes in commits of its own."""
        places = ("docs", *self.documents.values())
        return any(f"{path}/".startswith(f"{place}/") for place in places)

    def moved(self, path: str) -> str:
        """Where a path under a default place belongs, when the project keeps that document elsewhere."""
        inside = [f"{path}/".startswith(f"{place}/") for place in self.documents.values()]
        for name, default in DOCUMENTS.items():
            if self.documents[name] != default and f"{path}/".startswith(f"{default}/") and not any(inside):
                return self.documents[name] + path[len(default) :]
        return ""

    def notice(self) -> str:
        """What an agent must know when the layout is not the default, or ""."""
        lines = [
            f"- `{DOCUMENTS[name]}` is `{place}` here: {ABOUT[name]}."
            for name, place in self.documents.items()
            if place != DOCUMENTS[name]
        ]
        for kind, pattern in self.branches.items():
            if pattern != BRANCHES[kind]:
                branch = _filled(pattern, 1)
                lines.append(
                    f"- A {kind} branch is named `{pattern}`, and its document after the last part of the branch: "
                    f"the branch `{branch}` has `{self.path(kind + 's', self.document_of(branch))}`."
                )
        if not lines:
            return ""
        return (
            "This project has its own layout. The skills and guides name the default places. Wherever one names a "
            "path or a branch below, use this project's instead, also in commands and links:\n" + "\n".join(lines)
        )


def from_config(config: dict) -> Layout:
    """The layout a workflow.json describes. Raises LayoutError with the reason when it cannot be used."""
    found = {}
    for section, defaults in (("documents", DOCUMENTS), ("branches", BRANCHES)):
        given = config.get(section, {})
        if not isinstance(given, dict) or not all(isinstance(value, str) for value in given.values()):
            raise LayoutError(f'{PROJECT_FILE}: "{section}" must hold names and texts.')
        unknown = set(given) - set(defaults)
        if unknown:
            known = ", ".join(defaults)
            raise LayoutError(f'{PROJECT_FILE}: "{section}" has no {", ".join(sorted(unknown))}. It has: {known}.')
        found[section] = {**defaults, **given}
    documents = {name: place.replace("\\", "/").strip("/") for name, place in found["documents"].items()}
    for name, place in documents.items():
        outside = not place or os.path.isabs(found["documents"][name]) or ":" in place
        if outside or any(part in ("", ".", "..") for part in place.split("/")):
            raise LayoutError(f"{PROJECT_FILE}: documents.{name} must be a path inside the project.")
        if (name in FOLDERS) == place.endswith(".md"):
            raise LayoutError(
                f"{PROJECT_FILE}: documents.{name} must be a {'folder' if name in FOLDERS else '.md file'}."
            )
    if len(set(documents.values())) < len(documents):
        raise LayoutError(f'{PROJECT_FILE}: two "documents" have the same path.')
    layout = Layout(documents, found["branches"])
    for kind, pattern in layout.branches.items():
        last = pattern.rpartition("/")[2]
        used = re.findall(r"\{\w*\}", pattern)
        if (
            not set(used) & {"{slug}", "{name}"}
            or not set(used) <= set(PARTS)
            or not re.search(r"\{(slug|name)\}", last)
        ):
            raise LayoutError(
                f"{PROJECT_FILE}: branches.{kind} needs {{slug}} or {{name}} in its last part, and may have {{nn}}."
            )
        if re.search(r"\{\w+\}", pattern.rpartition("/")[0]) or not re.fullmatch(r"[\w./{}-]+", pattern):
            raise LayoutError(f"{PROJECT_FILE}: branches.{kind} is not a branch name with a pattern in its last part.")
    if any(layout.kind(_filled(pattern, 1)) != kind for kind, pattern in layout.branches.items()) or (
        re.fullmatch(_filled(layout.branches["feature"], 0), _filled(layout.branches["milestone"], 1))
    ):
        raise LayoutError(f'{PROJECT_FILE}: the two "branches" must tell a feature from a milestone.')
    return layout


def load(root: str) -> Layout:
    """The project's layout. Without a workflow.json it is the default."""
    text = read_text(os.path.join(root, PROJECT_FILE))
    try:
        config = json.loads(text) if text else {}
    except ValueError as error:
        raise LayoutError(f"{PROJECT_FILE} is not valid JSON: {error}") from error
    return from_config(config if isinstance(config, dict) else {})
