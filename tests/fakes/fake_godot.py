"""A stand-in for Godot running GUT: five tests pass unless a .gd file contains SUITEBAD."""

import os
import sys

junit = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("-gjunit_xml_file=")), None)
if junit:
    root = sys.argv[sys.argv.index("--path") + 1]
    red = False
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(".gd"):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    red = red or "SUITEBAD" in handle.read()
    failure = '<failure message="x"/>' if red else ""
    with open(junit, "w", encoding="utf-8") as handle:
        handle.write(
            '<testsuites><testsuite name="s" tests="5">'
            f'<testcase name="test_one">{failure}</testcase></testsuite></testsuites>'
        )
    sys.exit(1 if red else 0)
