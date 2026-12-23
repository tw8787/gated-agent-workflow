"""Shell-command patterns the protection hooks share.

protect-unattended.py and enforce-state.py both decide whether a shell command
would change a file it names. They match text, so they err on the side of
blocking. One copy of the patterns lives here so the two hooks never drift.
"""

import os
import re

WRITE_PATTERNS = [
    r">(?!&|\s*/dev/null|\s*\$null)",  # redirect into a file (not 2>&1, not /dev/null)
    r"\b(sed|perl)\b[^|;&\n]*\s-[A-Za-z]*i",  # in-place edit
    r"\b(rm|rmdir|unlink|shred|mv|cp|tee|touch|truncate|chmod|attrib|ln|dd|install)\b",
    r"\b(Set-Content|Add-Content|Out-File|Clear-Content|Remove-Item|Move-Item|"
    r"Copy-Item|Rename-Item|New-Item|Set-ItemProperty)\b",
    r"\b(del|erase|move|copy|ren|rename|xcopy|robocopy)\b",  # cmd.exe
    r"File\]::(Write|Append|Delete|Move|Copy|Create|Replace|Open)",  # .NET
    r"\bgit\b[^|;&\n]*\b(rm|mv|checkout|restore|clean|stash|reset)\b",
    r"\b(open|write_text|write_bytes|replace|rename|unlink|remove)\s*\(",  # inline scripts
]
WRITE_RE = re.compile("|".join(WRITE_PATTERNS), re.IGNORECASE)
NO_VERIFY_RE = re.compile(r"\bgit\b[^|;&\n]*--no-verify\b", re.IGNORECASE)

FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}


def relative_to_project(path: str) -> str:
    """Returns the path relative to the project root, with forward slashes."""
    project = os.environ.get("CLAUDE_PROJECT_DIR", "")
    normalized = path.replace("\\", "/")
    if project:
        root = project.replace("\\", "/").rstrip("/") + "/"
        if normalized.lower().startswith(root.lower()):
            return normalized[len(root):]
    return normalized
