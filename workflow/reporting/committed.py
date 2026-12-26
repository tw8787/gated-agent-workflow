"""Reports the commits unattended work made."""

from workflow.core.files import git
from workflow.reporting import events


def report(root: str, before: str, **about) -> None:
    """Logs what was committed since a commit, if anything. about says whose it is: a task, a step, or a look."""
    shown = git(root, "log", "--reverse", "--format=%H %s", f"{before}..HEAD").splitlines()
    if not shown:
        return
    counts = [line.split("\t") for line in git(root, "diff", "--numstat", before, "HEAD").splitlines()]
    numbers = [(int(added), int(removed)) for added, removed, *_ in counts if added.isdigit()]  # "-" for a binary file
    whose = {"task": None, "step": None, "look": None, **about}
    data = {
        "commits": [{"id": line[:40], "subject": line[41:]} for line in shown],
        "files": len(counts),
        "lines": {"added": sum(one for one, _ in numbers), "removed": sum(one for _, one in numbers)},
    }
    events.emit(root, "work.committed", {**whose, **data})
