"""Which tests pass at the last commit, so that a task cannot switch one off unseen.

.workflow/passing-tests.json names the commit it belongs to. After a task it comes
from the task's own check. Only after a commit the pipeline did not make does the
suite run for it.
"""

import os
import re

from workflow import SCHEMA_VERSION
from workflow.adapters.base import BaseAdapter, SuiteResult
from workflow.core.files import changed_paths, head, read_json, write_json
from workflow.core.paths import PASSING_TESTS
from workflow.pipeline import clean_copy
from workflow.reporting import suites
from workflow.reporting.console import say


def family(test: str) -> str:
    """The test without the row of the table it ran for."""
    return re.sub(r"\[.*\]$", "", test, flags=re.DOTALL)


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
    partial = bool(changed_paths(root))

    def run(path: str = "") -> SuiteResult:
        return suites.run(root, adapter, "before_work", "before", path)

    suite = clean_copy.run_suite(root, adapter, "before", run) if partial else run()
    if suite.problem:
        say(f"Before the work, not every test passed: {suite.problem}")
    if suite.tests:  # a suite that could not run says nothing, so it is tried again
        save(root, suite.passed)
    return suite.passed
