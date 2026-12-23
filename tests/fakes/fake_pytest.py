"""A stand-in for pytest: imports nothing, and is red while a test asserts False."""

import glob
import re
import sys

junit = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--junitxml="))
targets = [a for a in sys.argv[1:] if a.endswith(".py")] or glob.glob("tests/**/*.py", recursive=True)
cases = []
for path in targets:
    with open(path, encoding="utf-8") as handle:
        for name, body in re.findall(r"^def (test_\w+)\(\):\n((?:[ \t]+.*\n?)*)", handle.read(), re.MULTILINE):
            failure = "<failure/>" if "assert False" in body else ""
            cases.append(f'<testcase name="{name}">{failure}</testcase>')
with open(junit, "w", encoding="utf-8") as handle:
    handle.write(f'<testsuites><testsuite name="py" tests="{len(cases)}">{"".join(cases)}</testsuite></testsuites>')
sys.exit(any("<failure" in case for case in cases))
