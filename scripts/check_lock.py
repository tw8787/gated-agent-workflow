"""Says whether a loop is running in this project: prints running, stale, or free.

stale is the lock of a loop that ended without cleaning up; the next loop
clears it, so it is never deleted by hand.

    python scripts/check_lock.py
"""

import os
import re
import sys

import desktop
from files import read_text
from run_claude import lock_file, orphaned_runs


def main() -> None:
    root = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    if not os.path.isfile(os.path.join(root, "workflow.json")):
        sys.exit(f"{root} is not a project folder: it has no workflow.json. Run this from the repo root.")
    text = read_text(lock_file(root))
    found = re.search(r"^pid=(\d+)", text, re.MULTILINE)
    if found and "py" in desktop.process_name(int(found.group(1))):
        print("running")
    elif orphaned_runs(root):
        print("running: a run a dead loop started is still working")
    else:
        print("stale" if text else "free")
    print(text.strip())


if __name__ == "__main__":
    main()
