"""Holds the loops to tests/golden/: what the PowerShell scripts they replaced did.

Every scenario runs the real scripts in a throwaway repository, with fakes only
for Claude, the test engine, and the linters.

One recording was corrected by hand: in chain-stops-at-the-spec-gate, two
PowerShell critics wrote runs.csv at once and left a second header row in it.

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

GOLDEN = os.path.join(harness.TESTS_DIR, "golden")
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
                with open(os.path.join(GOLDEN, f"{name}.json"), encoding="utf-8") as handle:
                    expected = json.load(handle)
                self.assertEqual(expected, outcome, f"\n{printed[-1500:]}")

    def test_every_golden_file_has_a_scenario(self):
        self.assertEqual({name + ".json" for name in scenarios.SCENARIOS}, set(os.listdir(GOLDEN)))


if __name__ == "__main__":
    ONLY = sys.argv[1:]
    unittest.main(argv=sys.argv[:1])
