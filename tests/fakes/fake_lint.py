"""A stand-in for gdlint and gdformat: any file containing LINTBAD fails."""

import sys

bad = []
for name in [a for a in sys.argv[1:] if not a.startswith("-")]:
    with open(name, encoding="utf-8") as handle:
        if "LINTBAD" in handle.read():
            bad.append(name)
if bad:
    print("problems in " + ", ".join(bad))
    sys.exit(1)
