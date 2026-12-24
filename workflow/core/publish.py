"""Makes the merges and pushes the workflow defines, and refuses any other.

The project's permissions ask before a direct `git merge`, `git tag`, or `git push`. This
command is allowed instead, because it, not the permission, decides what may happen:

    merge <source> [--no-ff] [--message <m>]    into the current branch:
        feature-*      -> milestone-*   (close-feature)
        milestone-*  -> main          (the release)
        main         -> milestone-*   milestone-* -> feature-*   (bringing a change down)
    push <branch> [--set-upstream]      main or a milestone branch; a feature
                                        branch only once, with --set-upstream
    tag <vX.Y.Z> --message <m>          on the main branch, when the committed
                                        version is X.Y.Z
    push-tag <vX.Y.Z>                   an annotated tag that exists locally
    delete-remote <branch>              a feature or milestone branch, once merged

main is the branch the settings call main_branch. It never forces, never moves
a tag, and never skips a hook.
"""

import argparse
import re
import subprocess

from workflow.core import project, settings

MILESTONE = r"milestone-\d+-[a-z0-9-]+"
FEATURE = r"feature-\d+-[a-z0-9-]+"


class Refused(Exception):
    """Not something the workflow does."""


def kind(branch: str, main: str) -> str:
    """main, milestone, feature, or ""."""
    if branch == main:
        return "main"
    return "milestone" if re.fullmatch(MILESTONE, branch) else "feature" if re.fullmatch(FEATURE, branch) else ""


MERGES = {("feature", "milestone"), ("milestone", "main"), ("main", "milestone"), ("milestone", "feature")}


def output(root: str, *arguments: str) -> str:
    """git's output, or "" when the command fails."""
    result = subprocess.run(
        ["git", "-C", root, *arguments], capture_output=True, text=True, encoding="utf-8", check=False
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def is_merged(root: str, branch: str) -> bool:
    """True when the branch, here or on the remote, is in the current branch."""
    return any(
        subprocess.run(
            ["git", "-C", root, "merge-base", "--is-ancestor", ref, "HEAD"], capture_output=True, check=False
        ).returncode
        == 0
        for ref in (f"origin/{branch}", branch)
    )


def plan(root: str, options: argparse.Namespace, current: str, main: str = "main") -> list[str]:
    """The git command for the operation. Raises Refused when the workflow has no such one."""
    name = options.name
    if options.operation in ("merge", "delete-remote") and not current:
        raise Refused("HEAD is detached: check out a branch first.")
    if options.operation == "merge":
        if (kind(name, main), kind(current, main)) not in MERGES:
            raise Refused(f"merging {name} into {current} is not a merge the workflow defines.")
        message = ["-m", options.message] if options.message else []
        return ["merge", *(["--no-ff"] if options.no_ff else []), *message, name]
    if options.operation == "push":
        if kind(name, main) not in ("main", "milestone") and not (
            kind(name, main) == "feature" and options.set_upstream
        ):
            raise Refused(
                f"pushing {name} is not a push the workflow defines "
                "(a feature branch is pushed only once, at creation, with --set-upstream)."
            )
        return ["push", *(["-u"] if options.set_upstream else []), "origin", name]
    if options.operation == "tag":
        version = project.load(root).version_on(root, "HEAD")
        if current != main or name != f"v{version}":
            raise Refused(f"{name} is made on {main}, when its version is {name[1:]}. This is {current}, at {version}.")
        return ["tag", "-a", name, "-m", options.message or name]
    if options.operation == "push-tag":
        if not re.fullmatch(r"v\d+\.\d+\.\d+", name):
            raise Refused(f"{name} is not a release tag (vX.Y.Z).")
        if output(root, "cat-file", "-t", name) != "tag":
            raise Refused(f"{name} is not an annotated tag that exists locally.")
        return ["push", "origin", name]
    if kind(name, main) not in ("feature", "milestone"):
        raise Refused(f"{name} is not a feature or milestone branch.")
    if not is_merged(root, name):
        raise Refused(f"{name} is not merged into {current}; it is not deleted.")
    return ["push", "origin", "--delete", name]


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """The command's arguments."""
    parser.add_argument("operation", choices=("merge", "push", "tag", "push-tag", "delete-remote"))
    parser.add_argument("name", help="the branch or the tag")
    parser.add_argument("--no-ff", action="store_true")
    parser.add_argument("--message", default="")
    parser.add_argument("--set-upstream", action="store_true")


def run(root: str, options: argparse.Namespace) -> int:
    """Does the operation, or says why it is refused."""
    try:
        main = settings.load(root).get("main_branch")
        command = plan(root, options, output(root, "branch", "--show-current"), main)
    except (Refused, settings.SettingsError, project.ConfigError) as error:
        print(f"Refused: {error}")
        return 1
    if subprocess.run(["git", "-C", root, *command], check=False).returncode:
        print(f"Failed: git {' '.join(command)}")
        return 1
    return 0
