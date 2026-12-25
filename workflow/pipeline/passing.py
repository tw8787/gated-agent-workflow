"""Which tests pass at the last commit, so that a task cannot switch one off unseen.

.workflow/passing-tests.json names the commit it belongs to. After a task it comes
from the task's own check. Only after a commit the pipeline did not make does the
suite run for it.
"""

import os

from workflow import SCHEMA_VERSION
from workflow.adapters.base import BaseAdapter
from workflow.core.files import changed_paths, head, read_json, write_json
from workflow.core.paths import PASSING_TESTS
from workflow.pipeline import clean_copy
from workflow.reporting import activity
from workflow.reporting.console import say


def save(root: str, passed: frozenset) -> None:
    """Records the tests that pass at the last commit."""
    found = {"schema": SCHEMA_VERSION, "commit": head(root), "passed": sorted(passed)}
    write_json(os.path.join(root, PASSING_TESTS), found)


def load(root: str, adapter: BaseAdapter) -> frozenset:
    """The tests that pass at the last commit. Runs the suite when that is not known.

    Partial work in the project is not the last commit, so then a clean copy is tested.
    """
    known = read_json(os.path.join(root, PASSING_TESTS))
    if known.get("commit") == head(root):
        return frozenset(known.get("passed", []))
    say("Running the full suite once, to know which tests pass before the work starts")
    activity.update(root, activity="Running the full suite before the first task", step="Running tests")
    if changed_paths(root):
        copy = clean_copy.folder(root, "passing-tests")
        try:
            problem = clean_copy.make(root, adapter, copy)
            suite = adapter.run_suite(copy, "before")
        finally:
            clean_copy.remove(copy)
    else:
        problem, suite = "", adapter.run_suite(root, "before")
    if problem or suite.problem:
        say(f"Before the work, not every test passed: {problem or suite.problem}")
    save(root, suite.passed)
    return suite.passed
