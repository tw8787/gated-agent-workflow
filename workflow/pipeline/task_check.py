"""The loop's own check of a finished task, and the commits it makes.

A run says what it did; nothing here takes its word for it. Every function
says why a task fails, or "".
"""

import contextlib
import os
import re
from dataclasses import dataclass, field

from workflow.adapters.base import BaseAdapter, SuiteResult
from workflow.core import layout, project
from workflow.core.commit import Refused, check_subject
from workflow.core.files import GitError, changed_paths, current_branch, git, head, read_text, remove, write_text
from workflow.core.tasks import Task
from workflow.pipeline.passing import family
from workflow.reporting import suites

# The hook blocks these during the run, by matching text; this checks the diff.
PROTECTED = re.compile(r"\.workflow/state\.json$|\.claude/|CLAUDE\.md$|workflow\.json$")
# A run that commits hides its changes from every check below: they compare with HEAD.
COMMITTED = "the run changed the commit history itself; only the pipeline commits, after its checks. Read git log first"


class PlanError(Exception):
    """The commits do not match the work."""


@dataclass(frozen=True)
class Checked:
    """What the check found.

    problem is why the task is not done, or "", and code the same for a program. tests names the
    tests it is about, when it is about tests. repairable is False when another run must not
    try: the rules were broken, or the task list is wrong, and the user has to know. suite is
    the last run of the tests, when the check came that far.
    """

    problem: str = ""
    code: str = ""
    tests: tuple = ()
    repairable: bool = True
    commits: list[dict] = field(default_factory=list)
    suite: SuiteResult | None = None


def _users(parts: dict[str, str], functions: dict[str, str], name: str) -> set[str]:
    """The parts of a test file that use one of them, directly or through another."""

    def names(text: str, used: str) -> bool:
        body = functions.get(used)
        if body is None or re.search(r"^class\b", body, re.MULTILINE):
            return re.search(rf"\b{used}\b", text) is not None
        # A function is called, or handed over by its name in the first line of the one that needs it.
        first = next((line for line in text.split("\n") if not line.startswith("@")), "")
        return re.search(rf"\b{used}\(", text) is not None or re.search(rf"[(,]\s*{used}\b", first) is not None

    found, look = set(), [name]
    while look:
        used = look.pop()
        new = {other for other, text in parts.items() if other not in found and other != used and names(text, used)}
        found |= new
        look += new
    return found - {name}


@dataclass(frozen=True)
class Change:
    """A change to an existing test, or to what it uses, and the tests it touches."""

    text: str
    tests: tuple

    def __str__(self) -> str:
        return self.text


def parts_using(adapter: BaseAdapter, text: str, name: str) -> set[str] | None:
    """The parts of a test file that a change to one of them touches, with that part itself.

    None when the file has no part of that name, or cannot be split.
    """
    functions = adapter.functions(text)
    if functions is None:
        return None
    parts = parts_of(adapter, text, functions)
    return _users(parts, functions, name) | {name} if name in parts else None


def tests_using(adapter: BaseAdapter, text: str, name: str) -> list[str] | None:
    """The tests among those parts, in order. A test touches itself."""
    using = parts_using(adapter, text, name)
    if using is None:
        return None
    return [test for test in adapter.functions(text) if test in using and adapter.is_test(test)]


def parts_of(adapter: BaseAdapter, text: str, functions: dict[str, str]) -> dict[str, str]:
    """The functions of a test file, and the values defined outside them."""
    return {**{name: "\n".join(texts) for name, texts in adapter.definitions(text).items()}, **functions}


def _only_added(before: list[str], after: list[str]) -> bool:
    """True when a table over several lines keeps every line it had, in order."""
    if len(before) != len(after):
        return False
    for old, new in zip(before, after):
        rest = iter(new.split("\n"))
        if old != new and ("\n" not in old or not all(line in rest for line in old.split("\n"))):
            return False
    return True


