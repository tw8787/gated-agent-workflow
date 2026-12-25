"""What a shell command would do, read from its text.

These are guardrails against accidents, not a sandbox. They match text, so they err
on the side of blocking, and a script that hides what it does gets past them.
"""

import json
import os
import re

from workflow import REPOSITORY
from workflow.core import project
from workflow.core.paths import PROJECT_FILE
from workflow.setup import detect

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


def slashes(path: str) -> str:
    """The path with forward slashes and no slash at its end."""
    return path.replace("\\", "/").rstrip("/")


def project_root() -> str:
    """The project the session runs in."""
    return os.path.normpath(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def in_project(path: str) -> str:
    """The path relative to the project, with forward slashes.

    A path into the workflow repository comes back as the project's own path to
    the same file, so a rule about .claude/ holds whichever way a run gets there.
    """
    project = project_root()
    normal = slashes(os.path.normpath(path if os.path.isabs(path) else os.path.join(project, path)))
    root = slashes(project)
    if normal.lower().startswith(root.lower() + "/"):
        return normal[len(root) + 1 :]
    real, repository = slashes(os.path.realpath(normal)), slashes(REPOSITORY)
    if real.lower().startswith(repository.lower() + "/"):
        return ".claude" + real[len(repository) :]
    return normal


def names_repository(command: str) -> bool:
    """True when the command names the workflow repository itself, however it is written."""
    text = re.sub(r"/+", "/", command.replace("\\", "/")).lower()
    repository = slashes(REPOSITORY).lower()
    as_git_bash = re.sub(r"^([a-z]):/", r"/\1/", repository)
    return any(name in text for name in (repository, as_git_bash, "../" + os.path.basename(repository)))


def protected_paths() -> list[str]:
    """The paths workflow.json lists under "protected": Claude reads them and never changes them.

    Raises ValueError when the file cannot be read, so a typing mistake never lifts the protection.
    """
    try:
        with open(os.path.join(project_root(), PROJECT_FILE), encoding="utf-8-sig") as handle:
            paths = json.load(handle).get("protected", [])
    except FileNotFoundError:
        return []
    if not isinstance(paths, list) or not all(isinstance(path, str) and path.strip("./\\ ") for path in paths):
        raise ValueError(f'"protected" in {PROJECT_FILE} must be a list of paths')
    return [slashes(path) for path in paths]


def judged_by() -> list[str]:
    """What an unattended run is judged by: the project's conventions and its adapter, and the settings of its tools."""
    try:
        with open(os.path.join(project_root(), PROJECT_FILE), encoding="utf-8-sig") as handle:
            own = [slashes(path) for path in project.judged_by(json.load(handle))]
    except FileNotFoundError:
        own = []
    return [*own, *sorted(detect.TOOL_SETTINGS)]


def names_any(paths: list[str]):
    """Matches text that names one of the paths, or None when there are none."""
    names = "|".join(re.escape(path).replace("/", r"[/\\]+") for path in paths)
    return re.compile(rf"(^|[\s\"'=/\\])({names})(?![\w-])", re.IGNORECASE) if paths else None


def _links(project: str) -> dict:
    """Every link in the project's root, in .claude, and among its skills, with the real folder behind it."""
    found = {}
    for parent in (project, os.path.join(project, ".claude"), os.path.join(project, ".claude", "skills")):
        for name in os.listdir(parent) if os.path.isdir(parent) else ():
            path = os.path.join(parent, name)
            expected = os.path.join(os.path.realpath(parent), name)
            real = os.path.realpath(path)
            if os.path.isdir(path) and os.path.normcase(real) != os.path.normcase(expected):
                found[path] = real
    return found


def deletes_for_good(command: str) -> str:
    """The target of a recursive delete that git could not undo, or "".

    A delete is refused when its target is, or holds, one of these:
    - the root of any drive, wherever the project is;
    - the project itself, or the home folder;
    - its git folder;
    - a link, or the real folder behind it: a delete through a link empties the real one;
    - a path workflow.json protects.
    Anything else, such as .workflow/reviews, may be deleted.
    """
    project = project_root()
    links = _links(project)
    protected = [project, os.path.expanduser("~"), os.path.join(project, ".git"), *links, *links.values(), REPOSITORY]
    protected += [os.path.join(project, path) for path in protected_paths()]
    protected = [slashes(path).lower() + "/" for path in protected]
    for part in re.split(r"[;&|\n()]+", command):
        words = [word.strip("\"'") for word in part.split()]
        verb = next((i for i, word in enumerate(words) if DELETE_RE.fullmatch(word)), None)
        if verb is None or not any(RECURSIVE_RE.fullmatch(word) for word in words[verb + 1 :]):
            continue
        for word in words[verb + 1 :]:
            if word.startswith("-"):
                continue
            path = re.sub(r"^/([A-Za-z])(?=/|$)", r"\1:", word) if os.name == "nt" else word  # a drive in Git Bash
            path = re.sub(r"^(~|\$HOME|\$\{HOME\})(?=/|$)", lambda _: os.path.expanduser("~"), path)
            path = re.sub(r"(^|/)\*$", r"\1.", path.replace("\\", "/"))  # all of a folder is the folder
            if re.fullmatch(r"([A-Za-z]:)?/*\.?", path) and path not in ("", "."):
                return word
            target = slashes(os.path.normpath(os.path.join(project, path))).lower() + "/"
            if any(folder.startswith(target) for folder in protected):
                return word
    return ""
