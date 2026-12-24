"""Links the workflow into a project, so one checkout serves every branch of it.

The project gets .claude/workflow and one link for each skill, beside the
skills it has of its own. On Windows they are directory junctions, which need
no administrator rights; elsewhere symbolic links. A folder that is not a link
is never touched.
"""

import os
import subprocess

from workflow import PACKAGE, REPOSITORY
from workflow.core.files import git, git_ok
from workflow.core.paths import SKILLS

PACKAGE_LINK = ".claude/workflow"


class Refused(Exception):
    """Linking would lose or leak something."""


def wanted() -> dict[str, str]:
    """Every link a project needs, and the folder behind it."""
    source = os.path.join(REPOSITORY, "skills")
    skills = {f"{SKILLS}/{name}": os.path.join(source, name) for name in sorted(os.listdir(source))}
    return {PACKAGE_LINK: PACKAGE, **skills}


def is_link(path: str) -> bool:
    """True for a symbolic link or a Windows junction."""
    if os.path.islink(path):
        return True
    try:
        return os.name == "nt" and bool(os.lstat(path).st_reparse_tag)
    except (OSError, AttributeError):
        return False


def remove_link(path: str) -> None:
    """Removes the link itself, never what it points to."""
    if not is_link(path):
        raise Refused(f"{path} is not a link. It is left alone.")
    if os.name == "nt":
        os.rmdir(path)
    else:
        os.remove(path)


def make_link(path: str, target: str) -> None:
    """Makes a folder link."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.name != "nt":
        os.symlink(target, path, target_is_directory=True)
        return
    # mklink reads a forward slash as a switch.
    command = ["cmd", "/c", "mklink", "/J", os.path.normpath(path), os.path.normpath(target)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise Refused(f"{path} could not be linked: {(result.stderr or result.stdout).strip()}")


def leads_to(path: str, target: str) -> bool:
    """True when the path is a link to the target."""
    return is_link(path) and os.path.normcase(os.path.realpath(path)) == os.path.normcase(os.path.realpath(target))


def stale(root: str) -> list[str]:
    """Links into this repository that are no longer wanted, such as a skill that was renamed."""
    folder, names = os.path.join(root, SKILLS), wanted()
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) and not is_link(folder) else []:
        path = os.path.join(folder, name)
        inside = os.path.normcase(os.path.realpath(path)).startswith(os.path.normcase(os.path.realpath(REPOSITORY)))
        if is_link(path) and f"{SKILLS}/{name}" not in names and (inside or not os.path.exists(path)):
            found.append(f"{SKILLS}/{name}")
    return found


def problem(root: str) -> str:
    """Why the links cannot be made safely, or "".

    A branch that still tracks one of these folders is refused: checking it out
    would write its old files through the links into this repository.
    """
    paths = list(wanted())
    if git_ok(root, "rev-parse", "--verify", "--quiet", "HEAD"):
        branches = git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
        tracking = [name for name in branches if git(root, "ls-tree", "-r", "--name-only", name, "--", *paths).strip()]
        if tracking:
            return (
                f"git tracks files where a link must go, on: {', '.join(tracking)}. Checking one of these branches out "
                "would write them into the workflow's own repository. Remove the files from git on every branch first."
            )
    if is_link(os.path.join(root, SKILLS)):
        return f"{SKILLS} is itself a link. Remove it first: each skill gets a link of its own."
    for path, target in wanted().items():
        full = os.path.join(root, path)
        if os.path.lexists(full) and not is_link(full):
            return f"{path} exists and is not a link. Rename it, or move it away."
        if is_link(full) and not leads_to(full, target) and os.path.exists(full):
            return f"{path} is a link to {os.path.realpath(full)}. Remove it first."
    return ""