def protected_test_changes(root: str, adapter: BaseAdapter, task: Task, changed: list[str]) -> list[Change]:
    """The existing tests a task changed that its Tests line does not list.

    Compares each function and class, and each value defined outside them, with
    its version at HEAD. A changed helper, stub class, or value counts when a
    test the task does not list uses it.
    """
    listed = set(re.findall(r"\w+", task.tests))
    problems = []
    for path in changed:
        if not adapter.is_test_file(path):
            continue
        try:
            before_text = git(root, "show", f"HEAD:{path}")
        except GitError:
            continue  # a new file: nothing to protect
        after_text = read_text(os.path.join(root, path))
        before = adapter.functions(before_text)
        if before is None:
            if path not in task.tests:
                problems.append(Change(f"{path} (not on the task)", (path,)))
            continue
        after = adapter.functions(after_text)
        values, values_after = adapter.definitions(before_text), adapter.definitions(after_text)

        def callers(name: str, text: str = before_text) -> tuple:
            return tuple(test for test in tests_using(adapter, text, name) or [] if test not in listed)

        for name, body in before.items():
            replaced = name in values_after and name not in values
            if after.get(name) == body and not replaced:
                continue
            if adapter.is_test(name):
                if name not in listed:
                    problems.append(Change(f"{path}: {name} (not on the task)", (name,)))
            elif used := callers(name):
                problems.append(Change(f"{path}: helper {name}, used by unlisted {', '.join(used)}", used))
        for name, texts in values.items():
            if not _only_added(texts, values_after.get(name, [])) and (used := callers(name)):
                problems.append(Change(f"{path}: value {name}, used by unlisted {', '.join(used)}", used))
    return problems


def lost_tests(
    root: str, adapter: BaseAdapter, task: Task, changed: list[str], passing: frozenset, suite: SuiteResult
) -> list[str]:
    """The tests that passed before the task and no longer run, unless the task lists them.

    A test can be switched off without a change to it: by a setting, a file every
    test loads, or a line elsewhere in its file. A test that runs once for each
    row of a table is lost when no row is left, or when a row that passed is skipped.
    """

    # Without the paths: a file named after a test would list the test.
    listed = set(re.findall(r"\w+", re.sub(r"[^\s`,;]*[/.][^\s`,;]*", " ", task.tests)))
    titles = set()
    for path in changed:  # a file that is protected whole and listed: the tests it named are the task's to change
        if path in task.tests and adapter.is_test_file(path):
            with contextlib.suppress(GitError):
                text = git(root, "show", f"HEAD:{path}")
                if adapter.functions(text) is None:
                    titles |= {found[1] for found in re.findall(r"([\"'`])(.+?)\1", text)}
    still = {family(test) for test in suite.passed}
    lost = []
    for test in sorted(passing):
        if test not in suite.skipped and family(test) in still:
            continue
        group, _, name = test.partition(" :: ")
        own = {re.split(r"[^\w]", name)[0], re.split(r"[^\w]", group)[-1]}
        if not own & listed and not any(title in name for title in titles):
            lost.append(test)
    return lost


def check_commits(adapter: BaseAdapter, planned: list[dict], changed: list[str], places: layout.Layout) -> list[dict]:
    """Holds the run's commits to the diff. Raises PlanError.

    Every changed path is in exactly one commit, and documentation is never in
    a commit with code. A generated sidecar the run forgot joins the commit of
    its source file.
    """
    commits = [
        {"message": commit["message"].strip(), "files": [path.replace("\\", "/") for path in commit["files"]]}
        for commit in planned
    ]
    if not commits:
        raise PlanError("The run named no commits.")
    owner = {}
    for commit in commits:
        try:
            check_subject(commit["message"].split("\n")[0], commit["files"], places)
        except Refused as error:
            raise PlanError(str(error)) from error
        for path in commit["files"]:
            if path in owner:
                raise PlanError(f"{path} is in more than one commit.")
            owner[path] = commit
    for path in changed:
        source = adapter.sidecar_source(path)
        if path not in owner and source in owner:
            owner[source]["files"].append(path)
            owner[path] = owner[source]
    missing = [path for path in changed if path not in owner]
    extra = [path for path in owner if path not in changed]
    if missing:
        raise PlanError(f"The commits leave out changed files: {', '.join(missing)}.")
    if extra:
        raise PlanError(f"The commits name files that did not change: {', '.join(extra)}.")
    return commits


