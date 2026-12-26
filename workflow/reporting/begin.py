"""Reports that unattended work begins, and with what."""

import platform

from workflow import VERSION
from workflow.agents import claude
from workflow.reporting import activity, cut_off, events, requests


def begin(root: str, work: str) -> None:
    """Starts the reports of a feature or a release_check. What ended without saying so is logged first."""
    cut_off.record(root)
    activity.update(root, reset=True)
    requests.close(root)
    versions = {
        "workflow": VERSION,
        "claude_code": claude.version(),
        "python": platform.python_version(),
        "system": f"{platform.system()} {platform.release()}",
    }
    events.emit(root, "pipeline.started", {"work": work, "versions": versions})
