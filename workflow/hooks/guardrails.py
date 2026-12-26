"""The guardrails: each looks at one action and returns why it is refused, or "".

One process answers for all of them. Claude Code runs it before a tool is used
(pre-tool-use), before a typed slash command (prompt), and when a session
starts (session-start). For a tool, exit code 2 refuses the call and Claude
reads the reason. Anything that goes wrong here refuses too.

An unattended run is one the pipeline started: CLAUDE_UNATTENDED=1.
"""

import contextlib
import json
import os
import re
import sys

from workflow import PACKAGE
from workflow.core import layout, project, rules, state
from workflow.core.files import read_text
from workflow.core.paths import PROJECT_FILE, SPEC, STATE
from workflow.hooks import shell
from workflow.reporting import events

FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}

RULE_FILES = re.compile(
    r"(^|[\s\"'=/\\])(workflow\.json|\.claude[/\\]+settings(\.local)?\.json)(?![\w-])", re.IGNORECASE
)
STATE_FILE = re.compile(r"(^|[\s\"'=/\\])state\.json\b", re.IGNORECASE)
NEVER_IN_A_RUN = re.compile(
    r"(^|[\s\"'=/\\])(state\.json\b|\.claude[/\\]|CLAUDE\.md\b|workflow\.json\b)", re.IGNORECASE
)
CLEAN_IGNORED = re.compile(r"\bgit\b[^|;&\n]*\bclean\b[^|;&\n]*\s-[A-Za-z]*[xX]", re.IGNORECASE)
# The workflow's own command names .claude/ and changes nothing there.
OWN_COMMAND = re.compile(r"python3?\s+[\"']?\.claude[/\\]workflow[\"']?\s+([a-z-]+)", re.IGNORECASE)
RUN_COMMANDS = ("test", "lint", "affected-tests", "status", "reviews", "commit")
CHANGES_HISTORY = re.compile(
    r"\bgit(\s+-[Cc]\s+\S+|\s+--?[\w-]+(=\S+)?)*\s+"
    r"(commit|push|merge|rebase|cherry-pick|revert|am|update-ref|commit-tree)(?![\w-])",
    re.IGNORECASE,
)
# The other kinds of run commit by design: verify-documentation, and the release check's fixes.
MAY_NOT_COMMIT = ("task", "review")


class Action:
    """What Claude is about to do."""

    def __init__(self, payload: dict):
        given = payload.get("tool_input") or {}
        self.tool = str(payload.get("tool_name") or "")
        self.unattended = os.environ.get("CLAUDE_UNATTENDED") == "1"
        self.root = shell.project_root()
        path = given.get("file_path") or given.get("notebook_path") or ""
        self.path = shell.in_project(str(path)) if path else ""
        self.command = str(given.get("command") or "") if self.tool in SHELL_TOOLS else ""
        self.skill = str(given.get("skill") or "")

    @property
    def edits(self) -> bool:
        """True for the tools that write a file."""
        return self.tool in FILE_TOOLS

    @property
    def writes(self) -> bool:
        """True for a shell command that looks as if it writes something."""
        return bool(shell.WRITE_RE.search(self.command))


def _state(root: str):
    try:
        return state.read_state(root)
    except state.Refused:
        return None


def guard_skills(action: Action) -> str:
    """A workflow skill runs only at the stages the rules give it.

    An unattended run follows a skill by reading its file, so reading one counts.
    """
    name = action.skill if action.tool == "Skill" else ""
    if action.tool == "Read" and action.unattended:
        found = re.match(r"\.claude/skills/([^/]+)/", action.path, re.IGNORECASE)
        name = found.group(1) if found else ""
    if not name or not rules.is_workflow_skill(action.root, name):
        return ""
    return rules.refusal(action.root, name.strip().lstrip("/"), _state(action.root), action.unattended)


def guard_stage(action: Action) -> str:
    """Only the stage command and the pipeline write the state."""
    if action.edits and action.path.lower() == STATE:
        return f"{STATE} is written only by the stage command, which checks the rules. "
    if STATE_FILE.search(action.command) and action.writes:
        return f"the command names {STATE} and would write a file. Read it in a command that writes nothing."
    return ""


