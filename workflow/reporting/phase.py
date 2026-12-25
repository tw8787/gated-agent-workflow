"""Where a feature stands, in words. The stage alone does not say it: tasks are built in the first
build, after a review, after the user's feedback, and for the documentation.
"""

from workflow.core import reviews
from workflow.core.state import State

STEPS = ("Planning", "Tasks", "Build", "Build Review", "User Review", "Documentation", "Close")
AT = {"Planning": 0, "Tasks": 1, "Build": 2, "User Review": 3, "Documentation": 5, "Close": 6, "Feature Closed": 7}
USER_REVIEW = STEPS.index("User Review")


def steps(where: State, running: bool) -> list[dict]:
    """The steps of the open feature, each done, current, or to do. Empty when no feature is open."""
    if where.stage not in AT:
        return []
    at = AT[where.stage]
    if where.stage == "User Review" and not running:
        at = USER_REVIEW
    return [
        {"name": name, "status": "done" if index < at else "current" if index == at else "to do"}
        for index, name in enumerate(STEPS)
    ]


def describe(root: str, where: State, doing: str, running: bool, waiting: bool) -> str:
    """What is going on, such as "Building the changes from your feedback".

    doing is what the pipeline does now: task, review, or the name of a step.
    """
    if not running:
        return "Waiting for you" if waiting else "Nothing is running"
    feedback = reviews.is_recheck(root, "build")
    if where.stage == "Planning":
        return "Reviewing the spec"
    if where.stage == "Tasks":
        if doing == "review":
            return "Reviewing the changes to the spec"
        return "Updating the tasks after your feedback" if feedback else "Writing the tasks"
    if where.stage == "Build":
        return "Building the changes from your feedback" if feedback else "Building the feature"
    if where.stage == "User Review":
        if doing == "task":
            return "Fixing what the build review found"
        return "Reviewing the changes from your feedback" if feedback else "Reviewing the build"
    if where.stage == "Documentation":
        named = {"task": "Fixing what the documentation review found", "review": "Reviewing the documentation"}
        return named.get(doing, "Checking the documentation")
    return "Checking the milestone before its release"
