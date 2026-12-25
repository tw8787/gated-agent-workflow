"""What a review leaves on disk, and what it means.

.workflow/reviews/<kind>/ holds one review of the spec, the build, or the
documentation:

    round-<n>-reviewer-<k>.json   what a reviewer checked and found
    round-<n>-triage.json         the verdict on every finding
    round-<n>-base.txt (or .md)   what the next round compares with
    recheck.txt (or .md)          set when only what changed since is checked
    reviewed.txt (or .md)         what a finished review holds for: the commit, or the spec itself
    answers.json                  the user's answers to the open questions
    result.json                   how the review ended

A review that is started again is kept beside it as <kind>-pass-<n>.
"""

import glob
import os
import re

from workflow import SCHEMA_VERSION
from workflow.core import layout
from workflow.core.files import (
    GitError,
    changed_paths,
    git,
    head,
    read_json,
    read_text,
    write_json,
    write_text,
)
from workflow.core.paths import REVIEWS, SPEC

KINDS = ("spec", "build", "documentation")


def folder(root: str, kind: str) -> str:
    """The review's folder."""
    return os.path.join(root, REVIEWS, kind)


def rounds_done(root: str, kind: str) -> int:
    """How many rounds have a triage on disk."""
    return len(glob.glob(os.path.join(glob.escape(folder(root, kind)), "round-*-triage.json")))


def verdicts(root: str, kind: str) -> list[dict]:
    """Every verdict of the review, oldest first, each with its id: "r1-3" is round 1's third."""
    found = []
    for number in range(1, rounds_done(root, kind) + 1):
        triage = read_json(os.path.join(folder(root, kind), f"round-{number}-triage.json"))
        for index, verdict in enumerate(triage.get("verdicts", []), 1):
            found.append({**verdict, "id": f"r{number}-{index}", "round": number})
    return found


def rejected(root: str, kind: str) -> list[dict]:
    """The findings a triage rejected. They are not raised again without new evidence."""
    return [verdict for verdict in verdicts(root, kind) if verdict["verdict"] == "rejected"]


def answers(root: str, kind: str) -> dict:
    """The user's answers, by the question's id."""
    return read_json(os.path.join(folder(root, kind), "answers.json"))


def open_questions(root: str, kind: str) -> list[dict]:
    """The findings only the user can decide, not answered yet."""
    answered = answers(root, kind)
    return [one for one in verdicts(root, kind) if one["verdict"] == "question" and one["id"] not in answered]


def answer(root: str, kind: str, question: str, text: str) -> None:
    """Records the user's answer. Raises KeyError when there is no such open question."""
    if question not in {one["id"] for one in open_questions(root, kind)}:
        raise KeyError(question)
    write_json(os.path.join(folder(root, kind), "answers.json"), {**answers(root, kind), question: text})


def result(root: str, kind: str) -> str:
    """How the review ended: clean, max_rounds, skipped, or "" while it has not."""
    return str(read_json(os.path.join(folder(root, kind), "result.json")).get("result", ""))


def is_finished(root: str, kind: str) -> bool:
    """True when the review has ended."""
    return bool(result(root, kind))


def finish(root: str, kind: str, how: str) -> None:
    """Ends the review, and records what it holds for. One that was turned off holds for whatever there is."""
    if how != "skipped":
        _save_base(root, kind, "reviewed")
    write_json(os.path.join(folder(root, kind), "result.json"), {"schema": SCHEMA_VERSION, "result": how})


def _reviewed(root: str, kind: str) -> str:
    return read_text(os.path.join(folder(root, kind), _base_name(kind, "reviewed")))


def changed_since(root: str, kind: str, commit: str = "") -> list[str]:
    """What changed after the finished review, so that it no longer holds. Up to a commit, or up to now.

    Documents do not count for the review of the build: decisions are recorded after it, and
    the documentation has a review of its own, for which only the decisions do not count.
    """
    reviewed = _reviewed(root, kind)
    if not reviewed:
        return []
    if kind == "spec":

        def lines(text: str) -> list[str]:
            return [line.rstrip() for line in text.strip().split("\n")]

        return [] if lines(reviewed) == lines(read_text(os.path.join(root, SPEC))) else [SPEC]
    try:
        names = git(root, "diff", "--name-only", "--no-renames", "-z", reviewed.strip(), commit or "HEAD").split("\0")
    except GitError:
        return ["the history"]  # the reviewed commit is gone
    changed = {name for name in names if name} | (set() if commit else set(changed_paths(root)))
    places = layout.load(root)

    def counts(path: str) -> bool:
        if kind == "documentation":
            return path != places.path("decisions")
        return not places.is_document(path) and not ("/" not in path and path.endswith(".md"))

    return sorted(filter(counts, changed))


