"""The loop's own check of a finished task, and the commits it makes.

A run says what it did; nothing here takes its word for it. Every function
returns the reason a task fails, or "".
"""

import json
import os
import re

import project
from adapters.base import BaseAdapter
from files import GitError, changed_paths, current_branch, git, head, read_text, remove, write_text
from task_list import Task

COMMIT_PLAN = ".workflow/commit-plan.json"
# The hook blocks these during the run, by matching text; this checks the diff.
PROTECTED = re.compile(r"\.workflow/state\.md$|scripts/|\.claude/|CLAUDE\.md$|workflow\.json$")
SUBJECT = re.compile(r"(feat|fix|test|docs|refactor|chore)\([a-z0-9-]+\): \S.*")
# A run that commits hides its changes from every check below: they compare with HEAD.
COMMITTED = "the run changed the commit history itself; only the loop commits, after its checks. Read git log first"
CODE_TYPES = ("feat", "fix", "test", "refactor")


class PlanError(Exception):
    """The commit plan does not match the work."""


def protected_test_changes(root: str, adapter: BaseAdapter, task: Task, changed: list[str]) -> list[str]:
    """The existing tests a task changed that its Tests line does not list.

    Compares each function and class with its version at HEAD. A changed helper
    or stub class counts when a test the task does not list uses it.
    """
    listed = set(re.findall(r"\btest_\w+|\w*[Tt]est\w*", task.tests))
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
                problems.append(f"{path} (not on the task)")
            continue
        after = adapter.functions(after_text)
        for name, body in before.items():
            if after.get(name) == body:
                continue
            if name.lower().startswith("test"):
                if name not in listed:
                    problems.append(f"{path}: {name} (not on the task)")
                continue
            use = rf"\b{name}\b" if body.startswith("class") else rf"\b{name}\("
            callers = [
                test for test, text in before.items()
                if test.lower().startswith("test") and test not in listed and re.search(use, text)
            ]  # fmt: skip
            if callers:
                problems.append(f"{path}: helper {name}, used by unlisted {', '.join(callers)}")
    return problems


def read_commit_plan(root: str, adapter: BaseAdapter, changed: list[str]) -> list[dict]:
    """Reads the run's commit plan and holds it to the diff. Raises PlanError.

    Every changed path is in exactly one commit, and Documentation is never in
    a commit with code. A generated sidecar the plan forgot joins the commit of
    its source file.
    """
    text = read_text(os.path.join(root, COMMIT_PLAN))
    if not text:
        raise PlanError(f"The run wrote no {COMMIT_PLAN}.")
    try:
        commits = [
            {"message": str(commit["message"]).strip(), "files": [str(f).replace("\\", "/") for f in commit["files"]]}
            for commit in json.loads(text)["commits"]
        ]
    except (ValueError, KeyError, TypeError) as error:
        raise PlanError(f"{COMMIT_PLAN} is not valid: {error}") from error
    if not commits:
        raise PlanError("The commit plan has no commits.")
    owner = {}
    for commit in commits:
        subject = commit["message"].split("\n")[0]
        if not SUBJECT.fullmatch(subject):
            raise PlanError(f"Commit subject '{subject}' is not <type>(<system>): <summary> with an allowed type.")
        kind = subject.split("(")[0]
        for path in commit["files"]:
            if path in owner:
                raise PlanError(f"{path} is in more than one commit.")
            owner[path] = commit
            is_docs = path.startswith("docs/")
            if kind == "docs" and not is_docs:
                raise PlanError(f"Docs commit '{subject}' includes {path}, which is not Documentation.")
            if kind in CODE_TYPES and is_docs:
                raise PlanError(f"Code commit '{subject}' includes Documentation {path}; docs commits are separate.")
    for path in changed:
        source = adapter.sidecar_source(path)
        if path not in owner and source in owner:
            owner[source]["files"].append(path)
            owner[path] = owner[source]
    missing = [path for path in changed if path not in owner]
    extra = [path for path in owner if path not in changed]
    if missing:
        raise PlanError(f"The commit plan leaves out changed files: {', '.join(missing)}.")
    if extra:
        raise PlanError(f"The commit plan names files that did not change: {', '.join(extra)}.")
    return commits


def make_commits(root: str, commits: list[dict]) -> None:
    """Makes the plan's commits in order, with the local hooks running.

    The index is emptied first: a run may have staged something (`git rm`
    does), which would otherwise land in the first commit whatever it is.
    """
    message = os.path.join(root, ".workflow", "commit-message.txt")
    git(root, "reset", "--quiet")
    for commit in commits:
        git(root, "add", "--all", "--", *commit["files"])
        write_text(message, commit["message"])
        git(root, "commit", "--quiet", "--file", message)
    remove(message)
    remove(os.path.join(root, COMMIT_PLAN))


def check_done(root: str, adapter: BaseAdapter, task: Task, branch: str, start: str) -> tuple[str, list[dict], int]:
    """Checks a task reported done. Returns the reason it fails, its commits, and the test count."""

    def fail(reason: str) -> tuple[str, list[dict], int]:
        return reason, [], 0

    actual = current_branch(root)
    if actual != branch:
        return fail(f"the run left the feature branch: on {actual}, expected {branch}")
    if head(root) != start:
        return fail(COMMITTED)
    changed = changed_paths(root)
    if not changed:
        return fail("the run reported done but changed nothing")
    listed = project.load(root).protected
    protected = [
        path
        for path in changed
        if PROTECTED.match(path) or any((path + "/").lower().startswith(name.lower() + "/") for name in listed)
    ]
    if protected:
        return fail(f"the run changed protected paths: {', '.join(protected)}")
    tests = protected_test_changes(root, adapter, task, changed)
    if tests:
        return fail(f"the run changed tests the task does not list: {'; '.join(tests)}")
    lint = adapter.lint(changed)
    if lint:
        return fail(f"lint or format is not clean:\n{lint}")
    suite = adapter.run_suite(root, "loop-suite")
    if suite.problem:
        return fail(f"the full suite is not green: {suite.problem}")
    try:
        return "", read_commit_plan(root, adapter, changed), suite.tests
    except PlanError as error:
        return fail(f"the commit plan is wrong: {error}")


def check_already_done(root: str, adapter: BaseAdapter, branch: str, resumed: bool, start: str) -> tuple[str, int]:
    """Checks a task reported already done. Returns the reason it fails and the test count.

    Only a resumed task or a feedback pass may close with no commit: a first
    pass with nothing to build means the task list is wrong.
    """
    if not resumed:
        return "a first pass with nothing to commit; the task may not belong in the task list", 0
    actual = current_branch(root)
    if actual != branch:
        return f"the run left the feature branch: on {actual}, expected {branch}", 0
    if head(root) != start:
        return COMMITTED, 0
    changed = changed_paths(root)
    if changed:
        return f"the run said nothing is left to commit, but the working tree changed: {', '.join(changed)}", 0
    if os.path.exists(os.path.join(root, COMMIT_PLAN)):
        return f"the run said nothing is left to commit, but wrote {COMMIT_PLAN}", 0
    suite = adapter.run_suite(root, "loop-suite")
    if suite.problem:
        return f"the full suite is not green: {suite.problem}", 0
    return "", suite.tests
