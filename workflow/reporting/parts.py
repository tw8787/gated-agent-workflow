"""The parts of the work that is not a list of tasks: a review, the documentation, the release check.

What a review finds is not known before, so what depends on it is optional
until it happens. Each part gets its time from the event log.
"""

from workflow.core import looks
from workflow.reporting import estimate

FIX, RECHECK = "fix", "recheck"


def _review(kind: str, what: str) -> list[tuple[str, str, str]]:
    """The parts of a review: id, name, and the step whose past runs say how long it takes."""
    return [
        ("review", what, f"review-{kind}"),
        (FIX, "Fix what the review finds", "build-task"),
        (RECHECK, "Check the fixes", f"review-{kind}"),
    ]


CHECKLISTS = {
    "Planning": [one for one in _review("spec", "Review the spec") if one[0] != FIX],
    "Tasks": [
        ("review", "Review the changed spec", "review-spec"),
        ("create-tasks", "Write the tasks", "create-tasks"),
    ],
    "User Review": _review("build", "Review the build"),
    "Documentation": [
        ("verify-documentation", "Check the documents", "verify-documentation"),
        *_review("documentation", "Review them"),
    ],
}


def _part_of(data: dict) -> str:
    """The part a finished run belongs to."""
    if data["kind"] == "review":
        return "review" if data["round"] == 1 else RECHECK
    return FIX if data["kind"] == "task" else data["step"]


def _since(log: list[dict], stage: str) -> list[dict]:
    """What was logged since the stage began."""
    begun = [index for index, one in enumerate(log) if one["type"] == "stage.changed" and one["data"]["to"] == stage]
    return log[begun[-1] :] if begun else log


def _entry(key: str, name: str, state: str, seconds: float, usual: dict | None) -> dict:
    return {
        "id": key, "name": name, "state": state,
        "seconds": round(seconds) if seconds else None, "usual": None if state == "done" else usual,
    }  # fmt: skip


def of_feature(log: list[dict], stage: str, activity: dict) -> list[dict]:
    """The parts of the stage. Empty for a stage that is a list of tasks."""
    listed = CHECKLISTS.get(stage, [])
    doing = {"task": FIX}.get(activity.get("doing", ""), activity.get("doing", ""))
    if doing == "review" and (activity.get("round") or 1) > 1:
        doing = RECHECK
    if stage == "Tasks" and doing != "review":
        listed = listed[1:]
    names = [key for key, _, _ in listed]
    at = names.index(doing) if doing in names else 0
    runs = [one for one in _since(log, stage) if one["type"] == "run.finished"]
    found = []
    for index, (key, name, step) in enumerate(listed):
        mine = [one for one in runs if _part_of(one["data"]) == key]
        state = "current" if index == at else "done" if index < at else "todo"
        if key in (FIX, RECHECK) and state != "current" and (state == "todo" or not mine):
            state = "optional"
        found.append(_entry(key, name, state, estimate.worked(mine), estimate.usual(log, step)))
    return found


def of_release_check(root: str, log: list[dict]) -> list[dict]:
    """The looks of the plan, and the checks that follow them."""
    planned = looks.read_plan(root)
    if not planned:
        return []
    runs = [one for one in _since(log, "Feature Closed") if one["type"] == "run.finished"]
    at = next((index for index, look in enumerate(planned) if not look.fixed), len(planned))
    found = []
    for index, look in enumerate(planned):
        mine = [one for one in runs if one["data"]["look"] == look.name]
        state = "done" if look.fixed else "current" if index == at else "todo"
        usual = estimate.usual(log, looks.step_of(look.name, "look"))
        found.append(_entry(look.name, look.title, state, estimate.worked(mine), usual))
    state = "current" if at == len(planned) else "todo"
    return [*found, _entry("checks", "Final checks", state, 0, estimate.usual(log, "checks"))]


def left_of_release_check(root: str, log: list[dict], running_seconds: float) -> dict | None:
    """How long the rest should take. None when the log holds too little to say it."""

    def expected(*steps: str) -> float | None:
        known = [sum(past) / len(past) for past in (estimate.past(log, step) for step in steps) if past]
        return sum(known) if known else None

    planned = looks.read_plan(root)
    known = [
        one for look in planned if (one := expected(looks.step_of(look.name, "look"), looks.step_of(look.name, "fix")))
    ]
    if len(known) < estimate.FEWEST_RUNS:
        return None
    typical, left, current = sum(known) / len(known), 0.0, True
    for look in planned:
        if look.fixed:
            continue
        steps = (
            [looks.step_of(look.name, "fix")]
            if look.looked
            else [looks.step_of(look.name, one) for one in ("look", "fix")]
        )
        share = expected(*steps) or typical
        left += share - (min(running_seconds, share * 0.75) if current else 0)
        current = False
    return estimate.around(left + (expected("checks") or typical))