def guard_run(action: Action) -> str:
    """An unattended run follows the rules and never changes them, and leaves the history to the pipeline."""
    if not action.unattended:
        return ""
    if action.edits and NEVER_IN_A_RUN.search("/" + action.path):
        return f"{action.path} is not a run's to change. If the work needs that change, say so in your result."
    if action.edits and action.path.lower() == SPEC and os.environ.get("CLAUDE_RUN_KIND") == "task":
        return f"{SPEC} is what the user approved. If the task needs another spec, say so in your result."
    judge = shell.names_any(shell.judged_by())
    edited = action.edits and (judge.match("/" + action.path) or project.is_tool_settings(action.path))
    if edited or (action.writes and judge.search(action.command)):
        return (
            "the project's conventions, its adapter, and the settings of its linter and tests are what this run is "
            "judged by, so it never changes them. If the work needs that change, say so in your result."
        )
    if not action.command:
        return ""
    if re.search(r"\bgit\b[^|;&\n]*--no-verify\b", action.command, re.IGNORECASE):
        return "--no-verify skips the hooks. Hooks are never bypassed."
    used = [found.group(1).lower() for found in OWN_COMMAND.finditer(action.command)]
    commits = "commit" in used or CHANGES_HISTORY.search(action.command)
    if os.environ.get("CLAUDE_RUN_KIND") in MAY_NOT_COMMIT and commits:
        return "this run never commits, merges, or pushes. The pipeline does, after its checks."
    for name in used:
        if name not in RUN_COMMANDS:
            return f"an unattended run never uses the command '{name}'."
    rest = OWN_COMMAND.sub("", action.command)
    if (NEVER_IN_A_RUN.search(rest) or shell.names_repository(rest)) and shell.WRITE_RE.search(rest):
        return "the command names a file a run never changes, and would write something."
    return ""


def guard_protected(action: Action) -> str:
    """The paths the project protects stay as they are, and so does the list of them."""
    try:
        names = shell.names_any(shell.protected_paths())
    except ValueError as error:
        return f"the protected paths are unknown, because workflow.json cannot be read: {error}."
    if action.edits:
        if names and names.match("/" + action.path):
            return f"{action.path} is protected by workflow.json. Describe the change and let the user make it."
        return ""
    if names and names.search(action.command) and action.writes:
        return "the command names a path workflow.json protects, and would change something. Reading it is fine."
    if RULE_FILES.search(action.command) and action.writes:
        return "the command names a file that holds the rules. Change it with the Edit tool, which asks the user."
    return ""


def guard_deletes(action: Action) -> str:
    """What git cannot bring back is not deleted."""
    if CLEAN_IGNORED.search(action.command):
        return "`git clean -x` deletes every file git ignores. Ask the user to run it if it is really needed."
    try:
        target = shell.deletes_for_good(action.command) if action.command else ""
    except ValueError:
        return ""  # guard_protected has refused it
    if target:
        return (
            f"deleting {target} would take the project, its git history, a linked folder, or a protected path with "
            "it. Name the folder inside the project to delete."
        )
    return ""


def guard_layout(action: Action) -> str:
    """A document goes where this project keeps it, not where the workflow keeps it by default."""
    if not action.edits:
        return ""
    try:
        right = layout.load(action.root).moved(action.path)
    except layout.LayoutError as error:
        return "" if action.path == PROJECT_FILE else f"the layout of the documents is unknown. {error}"
    return f"this project keeps that document at {right}." if right else ""


GUARDRAILS = (guard_skills, guard_stage, guard_run, guard_protected, guard_layout, guard_deletes)


def refusal(payload: dict) -> str:
    """Why the action is refused, or ""."""
    action = Action(payload)
    for guardrail in GUARDRAILS:
        reason = guardrail(action)
        if reason:
            if action.unattended:
                _report(action, guardrail.__name__.removeprefix("guard_"))
            return reason
    return ""


def _report(action: Action, rule: str) -> None:
    """Logs that a run was refused something, without what it was. A refusal never depends on the log."""
    with contextlib.suppress(OSError, ValueError):
        run = os.environ.get("CLAUDE_RUN_ID") or None
        events.emit(action.root, "action.refused", {"run": run, "tool": action.tool, "rule": rule})


def pre_tool_use(payload: dict) -> int:
    """Answers for a tool call."""
    reason = refusal(payload)
    if reason:
        print(f"Blocked by the workflow: {reason}", file=sys.stderr)
        return 2
    return 0


def prompt(payload: dict) -> int:
    """Answers for a slash command the user typed."""
    root, name = shell.project_root(), str(payload.get("command_name") or "").strip().lstrip("/")
    if rules.is_workflow_skill(root, name):
        reason = rules.refusal(root, name, _state(root), unattended=False)
        if reason:
            print(json.dumps({"decision": "block", "reason": f"Blocked by the workflow: {reason}"}))
    return 0


def session_start(_: dict) -> int:
    """Puts the guide into the session, and the project's own layout when it has one."""
    text = read_text(os.path.join(PACKAGE, "guide.md"))
    print(text)
    try:
        notice = layout.load(shell.project_root()).notice()
    except layout.LayoutError as error:
        notice = f"The layout of the documents cannot be read. {error}"
    if notice:
        print(f"## This project's layout\n\n{notice}")
    return 0


ANSWERS = {"pre-tool-use": pre_tool_use, "prompt": prompt, "session-start": session_start}


def run(event: str) -> int:
    """Answers one event, its payload on stdin."""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0  # not a payload this knows
    return ANSWERS[event](payload if isinstance(payload, dict) else {})
