"""A stand-in for a test tool, called as <project> <report>: green unless a .py file holds the word for red,
or the file that needs.txt names is missing."""

import os
import sys

RED = "SUITE" + "BAD"
project, junit = sys.argv[1:3]
red = False
for folder, _, names in os.walk(project):
    for name in names:
        if name.endswith(".py"):
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                red = red or RED in handle.read()
needed = os.path.join(project, "needs.txt")  # names a file the code cannot do without
if os.path.isfile(needed):
    with open(needed, encoding="utf-8") as handle:
        red = red or not os.path.isfile(os.path.join(project, handle.read().strip()))
failure = '<failure message="x"/>' if red else ""
with open(junit, "w", encoding="utf-8") as handle:
    handle.write(
        '<testsuites><testsuite name="s" tests="5">'
        f'<testcase name="test_one">{failure}</testcase></testsuite></testsuites>'
    )
sys.exit(1 if red else 0)
