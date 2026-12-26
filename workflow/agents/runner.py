"""Runs a piece of work until the agent reports, or cannot.

A run that was cut off is started again, a few times. A usage limit is waited
out, or stops the work, as the settings say. A run that reaches the turn cap is
stuck, not interrupted: it is not started again, and its work goes to the user.
Afterwards the workflow's own files are compared, since git cannot see an edit
made through a link.
"""

import os
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from workflow.agents import claude
from workflow.core import desktop, layout, settings
from workflow.core.files import changed_workflow_files, workflow_files
from workflow.reporting import activity, events
from workflow.reporting.console import say

ALL_TOOLS = "Read,Write,Edit,Glob,Grep,Bash,Skill"
READ_TOOLS = "Read,Glob,Grep,Bash"
RETRY_SECONDS = int(os.environ.get("WORKFLOW_RETRY_SECONDS", "30"))
DEFAULT_LIMIT_WAIT = 30 * 60
LONGEST_LIMIT_WAIT = 6 * 3600
CUT_OFF_NOTICE = (
    "An earlier run of this same work was cut off before it reported. Read git status and git diff first: "
    "the working tree may hold its partial work. Keep what is right, finish the rest, and report as asked."
)
WHY_FAILED = {
    "turn_limit": "The run used all its turns. A run that long is stuck, so it was not started again.",
    "interrupted": "The run ended without reporting, again and again.",
    "usage_limit": "The Claude usage limit stopped the run. Nothing in the work failed.",
    "budget": "The feature has used the tokens its budget allows. Raise budget.tokens_per_feature to go on.",
}


@dataclass(frozen=True)
class Run:
    """How a piece of work ended.

    outcome is what the agent reported (succeeded, blocked, or needs_input), or
    failed when it never did; reason then says why. workflow_changes names any
    workflow file that changed meanwhile.
    """

    outcome: str
    reason: str = ""
    result: dict = field(default_factory=dict)
    output: str = ""
    attempts: int = 0
    wait_seconds: float = 0.0
    workflow_changes: tuple = ()

    @property
    def summary(self) -> str:
        """What happened, for a person."""
        return self.result.get("summary") or WHY_FAILED.get(self.reason, "")

    def tail(self, lines: int) -> str:
        """The last lines the agent printed."""
        return "\n".join(self.output.splitlines()[-lines:])


def limit_wait_seconds(text: str, at: datetime) -> int:
    """Seconds until 2 minutes after the reset the message names, or 30 minutes."""
    found = re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", text, re.IGNORECASE)
    if not found:
        return DEFAULT_LIMIT_WAIT
    hour = int(found.group(1)) % 12 + (12 if found.group(3).lower() == "pm" else 0)
    reset = at.replace(hour=hour, minute=int(found.group(2) or 0), second=0, microsecond=0)
    if reset <= at:
        reset += timedelta(days=1)
    seconds = int((reset - at).total_seconds()) + 120
    return DEFAULT_LIMIT_WAIT if seconds > LONGEST_LIMIT_WAIT else seconds


def tokens_used(root: str) -> int:
    """The tokens the logged runs used: of the open feature, or since the last one of the milestone."""
    here = events.place(root)
    runs = [
        event["data"]
        for event in events.read(root, "run.finished")
        if (event["feature"], event["milestone"]) == (here["feature"], here["milestone"])
    ]
    return sum(sum(run["tokens"].values()) for run in runs)


class _Memory:
    """The memory of the computer during a run. Looked at now and then: the agent's steps are many."""

    SECONDS = 5

    def __init__(self):
        found = desktop.memory_mb()
        self.total, self.start = found or (0, 0)
        self.lowest, self.last = self.start, time.monotonic()

    def look(self, now: bool = False) -> None:
        """Remembers the lowest."""
        if self.total and (now or time.monotonic() - self.last >= self.SECONDS):
            found, self.last = desktop.memory_mb(), time.monotonic()
            self.lowest = min(self.lowest, found[1]) if found else self.lowest

    def as_data(self) -> dict | None:
        """What the event says of it."""
        self.look(now=True)
        return {"total_mb": self.total, "free_mb": self.start, "lowest_free_mb": self.lowest} if self.total else None