def carry_over(root: str, start: str) -> None:
    """Lets the finished reviews hold for what the pipeline has just committed on top of the start commit.

    These are the fixes a review asked for, checked like every task. A change somebody else made is not carried over.
    """
    for kind in ("build", "documentation"):
        if is_finished(root, kind) and _reviewed(root, kind) and not changed_since(root, kind, start):
            _save_base(root, kind, "reviewed")


def _base_name(kind: str, name: str) -> str:
    return f"{name}.md" if kind == "spec" else f"{name}.txt"


def is_recheck(root: str, kind: str) -> bool:
    """True when the review looks only at what changed since the user's feedback."""
    return os.path.isfile(os.path.join(folder(root, kind), _base_name(kind, "recheck")))


def start_recheck(root: str, kind: str) -> str:
    """Puts the last review aside and starts one that checks only what changed since it.

    Returns the folder the last one is kept in, or "" when there was none.
    """
    current, kept = folder(root, kind), ""
    # A review that never ended leaves its own base, or a change made before it would be missed.
    base = _reviewed(root, kind) or read_text(os.path.join(current, _base_name(kind, "recheck")))
    if os.path.isdir(current):
        used = [
            int(name.rsplit("-", 1)[1]) for name in glob.glob(glob.escape(current) + "-pass-*") if name[-1].isdigit()
        ]
        kept = f"{current}-pass-{max(used, default=0) + 1}"
        os.rename(current, kept)
    if base:
        write_text(os.path.join(current, _base_name(kind, "recheck")), base)
    else:
        _save_base(root, kind, "recheck")
    return kept


def _save_base(root: str, kind: str, name: str) -> None:
    text = read_text(os.path.join(root, SPEC)) if kind == "spec" else head(root) + "\n"
    write_text(os.path.join(folder(root, kind), _base_name(kind, name)), text)


def scope_note(root: str, kind: str, number: int) -> str:
    """What round number checks. Also saves what the round after it compares with."""
    _save_base(root, kind, f"round-{number}-base")

    def change_since(name: str) -> str:
        file = f"{REVIEWS}/{kind}/{_base_name(kind, name)}"
        if kind == "spec":
            return f"compare {SPEC} with {file}"
        return f"git diff {read_text(os.path.join(root, file)).strip()}..HEAD"

    if number > 1:
        return (
            f"Check only what changed since round {number - 1} ({change_since(f'round-{number - 1}-base')}), and every "
            f"finding accepted in {REVIEWS}/{kind}/round-{number - 1}-triage.json."
        )
    if is_recheck(root, kind):
        return f"Check only what changed since the user's feedback ({change_since('recheck')}), and what depends on it."
    return "Check all of the work, every item of the checklist."


def verified_problems(root: str) -> list[str]:
    """What the run that brought the documents together found and could not fix."""
    return read_json(os.path.join(folder(root, "documentation"), "verified.json")).get("problems", [])


def as_text(root: str, kind: str) -> str:
    """The review for a person to read."""
    lines = [f"Review of the {kind}: {result(root, kind) or 'not finished'}, {rounds_done(root, kind)} round(s)"]
    given = answers(root, kind)
    headings = (("question", "Open questions"), ("accepted", "Accepted"), ("rejected", "Rejected"))
    for verdict, heading in headings:
        found = [one for one in verdicts(root, kind) if one["verdict"] == verdict]
        if not found:
            continue
        lines += ["", heading]
        for one in found:
            lines.append(f"  {one['id']} [{one['severity']}] {one['title']}")
            detail = re.sub(r"\s+", " ", one.get("question") or one.get("reason") or "")
            lines.append(f"      {detail}")
            if one["id"] in given:
                lines.append(f"      Answered: {given[one['id']]}")
    return "\n".join(lines)
