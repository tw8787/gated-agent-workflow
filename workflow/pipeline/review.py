"""Runs one round of a critic loop: fresh critics in parallel, then a triage.

A critic checks work it did not produce. There are three loops: spec,
implementation, and documentation, each with its own skill. In one round:

  1. Fresh critics check the work against the skill's checklist: two in the
     first round, one in a later round or a recheck after the user's feedback,
     which check only what changed and the items that failed. Each writes one
     findings file and changes nothing else; the round checks that.
  2. One fresh triage reads every finding, and accepts it, rejects it with a
     reason, or holds it for the user's call. It applies the accepted ones.

Rounds are counted from the triage files on disk, so a crash resumes at the
right one. There are at most 3.

The last line printed is "CRITIC_RESULT: <result> open_calls=<n>": clean,
changes <k>, max-rounds, or failed.

    python scripts/run_critic_loop.py --loop spec
"""

import argparse
import glob
import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

import desktop
from files import head, read_text, work_fingerprint, write_text
from loop_log import log_path, update_status
from run_claude import Locked, loop_lock, run_claude

MAX_ROUNDS = 3
MODEL = "opus"
SKILLS = {
    "spec": ".claude/skills/spec-critic/SKILL.md",
    "implementation": ".claude/skills/implementation-critic/SKILL.md",
    "documentation": ".claude/skills/documentation-critic/SKILL.md",
}

CRITIC_PROMPT = """\
Read {skill} and do one critic run, as its section 'Critic run' describes.

Loop: {loop}
Round: {round} of {max_rounds}. Critic {number} of {critics}.
{scope_note}
Rejected log (do not raise a finding listed there again unless the finding brings new evidence): {folder}/rejected.md

Change nothing but the findings file: write the findings to {findings}, in the skill's findings format.
When it is written, print exactly one marker on its own line: CRITIC_DONE
If the run cannot be done, print exactly one marker on its own line: NEEDS_INTERVENTION
"""

TRIAGE_PROMPT = """\
Read {skill} and do one triage run, as its section 'Triage run' describes.

Loop: {loop}
Round: {round} of {max_rounds}.
Findings files: {findings}
Rejected log: {folder}/rejected.md
Open calls: {folder}/open-calls.md

Write the triage to {folder}/triage-{round}.md, apply the accepted findings as the skill describes, \
and update the rejected log and the open calls.
When it is done, print exactly one marker on its own line: TRIAGE_DONE accepted_blocking=<k>
If the run cannot be done, print exactly one marker on its own line: NEEDS_INTERVENTION
"""


class Failed(Exception):
    """A run did not report, or broke a rule."""


@dataclass(frozen=True)
class RoundResult:
    """How a round ended: clean, changes, max-rounds, or failed."""

    kind: str
    accepted: int = 0
    problem: str = ""


def folder_of(loop: str) -> str:
    """The loop's working folder, relative to the root."""
    return f".workflow/critic/{loop}"


def open_calls(root: str, loop: str) -> list[str]:
    """The findings a loop holds for the user: the "- " items of its open-calls file."""
    text = read_text(os.path.join(root, folder_of(loop), "open-calls.md"))
    return re.findall(r"^- .*$", text, re.MULTILINE)


def rounds_done(root: str, loop: str) -> int:
    """How many rounds have a triage on disk."""
    return len(glob.glob(os.path.join(glob.escape(os.path.join(root, folder_of(loop))), "triage-*.md")))


def critics_for(root: str, loop: str, number: int) -> int:
    """Two critics for a first look at all of the work, one for a look at what changed."""
    folder = os.path.join(root, folder_of(loop))
    recheck = any(os.path.isfile(os.path.join(folder, f"recheck-base.{end}")) for end in ("md", "txt"))
    return 1 if number > 1 or recheck else 2


def _work(root: str) -> tuple[str, str]:
    """What critics must not change: the commit and the tree, and the spec and the tasks, which git ignores."""
    plans = read_text(os.path.join(root, ".workflow/spec.md")) + read_text(os.path.join(root, ".workflow/tasks.md"))
    return work_fingerprint(root), plans


def _scope_note(root: str, loop: str, number: int) -> str:
    """What this round checks, and saves what the next round compares with."""
    folder = folder_of(loop)

    def saved(name: str) -> str:
        return read_text(os.path.join(root, folder, name)).strip()

    if loop == "spec":
        write_text(
            os.path.join(root, folder, f"spec-round-{number}.md"), read_text(os.path.join(root, ".workflow/spec.md"))
        )
    else:
        write_text(os.path.join(root, folder, f"base-round-{number}.txt"), head(root) + "\n")
    if number > 1:
        before = number - 1
        change = (
            f"compare .workflow/spec.md with {folder}/spec-round-{before}.md"
            if loop == "spec"
            else f"git diff {saved(f'base-round-{before}.txt')}..HEAD"
        )
        return (
            f"Round {number}: check only what changed since round {before} - {change} - "
            f"plus every item that failed in {folder}/triage-{before}.md."
        )
    if loop == "spec" and saved("recheck-base.md"):
        return (
            "Round 1 of a recheck after the user changed the spec: check only the sections that changed - compare "
            f".workflow/spec.md with {folder}/recheck-base.md - and the sections that depend on them."
        )
    if loop != "spec" and saved("recheck-base.txt"):
        return (
            "Round 1 of a recheck after the user's feedback: check only what changed since the feedback - "
            f"git diff {saved('recheck-base.txt')}..HEAD - and what depends on it."
        )
    return "Round 1: check all of the work, every checklist item."


