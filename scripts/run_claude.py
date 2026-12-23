"""Runs one unattended Claude Code process and reports what happened.

The one runner every unattended run goes through: a task run, a critic, a
chain node, a release check step. For every run it:

  - starts a fresh `claude -p` process (fresh context), the prompt on stdin,
    with a model, only the tools it needs, and a turn cap;
  - marks it unattended (CLAUDE_UNATTENDED=1), so the hooks keep it away from
    the paths a run must never change;
  - checks afterwards that no workflow file changed, since git cannot see an
    edit made through a link;
  - writes the step it is on to the live status;
  - waits out a usage limit and runs the same work again;
  - relaunches a run that was cut off, at most twice in a row;
  - logs its turns, tokens, time, and outcome.

A run that reaches the turn cap is stuck, not interrupted: it is not
relaunched, and the caller sends its work to the user. This module is also the
only one that knows how Claude Code is started.
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import desktop
from files import changed_workflow_files, read_text, remove, workflow_files, write_text
from loop_log import log_path, log_run, now, say, update_status

MAX_TURNS = 100
MAX_INTERRUPT_RETRIES = 2
MAX_USAGE_LIMIT_WAITS = 6
RETRY_SECONDS = int(os.environ.get("WORKFLOW_RETRY_SECONDS", "30"))
ALL_TOOLS = "Read,Write,Edit,Glob,Grep,Bash,Skill"
USAGE_LIMIT = re.compile(r"hit your .{0,40}limit|usage limit|limit reached|rate limit", re.IGNORECASE)
RETRY_NOTICE = (
    "An earlier run of this same work was cut off before it reported. Read git status and git diff first: "
    "the working tree may hold its partial work. Keep what is right, finish the rest, and report as asked."
)


@dataclass(frozen=True)
class Run:
    """How a run ended.

    outcome is Reported, TurnCap, Interrupted, or UsageLimit (the last two only
    once the retries are spent). workflow_changes names any workflow file that
    changed while it ran.
    """

    outcome: str
    output: str
    raw: str
    attempts: int
    wait_seconds: float
    workflow_changes: list[str]

    def marker(self, pattern: str) -> re.Match | None:
        """Finds a marker line in the run's final text."""
        return re.search(rf"^{pattern}[ \t]*$", self.output, re.MULTILINE)

    def tail(self, lines: int) -> str:
        """The last lines of the final text."""
        return "\n".join(self.output.splitlines()[-lines:])


def usage_wait_seconds(text: str, at: datetime) -> int:
    """Seconds until 2 minutes after the reset the message names, or 30 minutes."""
    fallback = 30 * 60
    found = re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", text, re.IGNORECASE)
    if not found:
        return fallback
    hour = int(found.group(1)) % 12 + (12 if found.group(3).lower() == "pm" else 0)
    reset = at.replace(hour=hour, minute=int(found.group(2) or 0), second=0, microsecond=0)
    if reset <= at:
        reset += timedelta(days=1)
    seconds = int((reset - at).total_seconds()) + 120
    return fallback if seconds > 6 * 3600 else seconds


def describe_step(root: str, tool: dict) -> str:
    """Turns a tool call into a short step for the status view."""
    name, given = tool.get("name", ""), tool.get("input") or {}
    path = str(given.get("file_path", "")).replace("\\", "/")
    base = root.replace("\\", "/").rstrip("/") + "/"
    if path.lower().startswith(base.lower()):
        path = path[len(base) :]
    if name == "Bash":
        command = str(given.get("command", ""))
        known = {"run_tests.py": "Running tests", "run_lint.py": "Checking lint and format"}
        script = next((step for name, step in known.items() if name in command), "")
        return script or ("Reading git" if re.search(r"\bgit\b", command) else "Running a command")
    steps = {
        "Edit": f"Editing {path}",
        "Write": f"Writing {path}",
        "Read": f"Reading {path}",
        "Grep": "Searching the code",
        "Glob": "Finding files",
        "Skill": f"Following the {given.get('skill', '')} skill",
    }
    return steps.get(name, f"Using {name}")


def running_file(root: str, pid: int) -> str:
    """The file that says a run is in progress, so a dead loop's orphan can be found."""
    return log_path(root, os.path.join("running", str(pid)))


def orphaned_runs(root: str) -> list[int]:
    """Claude processes this project started that still run. Clears the files of dead ones."""
    folder = log_path(root, "running")
    alive = []
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        if not name.isdigit():
            continue
        # The name guards against a process ID some other program took over.
        if re.search(r"claude|node|cmd|python|^sh$", desktop.process_name(int(name))):
            alive.append(int(name))
        else:
            remove(running_file(root, int(name)))
    return alive


def _tokens(result: dict) -> tuple[int, int]:
    """The tokens a run read, cached ones included, and wrote."""
    usage = result.get("usage") or {}
    read = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    return sum(int(usage.get(name) or 0) for name in read), int(usage.get("output_tokens") or 0)


