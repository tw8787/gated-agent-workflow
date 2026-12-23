"""Moves the workflow state to the next node: the only way a skill does.

Run by the update-state skill. A move the rules do not list for a skill, or
whose checks do not hold on disk, is refused and nothing is written.

--manual is a move the user directs, to any node; the project settings ask the
user before it runs, every time.

    python scripts/set_state.py --to "Implementation Done"
"""

import argparse
import os
import sys

import state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--to", required=True, help="the destination node")
    parser.add_argument("--manual", action="store_true", help="a move the user directs")
    parser.add_argument("--feature", default="")
    parser.add_argument("--milestone", default="")
    parser.add_argument("--last-completed", default="")
    parser.add_argument("--detail", default="")
    parser.add_argument("--root", default=os.getcwd())
    options = parser.parse_args()
    given = (options.feature, options.milestone, options.last_completed, options.detail)
    try:
        before = state.read_state(options.root).node
    except state.Refused:
        before = "(missing)"
    try:
        if options.manual:
            moved = state.move_manually(options.root, options.to, *given)
        elif any(given):
            raise state.Refused(
                "Refused: --feature, --milestone, --last-completed, and --detail are for a --manual move only. "
                "A normal move reads them from the rules and the branch."
            )
        else:
            moved = state.move(options.root, options.to, by="skill")
    except state.Refused as error:
        print(error)
        print("STATE_RESULT: refused")
        return 1
    print(f"State updated: {before} -> {moved.node}")
    print(f"Current node: {moved.node}")
    print(f"Last completed: {moved.last_completed} — {moved.detail}")
    print(f"Feature: {moved.feature}")
    print(f"Milestone: {moved.milestone}")
    print("STATE_RESULT: moved")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
