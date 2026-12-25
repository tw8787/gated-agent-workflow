"""File access, git, and locking, shared by every module."""

import contextlib
import hashlib
import json
import os
import re
import subprocess
import time

from workflow import REPOSITORY

# What a project links to. git sees neither an edit made through a link nor one made here.
LINKED_SOURCES = ("workflow", "skills")


def read_text(path: str) -> str:
    """Returns a text file's content with \\n line ends, or "" when it is missing."""
    try:
        with open(path, encoding="utf-8-sig") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def write_text(path: str, text: str) -> None:
    """Writes a text file whole, through a temporary file, so no reader sees half of it."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temporary = f"{path}.{os.getpid()}.tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    for attempt in range(20):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:  # Windows: a reader has the file open
            if attempt == 19:
                os.remove(temporary)
                raise
            time.sleep(0.05)


def read_json(path: str) -> dict:
    """Returns a JSON file's object, or {} when it is missing or half written."""
    try:
        found = json.loads(read_text(path) or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def write_json(path: str, value: dict) -> None:
    """Writes a JSON file whole, in a readable layout."""
    write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def remove(path: str) -> None:
    """Deletes a file if it exists."""
    with contextlib.suppress(FileNotFoundError):
        os.remove(path)


@contextlib.contextmanager
def file_lock(path: str, timeout: float = 10.0):
    """Holds <path>.lock, so parallel runs never write the same log at once.

    A lock older than the timeout belongs to a writer that died: the writes it
    guardrails take milliseconds.
    """
    lock = path + ".lock"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):
            # Windows refuses to look at a file that is just being deleted.
            with contextlib.suppress(FileNotFoundError, PermissionError):
                if time.time() - os.path.getmtime(lock) > timeout:
                    os.remove(lock)
            time.sleep(0.02)
    try:
        yield
    finally:
        remove(lock)


class GitError(Exception):
    """A git command failed."""


def git(root: str, *arguments: str) -> str:
    """Runs git and returns its output. Raises GitError when it fails."""
    result = subprocess.run(
        ["git", "-C", root, *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise GitError(f"git {' '.join(arguments)} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout


def git_ok(root: str, *arguments: str) -> bool:
    """True when the git command succeeds."""
    try:
        git(root, *arguments)
    except GitError:
        return False
    return True


def current_branch(root: str) -> str:
    """The checked-out branch, or "" on a detached HEAD."""
    return git(root, "branch", "--show-current").strip()


def head(root: str) -> str:
    """The checked-out commit."""
    return git(root, "rev-parse", "HEAD").strip()


def changed_paths(root: str) -> list[str]:
    """Every path the working tree changes against HEAD, tracked or new."""
    entries = git(root, "status", "--porcelain", "--untracked-files=all", "--no-renames", "-z").split("\0")
    return [entry[3:] for entry in entries if len(entry) > 3]


def changed_files(root: str, base: str, head: str = "HEAD") -> list[str]:
    """Every file the commits since a branch changed."""
    return [
        path for path in git(root, "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}").split("\0") if path
    ]


def added_limitations(root: str, base: str, folder: str) -> list[str]:
    """Every line under Limitations that the documents gained since a commit, with its document.

    A run that meets a fault it does not want to fix writes it down as a limitation. These
    lines go to the reviewers by name, so none is read past.
    """
    found = []
    for path in git(root, "diff", "--name-only", f"{base}...HEAD", "--", folder).split("\n"):
        text = read_text(os.path.join(root, path)) if path else ""
        section = re.search(r"^## Limitations[^\n]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
        lines = [line.strip() for line in section.group(1).split("\n")] if section else []
        before = git(root, "show", f"{base}:{path}") if git_ok(root, "cat-file", "-e", f"{base}:{path}") else ""
        found += [f"{path}: {line[2:]}" for line in lines if line.startswith("- ") and line not in before]
    return [line for line in found if not line.endswith(": None.")]


def work_fingerprint(root: str) -> str:
    """A hash of the commit and of every changed file, so an edit or a commit by a run shows."""
    digest = hashlib.sha256(head(root).encode())
    for path in sorted(changed_paths(root)):
        digest.update(path.encode())
        full = os.path.join(root, path)
        if os.path.isfile(full):
            with open(full, "rb") as handle:
                digest.update(hashlib.sha256(handle.read()).digest())
    return digest.hexdigest()


def workflow_files() -> dict[str, str]:
    """A hash of every workflow file a project uses, read where it really is."""
    hashes = {}
    for folder in LINKED_SOURCES:
        for current, folders, names in os.walk(os.path.join(REPOSITORY, folder)):
            folders[:] = [name for name in folders if name != "__pycache__"]
            for name in names:
                path = os.path.join(current, name)
                with open(path, "rb") as handle:
                    digest = hashlib.sha256(handle.read()).hexdigest()
                hashes[os.path.relpath(path, REPOSITORY).replace("\\", "/")] = digest
    return hashes


def changed_workflow_files(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """The workflow files added, removed or edited between two workflow_files() results."""
    return sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
