"""Runs every test file at once, each in its own process. Exit code 0 when all pass.

python tests/run_all.py
"""

import glob
import os
import subprocess
import sys

LONGEST_SECONDS = 300  # a test file takes about half a minute
HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    environment = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", WORKFLOW_QUIET="1")
    running = {
        os.path.basename(path): subprocess.Popen(
            [sys.executable, path], cwd=HERE, env=environment, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        )
        for path in sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    }  # fmt: skip
    failed = False
    for name, process in running.items():
        try:
            output = process.communicate(timeout=LONGEST_SECONDS)[0]
        except subprocess.TimeoutExpired:
            process.kill()
            output = process.communicate()[0] + f"\nStopped: {name} did not end within {LONGEST_SECONDS} s."
        summary = [line for line in output.splitlines() if line.startswith("Ran ")]
        print(f"{'ok  ' if process.returncode == 0 else 'FAIL'} {name}: {summary[-1] if summary else 'did not run'}")
        if process.returncode:
            failed = True
            print(output)
            if os.environ.get("GITHUB_ACTIONS"):  # as annotations, failures can be read without opening the log
                message = output[-3500:].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
                print(f"::error title={name}::{message}")
    return 1 if failed or not running else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
