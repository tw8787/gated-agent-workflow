"""Runs the full suite for the pipeline, and reports it: while it runs, and how it ended."""

import time
import uuid

from workflow.adapters.base import BaseAdapter, SuiteResult
from workflow.reporting import activity, events

MOST_NAMES = 20


def run(root: str, adapter: BaseAdapter, purpose: str, report: str, path: str = "", **options) -> SuiteResult:
    """The result of the suite. path is a copy to run it in, and options narrow or vary it, as the adapter has them."""
    key, clock = uuid.uuid4().hex[:12], time.monotonic()
    activity.begin(root, key, type="tests", step=purpose, doing="Running the full test suite")
    try:
        suite = adapter.run_suite(path or root, report, **options)
    finally:
        activity.end(root, key)
    ran = bool(suite.tests)
    events.emit(
        root,
        "tests.finished",
        {
            "purpose": purpose,
            "report": report,
            "passed": suite.tests - len(suite.failed) - len(suite.skipped) if ran else 0,
            "failed": len(suite.failed),
            "skipped": len(suite.skipped),
            "failing": list(suite.failed[:MOST_NAMES]),
            "problem": None if ran else suite.problem,
            "seconds": round(time.monotonic() - clock, 1),
        },
    )
    return suite
