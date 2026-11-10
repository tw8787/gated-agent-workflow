"""PreToolUse hook: keep .local-docs/ read-only for Claude.

Permission rules (Edit(...) deny) stop the file tools, but not shell
commands. This hook reads the shell command Claude is about to run and
blocks it (exit 2, reason on stderr) when it would change .local-docs/:

- it names local-docs and contains a write operation (a redirect, sed -i,
  rm, mv, cp, tee, touch, PowerShell write cmdlets, git rm/mv/checkout/...);
- or it runs `git clean` with -x/-X, which deletes gitignored files,
  .local-docs/ included.

Reading .local-docs/ (cat, grep, the Read tool) is never blocked. The check
is a guard against accidents, not a sandbox: it matches text, so it errs on
the side of blocking (for example `cp .local-docs/a elsewhere` is blocked
too). Any other command passes untouched.
"""

import json
import re
import sys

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
GIT_CLEAN_IGNORED_RE = re.compile(
    r"\bgit\b[^|;&\n]*\bclean\b[^|;&\n]*\s-[A-Za-z]*[xX]", re.IGNORECASE
)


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