def _start(root: str, prompt: str, model: str, tools: str, kind: str) -> tuple[dict, str, int]:
    """Runs one process. Returns its result event, its whole output, and its exit code."""
    command = [
        shutil.which("claude") or "claude", "-p", "--model", model, "--permission-mode", "acceptEdits",
        "--tools", tools, "--strict-mcp-config", "--allowedTools", tools, "--max-turns", str(MAX_TURNS), "--output-format", "stream-json", "--verbose",
    ]  # fmt: skip
    environment = dict(os.environ, CLAUDE_UNATTENDED="1", CLAUDE_RUN_KIND=kind, PYTHONUTF8="1")
    result, lines = {}, []
    # Claude takes its project, settings, and hooks from the working directory.
    with subprocess.Popen(
        command, cwd=root, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    ) as process:  # fmt: skip
        write_text(running_file(root, process.pid), now() + "\n")
        try:
            with contextlib.suppress(BrokenPipeError, OSError):
                process.stdin.write(prompt)
                process.stdin.close()
            for line in process.stdout:
                lines.append(line.rstrip("\n"))
                try:
                    event = json.loads(line) if line.startswith("{") else {}
                except ValueError:
                    continue
                if event.get("type") == "result":
                    result = event
                elif event.get("type") == "assistant":
                    for block in (event.get("message") or {}).get("content") or []:
                        if isinstance(block, dict) and block.get("type") == "tool_use":
                            update_status(root, step=describe_step(root, block))
            code = process.wait()
        finally:
            if process.poll() is not None:
                remove(running_file(root, process.pid))
    return result, "\n".join(lines), code


def run_claude(root: str, prompt: str, model: str, label: str, kind: str, marker: str, tools: str = ALL_TOOLS) -> Run:
    """Runs the prompt until it reports a marker line, or cannot. See the module text."""
    desktop.keep_awake()
    before = workflow_files(root)
    attempts = retries = usage_waits = 0
    waited = 0.0
    text = prompt
    while True:
        attempts += 1
        started = time.monotonic()
        update_status(
            root, run_label=label, run_kind=kind, run_model=model, run_started=now(),
            run_attempt=attempts, step="Starting",
        )  # fmt: skip
        result, raw, code = _start(root, text, model, tools, kind)
        seconds = time.monotonic() - started
        output = str(result.get("result") or raw)
        if re.search(rf"^(?:{marker})[ \t]*$", output, re.MULTILINE):
            outcome = "Reported"
        elif result.get("terminal_reason") == "max_turns" or result.get("subtype") == "error_max_turns":
            outcome = "TurnCap"
        elif USAGE_LIMIT.search(raw):
            outcome = "UsageLimit"
        else:
            outcome = "Interrupted"
        log_run(root, label, kind, model, outcome, int(result.get("num_turns") or 0), seconds, *_tokens(result))

        if outcome == "UsageLimit" and usage_waits < MAX_USAGE_LIMIT_WAITS:
            usage_waits += 1
            pause = usage_wait_seconds(raw, datetime.now())
            resume = f"{datetime.now() + timedelta(seconds=pause):%H:%M}"
            say(f"{label} hit the usage limit; waiting until about {resume}, then running it again.")
            update_status(root, step=f"Waiting for the usage limit to reset (about {resume})")
        elif outcome == "Interrupted" and retries < MAX_INTERRUPT_RETRIES:
            retries += 1
            pause = RETRY_SECONDS
            say(
                f"{label} ended without reporting (exit code {code}); running it again ({retries} of {MAX_INTERRUPT_RETRIES})."
            )
        else:
            break
        time.sleep(pause)
        waited += pause
        text = f"{prompt}\n\n{RETRY_NOTICE}"
    update_status(root, step=f"Finished: {outcome}")
    changes = changed_workflow_files(before, workflow_files(root))
    return Run(outcome, output, raw, attempts, waited, changes)


# --- One loop at a time ---


def lock_file(root: str) -> str:
    """The lock the chain, the critic loops, the task loop, and the release check share."""
    return os.path.join(root, ".workflow", "loop.lock")


class Locked(Exception):
    """The lock cannot be taken; the message says why."""


@contextlib.contextmanager
def loop_lock(root: str, wait_for_orphans: bool = False):
    """Holds .workflow/loop.lock. Clears the lock of a loop that is provably dead.

    A run a dead loop started may still be working on its own: it is reported,
    or waited for, and never worked beside. The chain holds the lock for the
    loops it runs, so a process that already holds it goes straight on.
    """
    path = lock_file(root)
    if f"pid={os.getpid()}\n" in read_text(path):
        yield
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for _ in range(2):
        try:
            with open(path, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(f"pid={os.getpid()}\nstarted={now()}\n")
            break
        except FileExistsError:
            pass
        owner = 0
        for _ in range(20):  # a loop that just made the lock may not have written its ID yet
            found = re.search(r"^pid=(\d+)", read_text(path), re.MULTILINE)
            if found:
                owner = int(found.group(1))
                break
            time.sleep(0.1)
        if not owner:
            raise Locked(
                "Loop not started: .workflow/loop.lock exists but names no process. Check that no loop is running, "
                "then delete .workflow/loop.lock and start again."
            )
        if "py" in desktop.process_name(owner):
            raise Locked(f"Loop not started: another loop is running (PID {owner}). Only one loop runs at a time.")
        remove(path)
        log_run(root, "stale-lock", "task", "none", f"ClearedLockOfDeadLoop{owner}")
        say(f"Cleared the lock of a loop that is no longer running (PID {owner}).")
    else:
        raise Locked("Loop not started: could not take .workflow/loop.lock.")
    try:
        for waited in range(241):
            orphans = orphaned_runs(root)
            if not orphans:
                break
            if not wait_for_orphans or waited == 240:
                names = ", ".join(str(pid) for pid in orphans)
                raise Locked(
                    f"Loop not started: a run started by a dead loop is still running (PID {names}). "
                    "Wait for it to finish, check the task list, then start again."
                )
            if waited == 0:
                say("A run left by a dead loop is still working. Waiting for it to finish.")
            time.sleep(30)
        yield
    finally:
        remove(path)
