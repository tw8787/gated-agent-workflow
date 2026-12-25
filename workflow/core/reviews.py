"""What a review leaves on disk, and what it means.

.workflow/reviews/<kind>/ holds one review of the spec, the build, or the
documentation:

    round-<n>-reviewer-<k>.json   what a reviewer checked and found
    round-<n>-triage.json         the verdict on every finding
    round-<n>-base.txt (or .md)   what the next round compares with
    recheck.txt (or .md)          set when only what changed since is checked
    answers.json                  the user's answers to the open questions
    result.json                   how the review ended

A review that is started again is kept beside it as <kind>-pass-<n>.
"""

import glob
import os
import re

from workflow import SCHEMA_VERSION
from workflow.core.files import head, read_json, read_text, write_json, write_text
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
    """Ends the review."""
    write_json(os.path.join(folder(root, kind), "result.json"), {"schema": SCHEMA_VERSION, "result": how})


def _base_name(kind: str, name: str) -> str:
    return f"{name}.md" if kind == "spec" else f"{name}.txt"


def is_recheck(root: str, kind: str) -> bool:
    """True when the review looks only at what changed since the user's feedback."""
    return os.path.isfile(os.path.join(folder(root, kind), _base_name(kind, "recheck")))


def start_recheck(root: str, kind: str) -> str:
    """Puts the last review aside and starts one that checks only what changes from now on.

    Returns the folder the last one is kept in, or "" when there was none.
    """
    current, kept = folder(root, kind), ""
    if os.path.isdir(current):
        used = [
            int(name.rsplit("-", 1)[1]) for name in glob.glob(glob.escape(current) + "-pass-*") if name[-1].isdigit()
        ]
        kept = f"{current}-pass-{max(used, default=0) + 1}"
        os.rename(current, kept)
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
