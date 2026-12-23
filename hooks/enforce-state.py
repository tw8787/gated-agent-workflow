"""Hook: enforce the workflow's state rules, from .claude/workflow/state-rules.json.

The rules file is the only list of where each project skill may run. This hook
reads the Current node in .workflow/state.md and refuses, with the reason, anything the
rules do not allow. No skill's own text can widen it.

- PreToolUse, Skill tool: a project skill Claude starts. Checked against the
  skill's "invoke" rules, or its "unattended" rules in an unattended run.
- UserPromptExpansion: a project skill the user types as a slash command.
  Checked against its "invoke" rules.
- PreToolUse, Read, unattended runs only: an unattended run follows a skill by
  reading its files (the scripts tell it to), not through the Skill tool. A run
  may read a skill's folder only where the skill's "unattended" rules allow it.
- PreToolUse, Edit/Write/MultiEdit/NotebookEdit and Bash/PowerShell: .workflow/state.md
  is written only by scripts/set_state.py (the update-state skill runs it) and
  by the chain. A direct edit, or a shell command that names .workflow/state.md and
  would write, is refused in every session. An unattended run may not run
  scripts/set_state.py at all.

A skill that is not a folder in .claude/skills/ (a plugin or global skill) is
not the workflow's and passes. A project skill with no entry in the rules, a
condition the hook does not know, a node the rules do not list, or a rules file
it cannot read: refused. The hook fails closed for the workflow's own skills.

Interactive reads of skill files are never blocked: the user edits the workflow.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_patterns import (  # noqa: E402 - the hook folder is not a package
    FILE_TOOLS,
    SHELL_TOOLS,
    WRITE_RE,
    relative_to_project,
)

RULES_PATH = ".claude/workflow/state-rules.json"
STATE_PATH = ".workflow/state.md"
STATE_FILE_RE = re.compile(r"(^|[\s\"'=/\\])state\.md\b", re.IGNORECASE)
SET_STATE_RE = re.compile(r"set_state\.py", re.IGNORECASE)
SKILL_DIR_RE = re.compile(r"^\.claude/skills/([^/]+)/", re.IGNORECASE)
OPEN_CALL_RE = re.compile(r"^- ", re.MULTILINE)
BLOCKED_TASK_RE = re.compile(r"^- Status: Blocked", re.MULTILINE)
HOOK_NAME = ".claude/hooks/enforce-state.py"


class RulesError(Exception):
    """The rules file is missing, unreadable, or malformed."""


def project_root(payload: dict) -> str:
    """Returns the project root: CLAUDE_PROJECT_DIR, else the payload's cwd."""
    return os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()


def read_text(root: str, relative: str) -> str | None:
    """Returns a project file's text, or None when it does not exist."""
    path = os.path.join(root, relative)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def load_rules(root: str) -> dict:
    """Returns the parsed rules file. Raises RulesError when it cannot."""
    text = read_text(root, RULES_PATH)
    if text is None:
        raise RulesError(f"{RULES_PATH} is missing")
    try:
        rules = json.loads(text)
    except ValueError as error:
        raise RulesError(f"{RULES_PATH} is not valid JSON: {error}") from error
    if not isinstance(rules.get("skills"), dict) or not isinstance(rules.get("nodes"), list):
        raise RulesError(f"{RULES_PATH} has no 'skills' object or no 'nodes' list")
    return rules


def read_state(root: str) -> dict | None:
    """Returns the state's Current node and Last completed, or None if .workflow/state.md is missing."""
    text = read_text(root, STATE_PATH)
    if text is None:
        return None
    node = re.search(r"^Current node:\s*(.+?)\s*$", text, re.MULTILINE)
    last = re.search(r"^Last completed:\s*(.+?)\s*$", text, re.MULTILINE)
    return {
        "node": node.group(1) if node else "",
        "last_completed": last.group(1) if last else "",
    }


def condition_holds(condition: str, root: str, state: dict) -> bool:
    """True when the condition holds on disk. Raises RulesError for an unknown condition."""
    if condition == "blocked-task":
        tasks = read_text(root, ".workflow/tasks.md") or ""
        return bool(BLOCKED_TASK_RE.search(tasks))
    if condition.startswith("open-calls:"):
        loop = condition.split(":", 1)[1]
        if loop not in ("spec", "implementation", "documentation"):
            raise RulesError(f"unknown critic loop in condition '{condition}'")
        calls = read_text(root, f".workflow/critic/{loop}/open-calls.md") or ""
        return bool(OPEN_CALL_RE.search(calls))
    if condition == "spec-recheck":
        return (
            read_text(root, ".workflow/critic/spec/recheck-base.md") is not None
            and not os.path.exists(os.path.join(root, ".workflow/critic/spec/done"))
        )
    if condition.startswith("last-completed:"):
        return state["last_completed"] == condition.split(":", 1)[1]
    raise RulesError(f"unknown condition '{condition}'")


def project_skill(root: str, name: str) -> str | None:
    """Returns the skill's folder name if it is a project skill, else None."""
    name = name.strip().lstrip("/")
    if not name or ":" in name:
        return None  # a plugin skill, never the workflow's
    if os.path.isdir(os.path.join(root, ".claude", "skills", name)):
        return name
    return None


