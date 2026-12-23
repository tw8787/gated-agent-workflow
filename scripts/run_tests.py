"""Runs the project's tests the way its adapter says, and prints what the report holds.

    python scripts/run_tests.py                          the full suite
    python scripts/run_tests.py tests/ui/test_bar.gd     only these files
    python scripts/run_tests.py --name test_bar_is_full  only this test
    python scripts/run_tests.py --prepare                only make generated files

The last line is "TESTS_RESULT: <green | red | setup-failure> tests=<n>". Exit
code 0 is green. The report decides, never the engine's own exit code.
"""

import argparse
import os
import sys

import project


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*")
    parser.add_argument("--name", default="", help="one test's name")
    parser.add_argument("--prepare", action="store_true", help="make the project's generated files, and run no test")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    try:
        adapter = project.load(options.root).adapter
        problem = adapter.missing()
    except project.ConfigError as error:
        problem = str(error)
    for path in options.files:
        if not os.path.isfile(os.path.join(options.root, path)):
            problem = problem or f"{path} does not exist."
    if problem:
        print(f"{problem}\nTESTS_RESULT: setup-failure tests=0")
        return 2
    if options.prepare:
        problem = adapter.prepare(options.root)
        print(problem or "Prepared.")
        return 1 if problem else 0
    targets = {"files": options.files, "name": options.name} if options.files or options.name else {}
    result = adapter.run_suite(options.root, "tests", **targets)
    print(result.problem or f"All {result.tests} passed.")
    if result.problem:
        print("The whole output is in artifacts/tests.log.")
    kind = "green" if not result.problem else "red" if result.tests else "setup-failure"
    print(f"TESTS_RESULT: {kind} tests={result.tests}")
    return {"green": 0, "red": 1}.get(kind, 2)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
