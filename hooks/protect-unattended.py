"""PreToolUse hook: keep an unattended run away from the rules it follows.

An unattended run - a task run, a critic, a chain node, a release check step - is
started by scripts/run_claude.py, which sets CLAUDE_UNATTENDED=1 in its
environment. For such a run, this hook blocks (exit 2, reason on stderr):

- an Edit, Write, MultiEdit, or NotebookEdit of a protected path;
- a shell command that names a protected path and contains a write
  operation (a redirect, sed -i, rm, mv, cp, PowerShell write cmdlets, ...);
- a git command that skips the hooks (--no-verify);
- in a task run or a critic, a git command that changes the history. Only the
  loop commits a task, after its checks.

Protected paths are the files that define how the work is done, which a run
follows but never changes: .local-docs/, .workflow/state.md, scripts/, .claude/,
CLAUDE.md, and workflow.json. The loops, not the runs, write .workflow/state.md. The
workflow repository behind the project's links counts as those same paths.

An interactive session (no CLAUDE_UNATTENDED) passes untouched: the user is
there to approve its changes. Reading a protected path is never blocked. The
shell check matches text, so it errs on the side of blocking.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_patterns import (  # noqa: E402 - the hook folder is not a package
    FILE_TOOLS,
    NO_VERIFY_RE,
    SHELL_TOOLS,
    WRITE_RE,
    names_workflow_repository,
    relative_to_project,
)

PROTECTED_PATH_RE = re.compile(
    r"(^|[\s\"'=/\\])(\.local-docs[/\\]|state\.md\b|scripts[/\\]|\.claude[/\\]|CLAUDE\.md\b|workflow\.json\b)",
    re.IGNORECASE,
)

# Running the tests or lint names scripts/ but changes nothing in it.
CHECKS_RE = re.compile(r"python3?\s+scripts/run_(tests|lint)\.py", re.IGNORECASE)

NO_HISTORY_KINDS = ("task", "critic")
HISTORY_RE = re.compile(
    r"\bgit(\s+-[Cc]\s+\S+|\s+--?[\w-]+(=\S+)?)*\s+"
    r"(commit|push|merge|rebase|cherry-pick|revert|am|update-ref|commit-tree)(?![\w-])",
    re.IGNORECASE,
)


def block(reason: str) -> None:
    """Rejects the tool call, with the reason the run reads."""
    print(f"Blocked by .claude/hooks/protect-unattended.py: {reason}", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    if os.environ.get("CLAUDE_UNATTENDED") != "1":
        return
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return  # not our input shape; let it through
    tool = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}

    if tool in FILE_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if isinstance(path, str) and PROTECTED_PATH_RE.search("/" + relative_to_project(path)):
            block(
                f"{path} is protected. An unattended run never changes .local-docs/, "
                ".workflow/state.md, scripts/, .claude/, CLAUDE.md, or workflow.json. If the work needs that change, "
                "stop and report it in the handoff note."
            )
        return

    if tool in SHELL_TOOLS:
        command = tool_input.get("command") or ""
        if not isinstance(command, str):
            return
        if NO_VERIFY_RE.search(command):
            block("--no-verify skips the hooks. Hooks are never bypassed.")
        if os.environ.get("CLAUDE_RUN_KIND") in NO_HISTORY_KINDS and HISTORY_RE.search(command):
            block("a task run or a critic never commits, merges, or pushes. The loop does, after its checks.")
        protected = PROTECTED_PATH_RE.search(CHECKS_RE.sub("", command)) or names_workflow_repository(command)
        if protected and WRITE_RE.search(command):
            block(
                "the command names a protected path and would change it. An unattended run "
                "never changes .local-docs/, .workflow/state.md, scripts/, .claude/, CLAUDE.md, or workflow.json."
            )


if __name__ == "__main__":
    main()
