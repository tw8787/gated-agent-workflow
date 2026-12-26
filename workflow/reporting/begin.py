"""Reports that unattended work begins, and with what."""

import platform

from workflow import VERSION
from workflow.agents import claude
from workflow.core import layout, project
from workflow.reporting import activity, committed, cut_off, events, requests


def _size(root: str) -> dict | None:
    """The size of the project. What is wrong with its configuration is said by the work itself."""
    try:
        return committed.size(root)
    except (project.ConfigError, layout.LayoutError, OSError):
        return None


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
    events.emit(root, "pipeline.started", {"work": work, "versions": versions, "project": _size(root)})
