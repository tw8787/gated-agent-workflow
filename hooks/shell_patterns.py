"""Shell-command patterns the protection hooks share.

protect-unattended.py and enforce-state.py both decide whether a shell command
would change a file it names. They match text, so they err on the side of
blocking. One copy of the patterns lives here so the two hooks never drift.
"""

import json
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

DELETE_RE = re.compile(r"(?:\S*/)?(rm|rmdir|rd|Remove-Item|ri|del)", re.IGNORECASE)
RECURSIVE_RE = re.compile(r"-[A-Za-z]*[rR][A-Za-z]*|--recursive|/s", re.IGNORECASE)

FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}


# The folders a project links to the workflow repository.
LINKED_FOLDERS = (".claude/skills", ".claude/hooks", ".claude/workflow", "scripts")


def _slashes(path: str) -> str:
    return path.replace("\\", "/").rstrip("/")


def linked_targets(project: str) -> dict:
    """Maps each linked folder to the real folder behind it, where that is outside the project."""
    root = os.path.realpath(project)
    targets = {}
    for folder in LINKED_FOLDERS:
        path = os.path.join(project, folder)
        real = os.path.realpath(path)
        if os.path.isdir(path) and not _slashes(real).lower().startswith(_slashes(root).lower() + "/"):
            targets[folder] = _slashes(real)
    return targets


def relative_to_project(path: str) -> str:
    """Returns the path relative to the project root, with forward slashes.

    A path into the workflow repository comes back as the project's own path to
    the same file, so a rule about .claude/ holds whichever way a run gets there.
    """
    project = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not project:
        return _slashes(path)
    absolute = path if os.path.isabs(path) else os.path.join(project, path)
    normalized = _slashes(os.path.normpath(absolute))
    root = _slashes(os.path.normpath(project))
    if normalized.lower().startswith(root.lower() + "/"):
        return normalized[len(root) + 1 :]
    real = _slashes(os.path.realpath(absolute))
    for folder, target in linked_targets(project).items():
        if (real + "/").lower().startswith(target.lower() + "/"):
            return folder + real[len(target) :]
    return normalized


def project_root() -> str:
    """The project the session runs in."""
    return os.path.normpath(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def protected_paths() -> list[str]:
    """The paths workflow.json lists under "protected": Claude reads them and never changes them.

    Raises ValueError when the file cannot be read, so a typing mistake never lifts the protection.
    """
    try:
        with open(os.path.join(project_root(), "workflow.json"), encoding="utf-8-sig") as handle:
            paths = json.load(handle).get("protected", [])
    except FileNotFoundError:
        return []
    if not isinstance(paths, list) or not all(isinstance(path, str) and path.strip("./\\ ") for path in paths):
        raise ValueError('"protected" in workflow.json must be a list of paths')
    return [_slashes(path) for path in paths]


def protected_path_re(paths: list[str]):
    """Matches a command or a path that names one of the paths, or None when there are none."""
    names = "|".join(re.escape(path).replace("/", r"[/\\]+") for path in paths)
    return re.compile(rf"(^|[\s\"'=/\\])({names})(?![\w-])", re.IGNORECASE) if paths else None


def _links(project: str) -> dict:
    """Every link in the project's root and in .claude, with the real folder behind it."""
    found = {}
    for parent in (project, os.path.join(project, ".claude")):
        for name in os.listdir(parent) if os.path.isdir(parent) else ():
            path = os.path.join(parent, name)
            expected = os.path.join(os.path.realpath(parent), name)
            real = os.path.realpath(path)
            if os.path.isdir(path) and os.path.normcase(real) != os.path.normcase(expected):
                found[path] = real
    return found


def deletes_a_protected_folder(command: str) -> str:
    """The target of a recursive delete that git could not undo, or "".

    A delete is refused when its target is, or holds, one of these:
    - the project itself;
    - its git folder;
    - a link, or the real folder behind it: a delete through a link empties the real one;
    - a path workflow.json protects.
    Anything else, such as .workflow/critic, may be deleted.
    """
    project = project_root()
    links = _links(project)
    protected = [project, os.path.join(project, ".git"), *links, *links.values()]
    protected += [os.path.join(project, path) for path in protected_paths()]
    protected = [_slashes(path).lower() + "/" for path in protected]
    for part in re.split(r"[;&|\n()]+", command):
        words = [word.strip("\"'") for word in part.split()]
        verb = next((i for i, word in enumerate(words) if DELETE_RE.fullmatch(word)), None)
        if verb is None or not any(RECURSIVE_RE.fullmatch(word) for word in words[verb + 1 :]):
            continue
        for word in words[verb + 1 :]:
            if word.startswith("-"):
                continue
            path = re.sub(r"^/([A-Za-z])(?=/|$)", r"\1:", word)  # as Git Bash writes a drive
            path = re.sub(r"^(~|\$HOME|\$\{HOME\})(?=/|$)", lambda _: os.path.expanduser("~"), path)
            path = re.sub(r"(^|/)\*$", r"\1.", path.replace("\\", "/"))  # all of a folder is the folder
            target = _slashes(os.path.normpath(os.path.join(project, path + "/"))).lower() + "/"
            if any(folder.startswith(target) for folder in protected):
                return word
    return ""


def names_workflow_repository(command: str) -> bool:
    """True when a shell command names a real folder behind one of the project's links."""
    project = os.environ.get("CLAUDE_PROJECT_DIR", "")
    text = command.replace("\\", "/").replace("//", "/").lower()
    for target in linked_targets(project).values() if project else ():
        # The repository, not only the linked folder: `cd <repository> && ...` reaches it too.
        repository = os.path.dirname(target).lower()
        drive = re.sub(r"^([a-z]):/", r"/\1/", repository)  # as Git Bash writes it
        name = "/" + os.path.basename(repository)  # as ../<name> reaches it
        if repository in text or drive in text or ".." + name in text:
            return True
    return False
