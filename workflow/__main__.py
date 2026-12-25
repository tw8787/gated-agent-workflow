"""Runs the workflow's command: python .claude/workflow <command>, in a project that links to it."""

import os
import sys

# The project reaches this folder through a link. The package is imported from where it really is.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

if __name__ == "__main__":
    try:
        from workflow.cli import main

        code = main()
    except Exception as error:
        if sys.argv[1:2] != ["hook"]:
            raise
        # Claude Code lets an action pass when a hook crashes. A guardrail that cannot answer refuses.
        print(f"Blocked: the workflow's guardrail failed ({type(error).__name__}: {error}).", file=sys.stderr)
        code = 2
    sys.exit(code)
