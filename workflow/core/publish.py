"""Makes the merges and pushes the workflow defines, and refuses any other.

The project settings ask before a direct `git merge` or `git push`. This script
is allowed instead, because it, not the permission, decides what may happen:

    merge <source> [--no-ff] [--message <m>]    into the current branch:
        feature-*      -> milestone-*   (finish-feature)
        milestone-*  -> main          (the release)
        main         -> milestone-*   milestone-* -> feature-*   (bringing a change down)
    push <branch> [--set-upstream]      main or a milestone branch; a feature
                                        branch only once, with --set-upstream
    push-tag <vX.Y.Z>                   an annotated tag that exists locally
    delete-remote <branch>              a feature or milestone branch, once merged

It never forces, never moves a tag, and never skips a hook.

    python scripts/git_publish.py merge feature-09-interface
"""

import argparse
import re
import subprocess
import sys

MILESTONE = r"milestone-\d+-[a-z0-9-]+"
FEATURE = r"feature-\d+-[a-z0-9-]+"


class Refused(Exception):
    """Not something the workflow does."""


def kind(branch: str) -> str:
    """main, milestone, feature, or ""."""
    if branch == "main":
        return "main"
    return "milestone" if re.fullmatch(MILESTONE, branch) else "feature" if re.fullmatch(FEATURE, branch) else ""


MERGES = {("feature", "milestone"), ("milestone", "main"), ("main", "milestone"), ("milestone", "feature")}


def output(*arguments: str) -> str:
    """git's output, or "" when the command fails."""
    result = subprocess.run(["git", *arguments], capture_output=True, text=True, encoding="utf-8", check=False)
    return result.stdout.strip() if result.returncode == 0 else ""


def is_merged(branch: str) -> bool:
    """True when the branch, here or on the remote, is in the current branch."""
    return any(
        subprocess.run(["git", "merge-base", "--is-ancestor", ref, "HEAD"], capture_output=True, check=False).returncode
        == 0
        for ref in (f"origin/{branch}", branch)
    )


def plan(options: argparse.Namespace, current: str) -> list[str]:
    """The git command for the operation. Raises Refused when the workflow has no such one."""
    name = options.name
    if options.operation in ("merge", "delete-remote") and not current:
        raise Refused("HEAD is detached: check out a branch first.")
    if options.operation == "merge":
        if (kind(name), kind(current)) not in MERGES:
            raise Refused(f"merging {name} into {current} is not a merge the workflow defines.")
        message = ["-m", options.message] if options.message else []
        return ["merge", *(["--no-ff"] if options.no_ff else []), *message, name]
    if options.operation == "push":
        if kind(name) not in ("main", "milestone") and not (kind(name) == "feature" and options.set_upstream):
            raise Refused(
                f"pushing {name} is not a push the workflow defines "
                "(a feature branch is pushed only once, at creation, with --set-upstream)."
            )
        return ["push", *(["-u"] if options.set_upstream else []), "origin", name]
    if options.operation == "push-tag":
        if not re.fullmatch(r"v\d+\.\d+\.\d+", name):
            raise Refused(f"{name} is not a release tag (vX.Y.Z).")
        if output("cat-file", "-t", name) != "tag":
            raise Refused(f"{name} is not an annotated tag that exists locally.")
        return ["push", "origin", name]
    if kind(name) not in ("feature", "milestone"):
        raise Refused(f"{name} is not a feature or milestone branch.")
    if not is_merged(name):
        raise Refused(f"{name} is not merged into {current}; it is not deleted.")
    return ["push", "origin", "--delete", name]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("operation", choices=("merge", "push", "push-tag", "delete-remote"))
    parser.add_argument("name")
    parser.add_argument("--no-ff", action="store_true")
    parser.add_argument("--message", default="")
    parser.add_argument("--set-upstream", action="store_true")
    options = parser.parse_args()
    try:
        command = plan(options, output("branch", "--show-current"))
    except Refused as error:
        print(f"git-publish refused: {error}")
        return 1
    if subprocess.run(["git", *command], check=False).returncode:
        print(f"git-publish: git {' '.join(command)} failed.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
