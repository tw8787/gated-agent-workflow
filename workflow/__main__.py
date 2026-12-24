"""Runs the workflow's command: python .claude/workflow <command>, in a project that links to it."""

import os
import sys

# The project reaches this folder through a link. The package is imported from where it really is.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from workflow.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
