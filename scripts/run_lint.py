"""Checks lint and format with the tools the project's adapter names. Changes nothing.

    python scripts/run_lint.py ui/bar.gd tests/ui/test_bar.gd
    python scripts/run_lint.py                                  every source file

Prints the problems and "LINT_RESULT: <clean | problems>". Exit code 0 is clean.
"""

import argparse
import os
import sys

import project


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    try:
        adapter = project.load(options.root).adapter
        problems = adapter.lint([path.replace("\\", "/") for path in options.files] or adapter.source_files())
    except project.ConfigError as error:
        problems = str(error)
    if problems:
        print(problems)
    print(f"LINT_RESULT: {'problems' if problems else 'clean'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