def _round(root: str, loop: str, number: int, critics: int) -> int:
    """Runs the critics and the triage. Returns the blocking findings accepted."""
    skill, folder = SKILLS[loop], folder_of(loop)
    if not os.path.isfile(os.path.join(root, skill)):
        raise Failed(f"{skill} is missing.")
    note = _scope_note(root, loop, number)
    before = _work(root)
    findings = [f"{folder}/round-{number}-critic-{critic}.md" for critic in range(1, critics + 1)]

    def critic_run(index: int):
        prompt = CRITIC_PROMPT.format(
            skill=skill, loop=loop, round=number, max_rounds=MAX_ROUNDS, number=index + 1, critics=critics,
            scope_note=note, folder=folder, findings=findings[index],
        )  # fmt: skip
        return run_claude(
            root, prompt, MODEL, f"{loop}-critic-r{number}-c{index + 1}", "critic",
            "CRITIC_DONE|NEEDS_INTERVENTION", tools="Read,Glob,Grep,Bash,Write",
        )  # fmt: skip

    with ThreadPoolExecutor(critics) as pool:
        runs = list(pool.map(critic_run, range(critics)))
    for run in runs:
        if run.outcome != "Reported" or not run.marker("CRITIC_DONE"):
            raise Failed(f"A critic run did not report CRITIC_DONE. Its last output:\n{run.tail(40)}")
        if run.workflow_changes:
            raise Failed(f"Workflow files changed while a critic ran: {', '.join(run.workflow_changes)}.")
    if _work(root) != before:
        raise Failed("A critic changed the work it was checking. Critics change nothing but their findings file.")
    for path in findings:
        if not os.path.isfile(os.path.join(root, path)):
            raise Failed(f"A critic reported done but wrote no {path}.")

    prompt = TRIAGE_PROMPT.format(
        skill=skill, loop=loop, round=number, max_rounds=MAX_ROUNDS, findings=", ".join(findings), folder=folder
    )
    marker = r"TRIAGE_DONE accepted_blocking=(\d+)"
    triage = run_claude(root, prompt, MODEL, f"{loop}-triage-r{number}", "critic", f"{marker}|NEEDS_INTERVENTION")
    reported = triage.marker(marker)
    if triage.outcome != "Reported" or not reported:
        raise Failed(f"The triage run did not report TRIAGE_DONE. Its last output:\n{triage.tail(40)}")
    if triage.workflow_changes:
        raise Failed(f"Workflow files changed while the triage ran: {', '.join(triage.workflow_changes)}.")
    if _work(root)[0] != before[0]:
        raise Failed("The triage changed the code. It changes the spec or the tasks, and the critics' files, only.")
    written = os.path.join(root, folder, f"triage-{number}.md")
    if not os.path.isfile(written):
        raise Failed(f"The triage reported done but wrote no {folder}/triage-{number}.md.")
    if loop == "documentation":  # this log outlives the cycle, for the release check
        kept = log_path(root, f"doc-critic/{datetime.now():%Y%m%d-%H%M}-triage-{number}.md")
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        shutil.copyfile(written, kept)
    return int(reported.group(1))


def run_round(root: str, loop: str, critics: int = 0) -> RoundResult:
    """Runs the next round of a loop. critics 0 leaves their number to critics_for()."""
    desktop.keep_awake()
    number = rounds_done(root, loop) + 1
    if number > MAX_ROUNDS:
        return RoundResult("max-rounds")
    os.makedirs(os.path.join(root, folder_of(loop)), exist_ok=True)
    update_status(
        root, reset=True, node=f"Critic loop: {loop}", state="running",
        current=f"round {number} of {MAX_ROUNDS}", needs_user="",
    )  # fmt: skip
    try:
        accepted = _round(root, loop, number, critics or critics_for(root, loop, number))
    except Failed as error:
        result = RoundResult("failed", problem=str(error))
    else:
        if accepted == 0:
            result = RoundResult("clean")
        elif number >= MAX_ROUNDS:
            result = RoundResult("max-rounds", accepted)
        else:
            result = RoundResult("changes", accepted)
    update_status(root, step=f"Critic round finished: {result.kind}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--loop", required=True, choices=sorted(SKILLS))
    parser.add_argument("--critics", type=int, choices=(1, 2, 3), default=0, help="default: 2 in round 1, then 1")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    try:
        with loop_lock(options.root):
            result = run_round(options.root, options.loop, options.critics)
    except Locked as error:
        result = RoundResult("failed", problem=str(error))
    if result.problem:
        print(result.problem)
    kind = f"changes {result.accepted}" if result.kind == "changes" else result.kind
    calls = 0 if result.kind == "failed" else len(open_calls(options.root, options.loop))
    print(f"CRITIC_RESULT: {kind} open_calls={calls}")
    return {"failed": 1, "max-rounds": 3}.get(result.kind, 0)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
