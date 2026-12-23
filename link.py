"""Links this workflow into a project, so one checkout serves every branch of it.

    python link.py <project>            make or repair the links
    python link.py <project> --remove   take them out again

Links .claude/skills, .claude/hooks, .claude/workflow and scripts. On Windows
they are directory junctions, which need no administrator rights; elsewhere
symbolic links. A folder that is not already a link is never touched: move its
content out of the way first.

Move every branch over before linking: a project is refused while any local
branch still tracks one of these folders, because checking that branch out
would write its old files through the links into this repository. The same goes
for an old tag or commit, which this cannot check: look at those in a separate
clone, or --remove the links first.
"""

import argparse
import os
import subprocess
import sys

REPOSITORY = os.path.dirname(os.path.abspath(__file__))
LINKS = {
    ".claude/skills": "skills",
    ".claude/hooks": "hooks",
    ".claude/workflow": "workflow",
    "scripts": "scripts",
}


class Refused(Exception):
    """Linking would lose or leak something."""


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
        raise Refused(f"{path} is not a link; it is left alone.")
    if os.name == "nt":
        os.rmdir(path)
    else:
        os.remove(path)


def make_link(path: str, target: str) -> None:
    """Makes a folder link."""
    if os.name == "nt":
        # mklink reads a forward slash as a switch.
        command = ["cmd", "/c", "mklink", "/J", os.path.normpath(path), os.path.normpath(target)]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode:
            raise Refused(f"{path} could not be linked: {(result.stderr or result.stdout).strip()}")
    else:
        os.symlink(target, path, target_is_directory=True)


def git(project: str, *arguments: str) -> subprocess.CompletedProcess:
    """Runs git in the project."""
    return subprocess.run(["git", "-C", project, *arguments], capture_output=True, text=True, check=False)


def tracking_branches(project: str) -> list[str]:
    """The local branches that hold files in a linked folder."""
    branches = git(project, "for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.split()
    return [
        name for name in branches if git(project, "ls-tree", "-r", "--name-only", name, "--", *LINKS).stdout.strip()
    ]


def check(project: str) -> None:
    """Raises Refused unless every link can be made safely, before any is."""
    if git(project, "rev-parse", "--is-inside-work-tree").returncode:
        raise Refused(f"{project} is not a git repository.")
    branches = tracking_branches(project)
    if branches:
        raise Refused(
            f"these branches still track the workflow's folders: {', '.join(branches)}. Checking one out would write "
            "its old files into this repository. Remove the folders from git on every branch first."
        )
    for folder in LINKS:
        path = os.path.join(project, folder)
        if git(project, "ls-files", "--", folder).stdout.strip():
            raise Refused(
                f"git still tracks {folder}. Run `git rm -r --cached {folder}`, move the folder away, and commit."
            )
        if os.path.lexists(path) and not is_link(path):
            raise Refused(f"{folder} exists and is not a link. Move it out of the way first.")
        if git(project, "check-ignore", "-q", "--", folder).returncode:
            lines = "\n".join(f"/{name}" for name in LINKS)
            raise Refused(
                f"git does not ignore {folder}. Add these lines to .gitignore (no slash at the end):\n{lines}"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--remove", action="store_true")
    options = parser.parse_args()
    project = os.path.abspath(options.project)
    try:
        if not options.remove:
            check(project)
        for folder, source in LINKS.items():
            path = os.path.join(project, folder)
            if os.path.lexists(path):
                remove_link(path)
            if not options.remove:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                make_link(path, os.path.join(REPOSITORY, source))
                print(f"{folder} -> {os.path.join(REPOSITORY, source)}")
    except Refused as error:
        print(f"link refused: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
