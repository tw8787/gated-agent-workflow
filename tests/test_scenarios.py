"""Holds the pipeline to tests/expected/: how each scenario must end.

Every scenario runs the real pipeline in a throwaway repository, with fakes
only for Claude, the test tool, and the linters. The first recordings came
from the scripts this package replaced, so a change of design could be held to
what the old design really did.

    python tests/test_scenarios.py [scenario ...]
"""

import json
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
import scenarios

EXPECTED = os.path.join(harness.TESTS_DIR, "expected")
ONLY = []


class Scenarios(unittest.TestCase):
    """One subtest per scenario, run in parallel."""

    maxDiff = None

    def test_every_scenario_ends_as_recorded(self):
        names = ONLY or list(scenarios.SCENARIOS)
        with ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as pool:
            results = list(pool.map(harness.run, names))
        for name, (outcome, printed) in zip(names, results):
            with self.subTest(name):
                with open(os.path.join(EXPECTED, f"{name}.json"), encoding="utf-8") as handle:
                    expected = json.load(handle)
                self.assertEqual(expected, outcome, f"\n{printed[-1500:]}")

    def test_every_expected_result_has_a_scenario(self):
        self.assertEqual({name + ".json" for name in scenarios.SCENARIOS}, set(os.listdir(EXPECTED)))


if __name__ == "__main__":
    ONLY = sys.argv[1:]
    unittest.main(argv=sys.argv[:1])
