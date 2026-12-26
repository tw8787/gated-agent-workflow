"""Starts Claude Code for one unattended run and reads what it prints.

A run is a new `claude -p` process: a fresh context, the prompt on stdin, only
the tools it needs, and a turn cap. CLAUDE_UNATTENDED=1 tells the hooks to keep
it away from what a run must never change. Its answer is an object Claude Code
itself holds to the schema (--json-schema), so nothing is read out of prose.
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field

from workflow.core import desktop, schema
from workflow.core.files import remove, write_text
from workflow.core.paths import RUNNING

USAGE_LIMIT = re.compile(r"hit your .{0,40}limit|usage limit|limit reached|rate limit", re.IGNORECASE)


@dataclass(frozen=True)
class Attempt:
    """How one process ended: reported, turn_limit, usage_limit, or interrupted."""

    ended: str
    result: dict
    output: str
    exit_code: int
    turns: int = 0
    tokens: dict = field(default_factory=dict)


def describe(root: str, tool: dict) -> str:
    """Turns a tool call into a few words for the status."""
    name, given = tool.get("name", ""), tool.get("input") or {}
    path = str(given.get("file_path", "")).replace("\\", "/")
    base = root.replace("\\", "/").rstrip("/") + "/"
    if path.lower().startswith(base.lower()):
        path = path[len(base) :]
    else:  # where something outside the project lies is nobody's business
        path = path.rpartition("/")[2] if os.path.isabs(path) else path
    if name in ("Bash", "PowerShell"):
        command = str(given.get("command", ""))
        if re.search(r"workflow test\b", command):
            return "Running tests"
        if re.search(r"workflow lint\b", command):
            return "Checking lint and format"
        return "Reading git" if re.search(r"\bgit\b", command) else "Running a command"
    steps = {
        "Edit": f"Editing {path}",
        "Write": f"Writing {path}",
        "Read": f"Reading {path}",
        "Grep": "Searching the code",
        "Glob": "Finding files",
        "Skill": f"Following the {given.get('skill', '')} skill",
        "StructuredOutput": "Reporting its result",
    }
    return steps.get(name, f"Using {name}")


def _running_file(root: str, pid: int) -> str:
    return os.path.join(root, RUNNING, str(pid))


def orphaned_runs(root: str) -> list[int]:
    """Claude processes started for this project that still run. Forgets the dead ones."""
    folder, alive = os.path.join(root, RUNNING), []
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        if not name.isdigit():
            continue
        # The name guards against a process ID some other program took over.
        if re.search(r"claude|node|cmd|python|^sh$", desktop.process_name(int(name))):
            alive.append(int(name))
        else:
            remove(_running_file(root, int(name)))
    return alive


# The API's name for each kind of token: the name in Claude Code's own report.
TOKENS = {
    "input": "input_tokens",
    "cache_written": "cache_creation_input_tokens",
    "cache_read": "cache_read_input_tokens",
    "output": "output_tokens",
}


def version() -> str | None:
    """The version of Claude Code, or None when it does not say."""
    try:
        command = [shutil.which("claude") or "claude", "--version"]
        shown = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.match(r"\d+(\.\d+)+", shown.stdout.strip())
    return found[0] if found else None


def start(
    root: str,
    prompt: str,
    schema_name: str,
    model: str,
    tools: str,
    kind: str,
    max_turns: int,
    on_step: Callable,
    run: str = "",
) -> Attempt:
    """Runs one process to its end. on_step gets a few words for each tool call."""
    command = [
        shutil.which("claude") or "claude", "-p", "--model", model, "--permission-mode", "acceptEdits",
        "--tools", tools, "--allowedTools", tools, "--strict-mcp-config", "--max-turns", str(max_turns),
        "--output-format", "stream-json", "--verbose", "--json-schema", schema.for_agent(schema_name),
    ]  # fmt: skip
    environment = dict(os.environ, CLAUDE_UNATTENDED="1", CLAUDE_RUN_KIND=kind, CLAUDE_RUN_ID=run, PYTHONUTF8="1")
    final, lines = {}, []
    # Claude takes its project, settings, and hooks from the working directory.
    with subprocess.Popen(
        command, cwd=root, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    ) as process:  # fmt: skip
        write_text(_running_file(root, process.pid), "")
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
                    final = event
                elif event.get("type") == "assistant":
                    for block in (event.get("message") or {}).get("content") or []:
                        if isinstance(block, dict) and block.get("type") == "tool_use":
                            on_step(describe(root, block))
            code = process.wait()
        finally:
            if process.poll() is not None:
                remove(_running_file(root, process.pid))
    raw = "\n".join(lines)
    result = final.get("structured_output")
    if isinstance(result, dict) and not schema.problems(result, schema.load(schema_name)):
        ended = "reported"
    elif final.get("terminal_reason") == "max_turns" or final.get("subtype") == "error_max_turns":
        ended = "turn_limit"
    elif USAGE_LIMIT.search(raw):
        ended = "usage_limit"
    else:
        ended = "interrupted"
    usage = final.get("usage") or {}
    return Attempt(
        ended,
        result if ended == "reported" else {},
        str(final.get("result") or raw),
        code,
        int(final.get("num_turns") or 0),
        {name: int(usage.get(theirs) or 0) for name, theirs in TOKENS.items()},
    )