def make_commits(root: str, commits: list[dict]) -> None:
    """Makes the commits in order, with the local hooks running.

    The index is emptied first: a run may have staged something (`git rm`
    does), which would otherwise land in the first commit whatever it is.
    """
    message = ".workflow/commit-message.txt"
    git(root, "reset", "--quiet")
    for commit in commits:
        git(root, "add", "--all", "--", *commit["files"])
        write_text(os.path.join(root, message), commit["message"])
        git(root, "commit", "--quiet", "--file", message)
    remove(os.path.join(root, message))


def check_done(
    root: str, adapter: BaseAdapter, task: Task, branch: str, start: str, planned: list[dict], passing: frozenset
) -> Checked:
    """Checks a task reported done. passing holds the tests that passed before the task."""
    actual = current_branch(root)
    if actual != branch:
        return Checked(
            f"the run left the feature branch: on {actual}, expected {branch}", "wrong_branch", repairable=False
        )
    if head(root) != start:
        return Checked(COMMITTED, "run_committed", repairable=False)
    changed = changed_paths(root)
    if not changed:
        return Checked("the run reported done but changed nothing", "nothing_changed")
    listed = (*project.load(root).protected, *project.load(root).judged_by)
    protected = [
        path
        for path in changed
        if PROTECTED.match(path)
        or project.is_tool_settings(path)
        or any((path + "/").lower().startswith(name.lower() + "/") for name in listed)
    ]
    if protected:
        return Checked(f"the run changed protected paths: {', '.join(protected)}", "protected_files", repairable=False)
    tests = protected_test_changes(root, adapter, task, changed)
    if tests:
        message = f"the run changed tests the task does not list: {'; '.join(map(str, tests))}"
        return Checked(message, "unlisted_tests", tuple(name for one in tests for name in one.tests))
    lint = adapter.lint(changed)
    if lint:
        return Checked(f"lint or format is not clean:\n{lint}", "lint")
    suite = suites.run(root, adapter, "task_check", "task-suite")
    if suite.problem:
        return Checked(f"the full suite is not green: {suite.problem}", "tests_failed", suite.failed, suite=suite)
    lost = lost_tests(root, adapter, task, changed, passing, suite)
    if lost:
        more = f", and {len(lost) - 10} more" if len(lost) > 10 else ""
        return Checked(
            f"tests that passed before no longer run, and the task does not list them: {'; '.join(lost[:10])}{more}",
            "tests_lost",
            tuple(lost),
        )
    try:
        return Checked(commits=check_commits(adapter, planned, changed, layout.load(root)), suite=suite)
    except PlanError as error:
        return Checked(f"its commits are wrong: {error}", "commit_plan")


def check_already_done(root: str, adapter: BaseAdapter, branch: str, resumed: bool, start: str) -> Checked:
    """Checks a task reported already done.

    Only a resumed task or a feedback pass may close with no commit: a first
    pass with nothing to build means the task list is wrong.
    """
    changed = changed_paths(root)
    if not resumed and not changed:
        return Checked(
            "a first pass with nothing to commit; the task may not belong in the task list",
            "nothing_to_build",
            repairable=False,
        )
    actual = current_branch(root)
    if actual != branch:
        return Checked(
            f"the run left the feature branch: on {actual}, expected {branch}", "wrong_branch", repairable=False
        )
    if head(root) != start:
        return Checked(COMMITTED, "run_committed", repairable=False)
    if changed:
        return Checked(
            f"the run said nothing is left to commit, but the working tree changed: {', '.join(changed)}",
            "uncommitted_work",
        )
    suite = suites.run(root, adapter, "task_check", "task-suite")
    if suite.problem:
        return Checked(f"the full suite is not green: {suite.problem}", "tests_failed", suite.failed, suite=suite)
    return Checked(suite=suite)
