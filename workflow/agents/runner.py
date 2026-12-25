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
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from workflow.agents import claude
from workflow.core import desktop, layout, settings
from workflow.core.files import changed_workflow_files, read_json, workflow_files
from workflow.core.paths import STATE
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


def tokens_used(root: str, feature: str) -> int:
    """The tokens the logged runs of a feature read and wrote."""
    runs = [event["data"] for event in events.read(root, "run.finished") if event["feature"] == feature]
    return sum(run["tokens_read"] + run["tokens_written"] for run in runs)


def run_agent(root: str, prompt: str, schema: str, model: str, label: str, kind: str, tools: str = ALL_TOOLS) -> Run:
    """Runs the prompt to a result that fits the schema. See the module text."""
    chosen = settings.load(root)
    if chosen.get("keep_awake"):
        desktop.keep_awake()
    before = workflow_files()
    budget = chosen.get("budget.tokens_per_feature")
    attempts = retries = limit_waits = 0
    notice = layout.load(root).notice()
    prompt = f"{prompt}\n\n{notice}" if notice else prompt
    waited, text = 0.0, prompt
    feature = read_json(os.path.join(root, STATE)).get("feature", "").removesuffix(".md")
    while True:
        if budget and tokens_used(root, feature) >= budget:
            return Run("failed", "budget", attempts=attempts, wait_seconds=waited)
        attempts += 1
        started = events.emit(root, "run.started", {"label": label, "kind": kind, "model": model, "attempt": attempts})
        activity.update(
            root, run_label=label, run_kind=kind, run_model=model, run_started=started["time"],
            run_attempt=attempts, step="Starting", waiting=None,
        )  # fmt: skip
        clock = time.monotonic()
        attempt = claude.start(
            root, text, schema, model, tools, kind, chosen.get("runs.max_turns"),
            lambda step: activity.update(root, step=step),
        )  # fmt: skip
        ended = attempt.ended
        events.emit(
            root,
            "run.finished",
            {
                "label": label,
                "kind": kind,
                "model": model,
                "attempt": attempts,
                "outcome": attempt.result.get("outcome", "failed"),
                "reason": "" if ended == "reported" else ended,
                "summary": attempt.result.get("summary", ""),
                "seconds": round(time.monotonic() - clock, 1),
                "turns": attempt.turns,
                "tokens_read": attempt.tokens_read,
                "tokens_written": attempt.tokens_written,
            },
        )
        wait_for_limit = chosen.get("usage_limit.action") == "wait" and limit_waits < chosen.get(
            "usage_limit.max_waits"
        )
        if ended == "usage_limit" and wait_for_limit:
            limit_waits += 1
            pause = limit_wait_seconds(attempt.output, datetime.now())
            resume = datetime.now().astimezone() + timedelta(seconds=pause)
            say(f"{label} reached the usage limit. Waiting until about {resume:%H:%M}, then running it again.")
            until = resume.isoformat(timespec="seconds")
            pausing = {"reason": "usage_limit", "until": until}
            activity.update(root, step="Waiting for the usage limit to reset", waiting=pausing)
            events.emit(root, "run.waiting", {"label": label, **pausing})
        elif ended == "interrupted" and retries < chosen.get("runs.retries"):
            retries += 1
            pause = RETRY_SECONDS
            say(f"{label} ended without reporting (exit code {attempt.exit_code}). Running it again.")
        else:
            break
        time.sleep(pause)
        waited += pause
        text = f"{prompt}\n\n{CUT_OFF_NOTICE}"
    changes = tuple(changed_workflow_files(before, workflow_files()))
    if ended == "reported":
        return Run(attempt.result["outcome"], "", attempt.result, attempt.output, attempts, waited, changes)
    return Run("failed", ended, {}, attempt.output, attempts, waited, changes)
