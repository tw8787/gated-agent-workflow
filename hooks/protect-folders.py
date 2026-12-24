"""PreToolUse hook: keep the project's protected paths read-only, and refuse a delete git cannot undo.

The project lists its protected paths in workflow.json, under "protected": files
that are the user's alone, or that git does not hold. In every session this hook
blocks (exit 2, reason on stderr):

- an edit or a write of a protected path;
- a shell command that names one and contains a write operation (a redirect,
  sed -i, rm, mv, cp, tee, PowerShell write cmdlets, git rm/mv/checkout/...);
- a shell command that would change workflow.json or .claude/settings*.json, which
  hold these rules. The Edit tool may change them, and the settings make it ask
  the user each time;
- a recursive delete of the project, its git folder, a linked folder, or a
  protected path. Any other folder may be deleted;
- `git clean` with -x or -X, which deletes everything git ignores.

Reading is never blocked. The check is a guard against accidents, not a sandbox:
it matches text, so it errs on the side of blocking. For example, a copy out of
a protected folder is blocked too.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_patterns import (  # noqa: E402 - the hook folder is not a package
    FILE_TOOLS,
    WRITE_RE,
    deletes_a_protected_folder,
    protected_path_re,
    protected_paths,
    relative_to_project,
)

RULES_RE = re.compile(r"(^|[\s\"'=/\\])(workflow\.json|\.claude[/\\]+settings(\.local)?\.json)(?![\w-])", re.IGNORECASE)
GIT_CLEAN_IGNORED_RE = re.compile(r"\bgit\b[^|;&\n]*\bclean\b[^|;&\n]*\s-[A-Za-z]*[xX]", re.IGNORECASE)


def block(reason: str) -> None:
    """Rejects the tool call, with the reason Claude reads."""
    print(f"Blocked by .claude/hooks/protect-folders.py: {reason}", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return  # not our input shape; let it through
    try:
        names = protected_path_re(protected_paths())
    except ValueError as error:
        block(f"workflow.json cannot be read, so the protected paths are unknown: {error}.")
    tool_input = payload.get("tool_input") or {}

    if payload.get("tool_name") in FILE_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if names and isinstance(path, str) and names.match("/" + relative_to_project(path)):
            block(f"{path} is protected by workflow.json. Describe the change and let the user make it.")
        return

    command = tool_input.get("command") or ""
    if not isinstance(command, str):
        return
    if GIT_CLEAN_IGNORED_RE.search(command):
        block("`git clean -x` deletes every file git ignores. Ask the user to run it if it is really needed.")
    if RULES_RE.search(command) and WRITE_RE.search(command):
        block("the command names the file that holds the rules. Change it with the Edit tool, so the user is asked.")
    target = deletes_a_protected_folder(command)
    if target:
        block(
            f"deleting {target} would take the project, its git history, a linked folder, or a protected path "
            "with it. Name the folder inside the project to delete."
        )
    if names and names.search(command) and WRITE_RE.search(command):
        block(
            "the command names a path workflow.json protects and would change something. Describe the change and "
            "let the user make it. Reading it is fine."
        )


if __name__ == "__main__":
    main()
