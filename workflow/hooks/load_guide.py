"""SessionStart hook: put the workflow's map into the session's context.

What this prints becomes context. An @import in CLAUDE.md would be simpler,
but Claude Code does not load one that leads outside the project, as the links
to this repository do, until the user approves it, and never says so in an
unattended run. The diagram is left out: hook output has a length limit, and
the text says the same.
"""

import os
import re
import sys

MAP = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "workflow", "WORKFLOW.md")


def main() -> None:
    with open(MAP, encoding="utf-8") as handle:
        text = handle.read()
    sys.stdout.reconfigure(encoding="utf-8")
    print(re.sub(r"```mermaid\n.*?```\n\n", "", text, flags=re.DOTALL))


if __name__ == "__main__":
    main()