def describe(rule_list: list) -> str:
    """Says where a rule list allows a skill, in one line."""
    if not rule_list:
        return "nowhere"
    parts = []
    for rule in rule_list:
        nodes = " or ".join(rule.get("nodes", []))
        nodes = "any node" if nodes == "*" else nodes
        when = rule.get("when")
        parts.append(f"{nodes} when {when}" if when else nodes)
    return "; ".join(parts)


def check_skill(root: str, skill: str, mode: str) -> str | None:
    """Returns the refusal reason for running a project skill now, or None if allowed.

    mode is "invoke" (Claude or the user starts it) or "unattended" (an
    unattended run starts or reads it).
    """
    try:
        rules = load_rules(root)
        entry = rules["skills"].get(skill)
        if entry is None:
            return (
                f"{skill} has no entry in {RULES_PATH}. A project skill runs only where "
                "the rules say."
            )
        state = read_state(root)
        if state is None:
            if skill in rules.get("state_missing_allows", []):
                return None
            return f".workflow/state.md is missing, so {skill} cannot run. Recreate the state first."
        node = state["node"]
        if node not in rules["nodes"]:
            return f".workflow/state.md names the node '{node}', which {RULES_PATH} does not list."
        rule_list = entry.get(mode)
        if not isinstance(rule_list, list):
            return f"{skill} has no '{mode}' list in {RULES_PATH}."
        for rule in rule_list:
            nodes = rule.get("nodes", [])
            if node not in nodes and "*" not in nodes:
                continue
            when = rule.get("when")
            if when is None or condition_holds(when, root, state):
                return None
        where = describe(rule_list)
        allowed = (
            f"an unattended run may use it only at {where}"
            if mode == "unattended"
            else f"it runs only at {where}"
        )
        return (
            f"{skill} cannot run at '{node}': {allowed}. "
            f"The node is in .workflow/state.md and the rules are in {RULES_PATH}; neither may be "
            "worked around. Stop and tell the user."
        )
    except RulesError as error:
        return f"the state rules cannot be read ({error}), so no workflow skill may run."


def state_write_reason(tool: str, tool_input: dict, unattended: bool) -> str | None:
    """Returns the refusal reason if the tool call would write .workflow/state.md, else None."""
    if tool in FILE_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if isinstance(path, str) and relative_to_project(path).lower() == STATE_PATH:
            return (
                ".workflow/state.md is written only by scripts/set_state.py (run by the update-state "
                "skill) and by the chain. Invoke update-state with the destination node."
            )
        return None
    if tool in SHELL_TOOLS:
        command = tool_input.get("command") or ""
        if not isinstance(command, str):
            return None
        if unattended and SET_STATE_RE.search(command):
            return "an unattended run never moves the state; the chain does."
        if STATE_FILE_RE.search(command) and WRITE_RE.search(command):
            return (
                "the command names .workflow/state.md and would write a file. .workflow/state.md is written "
                "only by scripts/set_state.py. Read it in a command that writes nothing."
            )
    return None


def deny_tool(reason: str) -> None:
    """Refuses a tool call; Claude reads the reason."""
    print(f"Blocked by {HOOK_NAME}: {reason}", file=sys.stderr)
    sys.exit(2)


def block_prompt(reason: str) -> None:
    """Refuses a typed command; the user reads the reason."""
    print(json.dumps({"decision": "block", "reason": f"Blocked by {HOOK_NAME}: {reason}"}))
    sys.exit(0)


def handle_pre_tool_use(payload: dict, root: str, unattended: bool) -> None:
    """Checks a tool call: a skill start, an unattended skill read, a state write."""
    tool = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}
    mode = "unattended" if unattended else "invoke"

    if tool == "Skill":
        skill = project_skill(root, str(tool_input.get("skill") or ""))
        if skill:
            reason = check_skill(root, skill, mode)
            if reason:
                deny_tool(reason)
        return

    if tool == "Read" and unattended:
        path = tool_input.get("file_path") or ""
        match = SKILL_DIR_RE.match(relative_to_project(str(path)))
        if match:
            skill = project_skill(root, match.group(1))
            if skill:
                reason = check_skill(root, skill, "unattended")
                if reason:
                    deny_tool(reason)
        return

    reason = state_write_reason(tool, tool_input, unattended)
    if reason:
        deny_tool(reason)


def handle_prompt_expansion(payload: dict, root: str) -> None:
    """Checks a slash command the user typed."""
    skill = project_skill(root, str(payload.get("command_name") or ""))
    if skill:
        reason = check_skill(root, skill, "invoke")
        if reason:
            block_prompt(reason)


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return  # not our input shape; let it through
    root = project_root(payload)
    unattended = os.environ.get("CLAUDE_UNATTENDED") == "1"
    event = payload.get("hook_event_name") or ""
    if event == "PreToolUse":
        handle_pre_tool_use(payload, root, unattended)
    elif event == "UserPromptExpansion":
        handle_prompt_expansion(payload, root)


if __name__ == "__main__":
    main()
