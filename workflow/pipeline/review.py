"""Reviews the spec, the build, or the documentation, by agents that did not make it.

One round: reviewers in fresh contexts check the work against a skill's
checklist, then, if they found something, one fresh triage accepts each
finding, rejects it with a reason, or leaves it for the user. The triage applies what it accepts: it edits
the spec, or adds fix tasks. A review ends when a round accepts nothing
blocking, or at the last round the settings allow.

Reviewers have no tool that writes. The pipeline compares the work before and
after all the same, and writes down what they report.
"""

import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from workflow import SCHEMA_VERSION
from workflow.agents.runner import READ_TOOLS, Run, Work, run_agent
from workflow.core import layout, project, reviews, settings, state
from workflow.core.files import added_limitations, changed_files, read_json, read_text, work_fingerprint, write_json
from workflow.core.paths import LOGS, SPEC, TASKS, skill
from workflow.pipeline import test_support
from workflow.pipeline.stop import Stop
from workflow.reporting import activity, events
from workflow.reporting.console import say

SKILLS = {name: skill(f"review-{name}") for name in reviews.KINDS}
GUIDE = ".claude/workflow/reviewing.md"
SOURCE = re.compile(r"reviewer (\d+) finding (\d+)")

REVIEWER_PROMPT = """\
You are reviewer {number} of {count} in round {round} of the review of the {kind}.
Read {guide}, then {skill}, and do one reviewer run as they describe.

What to check: {scope}
Rejected before (do not raise these again unless you have new evidence):
{rejected}

Change nothing. Your result holds the checklist and the findings.
"""

TRIAGE_PROMPT = """\
You are the triage of round {round} of the review of the {kind}.
Read {guide}, then {skill}, and do one triage run as they describe.

The findings: {findings}
Rejected before:
{rejected}

Apply what you accept as the skill says. Your result holds one verdict for each finding, after merging the duplicates.
"""


class ReviewFailed(Exception):
    """A run did not report, or broke a rule."""


def _plans(root: str) -> str:
    """The spec and the tasks. Git ignores them, so the fingerprint does not cover them."""
    return read_text(os.path.join(root, SPEC)) + read_text(os.path.join(root, TASKS))


def _accept(run: Run, who: str) -> None:
    """Raises ReviewFailed unless the run did its work and nothing else."""
    if run.outcome != "succeeded":
        raise ReviewFailed(f"The {who} did not finish. {run.summary} {run.result.get('needs', '')}".strip())
    if run.workflow_changes:
        raise ReviewFailed(f"Workflow files changed while the {who} ran: {', '.join(run.workflow_changes)}.")


def _milestone_branch(root: str) -> str:
    return state.milestone_branch(root, state.read_state(root))


def reviewers_for(root: str, kind: str, number: int) -> int:
    """More for a first look at all of the work, fewer for a look at what changed."""
    first_look = number == 1 and not reviews.is_recheck(root, kind)
    return settings.load(root).get(f"reviews.{kind}.{'reviewers' if first_look else 'recheck_reviewers'}")


