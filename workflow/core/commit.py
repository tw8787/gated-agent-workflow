"""Makes one commit in the workflow's format, and refuses any other.

    <type>(<system>): <summary>

Documentation and code go in separate commits, code never goes straight onto
the main branch, and only the files named are committed. Local hooks run.
"""

import os
import re

from workflow.core import layout, settings
from workflow.core.files import GitError, current_branch, git

SUBJECT = re.compile(r"(feat|fix|test|docs|refactor|chore)\(([a-z0-9-]+)\)!?: \S.*")
CODE_TYPES = ("feat", "fix", "test", "refactor")
# A commit outlives the plan it came from, so its system is a part of the project.
TEMPORARY = re.compile(r"(task|feature|milestone)-?\d+|\d{4}-\d{2}-\d{2}")


class Refused(Exception):
    """The commit breaks a rule; the message says which."""


def check_subject(subject: str, files: list[str], places: layout.Layout) -> None:
    """Raises Refused unless the subject has the format and fits the files."""
    found = SUBJECT.fullmatch(subject)
    if not found:
        raise Refused(
            f"'{subject}' is not <type>(<system>): <summary>, with feat, fix, test, docs, refactor, or chore."
        )
    kind, system = found.groups()
    if TEMPORARY.fullmatch(system):
        raise Refused(f"'{system}' is temporary. Name the part of the project the commit changes.")
    for path in files:
        is_docs = places.is_document(path)
        is_readme = "/" not in path and path.endswith(".md")  # the README and its like go with either
        if kind == "docs" and not is_docs and not is_readme:
            raise Refused(f"The docs commit '{subject}' holds {path}, which is not documentation.")
        if kind in CODE_TYPES and is_docs:
            raise Refused(f"The code commit '{subject}' holds {path}. Documentation goes in its own commit.")


def commit(root: str, message: str, files: list[str], empty: bool = False) -> str:
    """Commits the files and returns the new commit. Raises Refused, committing nothing."""
    files = [path.replace("\\", "/") for path in files]
    subject = message.strip().split("\n")[0]
    check_subject(subject, files, layout.load(root))
    if not files and not empty:
        raise Refused("Name the files to commit.")
    if subject.split("(")[0] in CODE_TYPES and current_branch(root) == settings.load(root).get("main_branch"):
        raise Refused("Code is not committed straight onto the main branch.")
    staged = set(git(root, "diff", "--cached", "--name-only", "--no-renames").split("\n")) - {"", *files}
    if staged:
        raise Refused(f"Something else is staged: {', '.join(sorted(staged))}.")
    try:
        unchanged = [path for path in files if not git(root, "status", "--porcelain", "--", path).strip()]
        if unchanged:
            raise Refused(f"Nothing changed in {', '.join(unchanged)}.")
        # A file that is gone and already staged as gone, as after git mv, is unknown to git add.
        known = [
            path for path in files if os.path.exists(os.path.join(root, path)) or git(root, "ls-files", "--", path)
        ]
        if known:
            git(root, "add", "--all", "--", *known)
        git(root, "commit", "--quiet", *(["--allow-empty"] if empty else []), "-m", message.strip())
    except GitError as error:
        raise Refused(f"Git did not commit. A hook that refuses is never bypassed. {error}") from error
    return git(root, "log", "-1", "--format=%h %s").strip()
