"""PreToolUse hook: keep .local-docs/ read-only for Claude, and refuse a delete git cannot undo.

Permission rules (Edit(...) deny) stop the file tools, but not shell
commands. This hook reads the shell command Claude is about to run and
blocks it (exit 2, reason on stderr) when it would change .local-docs/:

- it names local-docs and contains a write operation (a redirect, sed -i,
  rm, mv, cp, tee, touch, PowerShell write cmdlets, git rm/mv/checkout/...);
- or it runs `git clean` with -x/-X, which deletes gitignored files,
  .local-docs/ included;
- or it deletes, recursively, the project or a folder above it, .git, or a
  folder linked to the workflow repository. Other folders may be deleted.

Reading .local-docs/ (cat, grep, the Read tool) is never blocked. The check
is a guard against accidents, not a sandbox: it matches text, so it errs on
the side of blocking (for example `cp .local-docs/a elsewhere` is blocked
too). Any other command passes untouched.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_patterns import WRITE_RE, deletes_a_protected_folder  # noqa: E402 - the hook folder is not a package

GIT_CLEAN_IGNORED_RE = re.compile(r"\bgit\b[^|;&\n]*\bclean\b[^|;&\n]*\s-[A-Za-z]*[xX]", re.IGNORECASE)


def block(reason: str) -> None:
    print(reason, file=sys.stderr)
    sys.exit(2)


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return  # not our input shape; let it through
    command = (payload.get("tool_input") or {}).get("command") or ""
    if not isinstance(command, str):
        return
    if GIT_CLEAN_IGNORED_RE.search(command):
        block(
            "Blocked by .claude/hooks/protect-local-docs.py: `git clean -x/-X` "
            "deletes gitignored files, which would wipe .local-docs/. "
            "Ask the user to run it themselves if it is really needed."
        )
    target = deletes_a_protected_folder(command)
    if target:
        block(
            f"Blocked by .claude/hooks/protect-local-docs.py: deleting {target} would take the project, its git "
            "history, or the linked workflow with it. Name the folder inside the project to delete."
        )
    # The folder name with its leading dot, so a file that merely contains
    # "local-docs" in its name (like this hook) does not trigger the block.
    if re.search(r"\.local-docs", command, re.IGNORECASE) and WRITE_RE.search(command):
        block(
            "Blocked by .claude/hooks/protect-local-docs.py: .local-docs/ is "
            "read-only for Claude. Do not modify it by any means; describe the "
            "change and let the user make it. (Reading it with Read or Grep is fine.)"
        )


if __name__ == "__main__":
    main()
