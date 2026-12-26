"""Where a feature stands, in words. The stage alone does not say it: tasks are built in the first
build, after a review, after the user's feedback, and for the documentation.
"""

from workflow.core import reviews

STEPS = {
    "planning": "Planning",
    "tasks": "Tasks",
    "build": "Build",
    "build_review": "Build Review",
    "user_review": "User Review",
    "documentation": "Documentation",
    "close": "Close",
}
AT = {
    "Planning": "planning",
    "Tasks": "tasks",
    "Build": "build",
    "User Review": "build_review",
    "Documentation": "documentation",
    "Close": "close",
}


def steps(stage: str | None, running: bool) -> list[dict]:
    """The steps of the open feature, each done, current, or to do. Empty when no feature is open."""
    if stage not in AT:
        return []
    ids = list(STEPS)
    at = ids.index("user_review" if stage == "User Review" and not running else AT[stage])
    return [
        {"id": key, "name": name, "state": "done" if index < at else "current" if index == at else "todo"}
        for index, (key, name) in enumerate(STEPS.items())
    ]


def describe(root: str, stage: str | None, doing: str) -> str:
    """What unattended work is doing, such as "Building the changes from your feedback".

    doing is what the pipeline does now: task, review, or the name of a step.
    """
    feedback = reviews.is_recheck(root, "build")
    if stage == "Planning":
        return "Reviewing the spec"
    if stage == "Tasks":
        if doing == "review":
            return "Reviewing the changes to the spec"
        return "Updating the tasks after your feedback" if feedback else "Writing the tasks"
    if stage == "Build":
        return "Building the changes from your feedback" if feedback else "Building the feature"
    if stage == "User Review":
        if doing == "task":
            return "Fixing what the build review found"
        return "Reviewing the changes from your feedback" if feedback else "Reviewing the build"
    if stage == "Documentation":
        named = {"task": "Fixing what the documentation review found", "review": "Reviewing the documentation"}
        return named.get(doing, "Checking the documentation")
    return "Checking the milestone before its release"