@dataclass(frozen=True)
class Work:
    """What a run is for, in the words of the status API.

    kind is task, review, step, or release-check. step names what every run like it does, such as
    review-build or hunt-look, so that they can be compared.
    """

    kind: str
    step: str
    task: str | None = None
    round: int | None = None
    look: str | None = None

    @property
    def data(self) -> dict:
        """As the events have it."""
        return {"kind": self.kind, "step": self.step, "task": self.task, "round": self.round, "look": self.look}


def _attempt(
    root: str, text: str, schema: str, model: str, tools: str, work: Work, number: int, max_turns: int
) -> claude.Attempt:
    """One process, reported while it runs and when it ends."""
    run, memory, clock = uuid.uuid4().hex[:12], _Memory(), time.monotonic()
    about = {"run": run, **work.data, "model": model, "attempt": number}
    events.emit(root, "run.started", about)
    shown = {"step": work.step, "task": work.task, "look": work.look, "model": model, "attempt": number}
    activity.begin(root, run, type="agent", doing="Starting", **shown)

    def on_step(words: str) -> None:
        activity.doing(root, run, words)
        memory.look()

    try:
        attempt = claude.start(root, text, schema, model, tools, work.kind, max_turns, on_step, run)
    finally:
        activity.end(root, run)
    events.emit(
        root,
        "run.finished",
        {
            **about,
            "outcome": attempt.result.get("outcome", "failed"),
            "reason": None if attempt.ended == "reported" else attempt.ended,
            "summary": attempt.result.get("summary", ""),
            "seconds": round(time.monotonic() - clock, 1),
            "turns": attempt.turns,
            "tokens": attempt.tokens or dict.fromkeys(claude.TOKENS, 0),
            "memory": memory.as_data(),
        },
    )
    return attempt


def run_agent(root: str, prompt: str, schema: str, model: str, label: str, work: Work, tools: str = ALL_TOOLS) -> Run:
    """Runs the prompt to a result that fits the schema. label names the run in the terminal. See the module text."""
    chosen = settings.load(root)
    if chosen.get("keep_awake"):
        desktop.keep_awake()
    before = workflow_files()
    budget = chosen.get("budget.tokens_per_feature")
    attempts = retries = limit_waits = 0
    notice = layout.load(root).notice()
    prompt = f"{prompt}\n\n{notice}" if notice else prompt
    waited, text = 0.0, prompt
    while True:
        if budget and tokens_used(root) >= budget:
            return Run("failed", "budget", attempts=attempts, wait_seconds=waited)
        attempts += 1
        attempt = _attempt(root, text, schema, model, tools, work, attempts, chosen.get("runs.max_turns"))
        ended = attempt.ended
        wait_for_limit = chosen.get("usage_limit.action") == "wait" and limit_waits < chosen.get(
            "usage_limit.max_waits"
        )
        if ended == "usage_limit" and wait_for_limit:
            limit_waits += 1
            pause = limit_wait_seconds(attempt.output, datetime.now())
            resume = datetime.now().astimezone() + timedelta(seconds=pause)
            say(f"{label} reached the usage limit. Waiting until about {resume:%H:%M}, then running it again.")
            pausing = {"reason": "usage_limit", "until": resume.isoformat(timespec="seconds")}
            activity.update(root, pause=pausing)
            events.emit(root, "run.paused", {**work.data, **pausing})
        elif ended == "interrupted" and retries < chosen.get("runs.retries"):
            retries += 1
            pause = RETRY_SECONDS
            say(f"{label} ended without reporting (exit code {attempt.exit_code}). Running it again.")
        else:
            break
        time.sleep(pause)
        activity.update(root, pause=None)
        waited += pause
        text = f"{prompt}\n\n{CUT_OFF_NOTICE}"
    changes = tuple(changed_workflow_files(before, workflow_files()))
    if ended == "reported":
        return Run(attempt.result["outcome"], "", attempt.result, attempt.output, attempts, waited, changes)
    return Run("failed", ended, {}, attempt.output, attempts, waited, changes)
