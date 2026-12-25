"""What tests share across files: named to the reviewers of the build when a feature changes it.

The check of a task compares one test file at a time (task_check.py). A helper
in another file, or a name that now comes from somewhere else, can weaken a
test that is itself unchanged. Honest work changes both all the time, so
nothing is refused here. It is only pointed out.
"""

import os
import re

from workflow.adapters.base import DEFINITION, BaseAdapter
from workflow.core.files import changed_files, git, git_ok, read_text

MOST = 30
COMMENT = ("#", "//", "/*", "*", "--")


def _plain(text: str) -> str:
    """The text as names are compared: RoomHelpers and room_helpers are the same."""
    return text.lower().replace("_", "").replace("-", "")


def _statements(text: str, functions: dict[str, str]) -> list[str]:
    """What stands at the left margin beside the functions and the values, such as an import, each with its lines."""
    inside = {line for body in functions.values() for line in body.split("\n")}
    found = []
    for line in text.replace("\r", "").split("\n"):
        if found and re.match(r"\s+\S|[)\]}]", line):
            found[-1] += f"\n{line}"
        elif line.strip():
            found.append(line)
    return [
        one for one in found
        if one.split("\n")[0] not in inside and not DEFINITION.match(one) and not one.startswith(COMMENT)
    ]  # fmt: skip


def _words(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z_]\w*", text))


def _replaced(adapter: BaseAdapter, before: str, after: str) -> list[str]:
    """The lines that gave an unchanged test a name, and no longer stand there."""
    old, new = adapter.functions(before), adapter.functions(after)
    unchanged = {word for name, body in old.items() if new.get(name) == body for word in _words(body)}
    now = [_words(one) for one in _statements(after, new)]
    gone = [one for one in _statements(before, old) if not any(_words(one) <= words for words in now)]
    return [" ".join(one.split()) for one in gone if _words(one) & unchanged]


def changes(root: str, adapter: BaseAdapter, base: str, head: str = "HEAD") -> list[str]:
    """One line for each change since a branch that can weaken a test nobody changed."""
    start = git(root, "merge-base", base, head).strip()
    paths = [path for path in changed_files(root, base, head) if adapter.is_test_file(path)]
    if not paths:
        return []
    tests = [path for path in git(root, "ls-files", "-z").split("\0") if path and adapter.is_test_file(path)]
    texts = {path: read_text(os.path.join(root, path)) for path in tests}
    found = []
    for path in paths:
        if not git_ok(root, "cat-file", "-e", f"{head}:{path}"):
            continue  # deleted: what used it fails
        after = git(root, "show", f"{head}:{path}")
        new = adapter.functions(after)
        if new is None:
            continue  # protected whole
        if not git_ok(root, "cat-file", "-e", f"{start}:{path}"):
            if not any(map(adapter.is_test, new)):
                found.append(f"{path}: new, and holds no test")
            continue
        before = git(root, "show", f"{start}:{path}")
        old = adapter.functions(before)
        values, values_after = adapter.definitions(before), adapter.definitions(after)
        names = [name for name, body in old.items() if not adapter.is_test(name) and new.get(name) != body]
        names += [name for name, one in values.items() if values_after.get(name) != one]
        stem = _plain(os.path.basename(path).split(".")[0])
        near = {other: text for other, text in texts.items() if other != path and stem in _plain(text)}
        for name in names:
            users = [other for other, text in near.items() if re.search(rf"\b{re.escape(name)}\b", text)]
            if users:
                more = f", and {len(users) - 3} more" if len(users) > 3 else ""
                found.append(f"{path}: {name}, used in {', '.join(users[:3])}{more}")
        found += [f"{path}: replaced `{one}`" for one in _replaced(adapter, before, after)]
    return found[:MOST] + ([f"and {len(found) - MOST} more, in the same diff"] if len(found) > MOST else [])
