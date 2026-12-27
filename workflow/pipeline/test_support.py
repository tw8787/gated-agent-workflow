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
from workflow.pipeline.task_check import parts_of, parts_using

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


def test_texts(root: str, adapter: BaseAdapter) -> dict[str, str]:
    """Every test file of the project, also one not committed yet, with its text."""
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    paths = sorted({path for path in listed if path and adapter.is_test_file(path)})
    return {path: read_text(os.path.join(root, path)) for path in paths if os.path.isfile(os.path.join(root, path))}


def used_elsewhere(adapter: BaseAdapter, path: str, text: str, name: str, texts: dict[str, str]) -> list[str]:
    """The other test files that use a helper or a value of this one.

    Followed through the helpers around it, and through other files of helpers. A
    file counts only when it names the file it uses something of.
    """
    found, look = {}, [(path, parts_using(adapter, text, name) or {name})]
    while look:
        source, names = look.pop(0)
        stem = _plain(os.path.basename(source).split(".")[0])
        for other, body in texts.items():
            if other in (path, source) or stem not in _plain(body):
                continue
            functions = adapter.functions(body) or {}
            parts = parts_of(adapter, body, functions) if functions else {}
            # A file with a part of the same name means its own, unless it says whose.
            used = re.compile(
                "|".join(rf"{'[.]' if one in parts else ''}\b{re.escape(one)}\b" for one in sorted(names))
            )
            if not used.search(body):
                continue
            before = found.setdefault(other, set())
            direct = [part for part, one in parts.items() if used.search(one)]
            new = {part for one in direct for part in parts_using(adapter, body, one)} - before
            before |= new
            if new and not any(map(adapter.is_test, functions)):  # what a file with tests holds is its own
                look.append((other, new))
    return sorted(found)


def changes(root: str, adapter: BaseAdapter, base: str, head: str = "HEAD") -> list[str]:
    """One line for each change since a branch that can weaken a test nobody changed."""
    start = git(root, "merge-base", base, head).strip()
    paths = [path for path in changed_files(root, base, head) if adapter.is_test_file(path)]
    if not paths:
        return []
    texts = test_texts(root, adapter)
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
        for name in names:
            users = used_elsewhere(adapter, path, before, name, texts)
            if users:
                more = f", and {len(users) - 3} more" if len(users) > 3 else ""
                found.append(f"{path}: {name}, used in {', '.join(users[:3])}{more}")
        found += [f"{path}: replaced `{one}`" for one in _replaced(adapter, before, after)]
    return found[:MOST] + ([f"and {len(found) - MOST} more, in the same diff"] if len(found) > MOST else [])
