"""PreToolUse hook: keep an unattended run away from the rules it follows.

An unattended run - a card run, a critic, a chain node, a release check step - is
started by scripts/run-claude.ps1, which sets CLAUDE_UNATTENDED=1 in its
environment. For such a run, this hook blocks (exit 2, reason on stderr):

- an Edit, Write, MultiEdit, or NotebookEdit of a protected path;
- a shell command that names a protected path and contains a write
  operation (a redirect, sed -i, rm, mv, cp, PowerShell write cmdlets, ...);
- a git command that skips the hooks (--no-verify).

Protected paths are the files that define how the work is done, which a run
follows but never changes: .local-docs/, .state.md, scripts/, .claude/, and
CLAUDE.md. The loops, not the runs, write .state.md.

An interactive session (no CLAUDE_UNATTENDED) passes untouched: the user is
there to approve its changes. Reading a protected path is never blocked. The
shell check matches text, so it errs on the side of blocking.
"""

import json
import os
import re
import sys

PROTECTED_PATH_RE = re.compile(
    r"(^|[\s\"'=/\\])(\.local-docs[/\\]|\.state\.md\b|scripts[/\\]|\.claude[/\\]|CLAUDE\.md\b)",
    re.IGNORECASE,
)

WRITE_PATTERNS = [
    r">(?!&|\s*/dev/null|\s*\$null)",  # redirect into a file (not 2>&1, not /dev/null)
    r"\b(sed|perl)\b[^|;&\n]*\s-[A-Za-z]*i",  # in-place edit
    r"\b(rm|rmdir|unlink|shred|mv|cp|tee|touch|truncate|chmod|attrib|ln|dd|install)\b",
    r"\b(Set-Content|Add-Content|Out-File|Clear-Content|Remove-Item|Move-Item|"
    r"Copy-Item|Rename-Item|New-Item|Set-ItemProperty)\b",
    r"\b(del|erase|move|copy|ren|rename|xcopy|robocopy)\b",  # cmd.exe
    r"File\]::(Write|Append|Delete|Move|Copy|Create|Replace|Open)",  # .NET
    r"\bgit\b[^|;&\n]*\b(rm|mv|checkout|restore|clean|stash|reset)\b",
]
WRITE_RE = re.compile("|".join(WRITE_PATTERNS), re.IGNORECASE)
NO_VERIFY_RE = re.compile(r"\bgit\b[^|;&\n]*--no-verify\b", re.IGNORECASE)

FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}


def block(reason: str) -> None:
    """Rejects the tool call, with the reason the run reads."""
    print(f"Blocked by .claude/hooks/protect-unattended.py: {reason}", file=sys.stderr)
    sys.exit(2)


def relative_to_project(path: str) -> str:
    """Returns the path relative to the project root, with forward slashes."""
    project = os.environ.get("CLAUDE_PROJECT_DIR", "")
    normalized = path.replace("\\", "/")
    if project:
        root = project.replace("\\", "/").rstrip("/") + "/"
        if normalized.lower().startswith(root.lower()):
            return normalized[len(root):]
    return normalized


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
                ".state.md, scripts/, .claude/, or CLAUDE.md. If the work needs that change, "
                "stop and report it in the handoff note."
            )
        return

    if tool in SHELL_TOOLS:
        command = tool_input.get("command") or ""
        if not isinstance(command, str):
            return
        if NO_VERIFY_RE.search(command):
            block("--no-verify skips the hooks. Hooks are never bypassed.")
        if PROTECTED_PATH_RE.search(command) and WRITE_RE.search(command):
            block(
                "the command names a protected path and would change it. An unattended run "
                "never changes .local-docs/, .state.md, scripts/, .claude/, or CLAUDE.md."
            )


if __name__ == "__main__":
    main()