def _run_round(root: str, kind: str, number: int) -> list[dict]:
    """Runs the reviewers and the triage of one round. Returns the verdicts."""
    folder, model = reviews.folder(root, kind), settings.load(root).get("models.review")
    if not os.path.isfile(os.path.join(root, SKILLS[kind])):
        raise ReviewFailed(f"{SKILLS[kind]} is missing.")
    count, scope = reviewers_for(root, kind, number), reviews.scope_note(root, kind, number)
    noted = reviews.verified_problems(root) if kind == "documentation" and number == 1 else []
    if noted:
        scope += "\nThe run that brought the documents together noted these problems:\n" + "\n".join(
            f"- {one}" for one in noted
        )
    added = (
        added_limitations(root, _milestone_branch(root), layout.load(root).path("documentation"))
        if kind == "build"
        else []
    )
    if added:
        scope += "\nThe documents gained these limitations. Check each one:\n" + "\n".join(f"- {one}" for one in added)
    shared = project.shared_settings(changed_files(root, _milestone_branch(root))) if kind == "build" else []
    if shared:
        scope += (
            "\nThese changed files can hold settings of the linter or the tests. Check that none became less strict, and "
            "that no test is left out:\n" + "\n".join(f"- {one}" for one in shared)
        )
    support = test_support.changes(root, project.load(root).adapter, _milestone_branch(root)) if kind == "build" else []
    if support:
        scope += (
            "\nThese changes can weaken tests that are themselves unchanged. Check for each that the tests relying on it "
            "still prove what they did:\n" + "\n".join(f"- {one}" for one in support)
        )
    rejected = "\n".join(f"- {one['title']}: {one['reason']}" for one in reviews.rejected(root, kind)) or "None."
    common = {"kind": kind, "round": number, "guide": GUIDE, "skill": SKILLS[kind], "rejected": rejected}
    events.emit(root, "review.started", {"review": kind, "round": number, "reviewers": count})
    before, spec = (work_fingerprint(root), _plans(root)), read_text(os.path.join(root, SPEC))

    def look(index: int) -> Run:
        prompt = REVIEWER_PROMPT.format(number=index, count=count, scope=scope, **common)
        label = f"review-{kind}-{number}-{index}"
        work = Work("review", f"review-{kind}", round=number)
        return run_agent(root, prompt, "result-review", model, label, work, READ_TOOLS)

    with ThreadPoolExecutor(count) as pool:
        runs = list(pool.map(look, range(1, count + 1)))
    files = []
    for index, run in enumerate(runs, 1):
        _accept(run, "reviewer")
        files.append(os.path.join(folder, f"round-{number}-reviewer-{index}.json"))
        found = {name: run.result[name] for name in ("summary", "checked", "findings")}
        write_json(files[-1], {"schema": SCHEMA_VERSION, **found})
    if (work_fingerprint(root), _plans(root)) != before:
        raise ReviewFailed("A reviewer changed the work it was checking.")

    written = os.path.join(folder, f"round-{number}-triage.json")
    if not any(run.result["findings"] for run in runs):  # nothing to decide
        write_json(written, {"schema": SCHEMA_VERSION, "summary": "No findings.", "verdicts": []})
        return []
    names = ", ".join(os.path.relpath(path, root).replace("\\", "/") for path in files)
    prompt = TRIAGE_PROMPT.format(findings=names, **common)
    work = Work("review", f"triage-{kind}", round=number)
    triage = run_agent(root, prompt, "result-triage", model, f"triage-{kind}-{number}", work)
    _accept(triage, "triage")
    if work_fingerprint(root) != before[0]:
        raise ReviewFailed("The triage changed the project. It changes only the spec or the tasks.")
    if kind != "spec" and read_text(os.path.join(root, SPEC)) != spec:
        raise ReviewFailed("The triage changed the spec, which only the review of the spec may do.")
    verdicts = triage.result["verdicts"]
    write_json(written, {"schema": SCHEMA_VERSION, "summary": triage.summary, "verdicts": verdicts})
    if kind == "documentation":  # outlives the feature, for the release check
        kept = os.path.join(root, LOGS, "documentation-reviews", f"{datetime.now():%Y%m%d-%H%M}-round-{number}.json")
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        shutil.copyfile(written, kept)
    return verdicts


def _as_logged(root: str, kind: str, number: int, verdict: dict) -> dict:
    """A verdict for the event log, with who found it, of what kind it is, and where. The review's files are deleted later."""
    sources = [(int(who), int(which)) for one in verdict["sources"] for who, which in SOURCE.findall(one)]
    found = {}
    for who, which in sources[:1]:
        path = os.path.join(reviews.folder(root, kind), f"round-{number}-reviewer-{who}.json")
        findings = read_json(path).get("findings", [])
        found = findings[which - 1] if 0 < which <= len(findings) else {}
    return {
        **{name: verdict[name] for name in ("title", "severity", "verdict")},
        **{name: found.get(name) for name in ("category", "where")},
        "found_by": sorted({who for who, _ in sources}),
    }


def run_round(root: str, kind: str) -> None:
    """Runs the next round, and ends the review when it is the last. Raises Stop when it fails."""
    chosen = settings.load(root)
    if not chosen.get(f"reviews.{kind}.enabled"):
        say(f"The review of the {kind} is turned off in the settings.")
        reviews.finish(root, kind, "skipped")
        return
    number, last = reviews.rounds_done(root, kind) + 1, chosen.get(f"reviews.{kind}.max_rounds")
    if number > last:
        reviews.finish(root, kind, "max_rounds")
        return
    activity.update(root, doing="review", round=number)
    say(f"Review of the {kind}, round {number} started")
    try:
        verdicts = _run_round(root, kind, number)
    except ReviewFailed as error:
        raise Stop("fix_setup", f"The review of the {kind} stopped. {error}") from error
    count = {name: sum(one["verdict"] == name for one in verdicts) for name in ("accepted", "rejected", "question")}
    blocking = sum(one["verdict"] == "accepted" and one["severity"] == "blocking" for one in verdicts)
    if blocking == 0 or number >= last:
        reviews.finish(root, kind, "max_rounds" if blocking else "clean")
    findings = [_as_logged(root, kind, number, one) for one in verdicts]
    data = {"review": kind, "round": number, "result": reviews.result(root, kind) or None, "findings": findings}
    events.emit(root, "review.completed", data)
    found = f"{count['accepted']} accepted ({blocking} blocking), {count['rejected']} rejected"
    say(f"Review of the {kind}, round {number}: {found}, {count['question']} for you")
