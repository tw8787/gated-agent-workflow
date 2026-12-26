"""How a feature or a release check went, summed up from the event log alone.

`report --json` prints it, and `report --all --json` what is typical for the finished features. docs/status-api.md describes it, and
schemas/report.schema.json gives its shape. Times are times of work: how long
something waited for the user is not part of it.
"""

from collections import Counter
from statistics import median
from textwrap import shorten

from workflow import API_VERSION
from workflow.reporting import estimate, events
from workflow.reporting.committed import KINDS

TOKENS = ("input", "cache_written", "cache_read", "output")
RELEASE_STAGE = "Feature Closed"
STOPS = ("unblock_task", "unblock_release", "fix_setup")
TEXT_WIDTH = 150
FEW = 5  # features below which a typical value says little


class NothingLogged(Exception):
    """The log holds nothing about what was asked for."""


def _of_feature(log: list[dict], name: str) -> list[dict]:
    return [one for one in log if one["feature"] == name]


def _of_release_check(log: list[dict], milestone: str) -> list[dict]:
    """The release check since the last feature was closed."""
    found = [one for one in log if one["milestone"] == milestone and one["stage"] == RELEASE_STAGE]
    closed = [index for index, one in enumerate(found) if one["type"] == "stage.changed"]
    found = found[closed[-1] + 1 :] if closed else found
    return found if any(one["data"].get("work") == "release_check" for one in found) else []


def _pick(log: list[dict], name: str, release_check: bool) -> tuple[str, list[dict]]:
    """The name and the events of what is asked for: by default the latest."""
    key = "milestone" if release_check else "feature"
    names = [one[key] for one in log if one[key] and (not release_check or one["data"].get("work") == "release_check")]
    chosen = name or (names[-1] if names else "")
    found = (_of_release_check if release_check else _of_feature)(log, chosen)
    if not found:
        what = "release check" if release_check else "feature"
        raise NothingLogged(f"The log holds no {what}{f' called {name}' if name else ''}.")
    return chosen, found


def _steps(runs: list[dict]) -> list[dict]:
    seconds, count = Counter(), Counter()
    for run in runs:
        seconds[run["data"]["step"]] += run["data"]["seconds"]
        count[run["data"]["step"]] += 1
    return [{"step": step, "runs": count[step], "seconds": round(seconds[step])} for step in count]


def _totals(log: list[dict]) -> list[int]:
    """How many tests each suite had. One that could not run says nothing."""
    return [
        sum(one["data"][name] for name in ("passed", "failed", "skipped"))
        for one in log
        if one["type"] == "tests.finished" and not one["data"]["problem"]
    ]


def _tests(log: list[dict], found: list[dict]) -> dict | None:
    """The tests before and after. A release check runs them only at its end, so what ran before it counts."""
    totals, earlier = _totals(found), _totals(log[: log.index(found[0])])
    if not totals:
        return None
    first = totals[0]
    if found[0]["stage"] == RELEASE_STAGE and earlier:
        first = earlier[-1]
    return {"before": first, "after": totals[-1], "suite_runs": len(totals)}


def _stops(found: list[dict]) -> list[dict]:
    """Each time the work could not go on without the user, with the task and why it was blocked."""
    stops, blocked = [], {}
    for one in found:
        if one["type"] in ("pipeline.started", "task.blocked"):
            blocked = one["data"] if one["type"] == "task.blocked" else {}
        elif one["type"] == "request.opened" and one["data"]["request"]["kind"] in STOPS:
            request = one["data"]["request"]
            why = {"task": blocked.get("task"), "code": blocked.get("code")}
            message = blocked.get("message") or request["message"]
            stops.append({"time": one["time"], "kind": request["kind"], **why, "message": message})
    return stops


def _refusals(found: list[dict]) -> list[dict]:
    """Each refusal of the check, with what the run after it said it did about it."""
    refusals = []
    for index, one in enumerate(found):
        if one["type"] != "task.refused":
            continue
        given = one["data"]
        after = (
            later["data"]["summary"]
            for later in found[index:]
            if later["type"] == "run.finished" and later["data"]["task"] == given["task"]
        )
        what = {key: given[key] for key in ("task", "attempt", "code", "message", "tests")}
        refusals.append({"time": one["time"], **what, "repair": next(after, None)})
    return refusals


def _lines(committed: list[dict]) -> dict:
    return {
        kind: {name: sum(one["lines"][kind][name] for one in committed) for name in ("added", "removed")}
        for kind in KINDS
    }


def build(root: str, name: str = "", release_check: bool = False) -> dict:
    """The report. Raises NothingLogged."""
    log = events.read(root)
    chosen, found = _pick(log, name, release_check)

    def data(type: str) -> list[dict]:
        return [{"time": one["time"], **one["data"]} for one in found if one["type"] == type]

    runs = [one for one in found if one["type"] == "run.finished"]
    committed, memory = data("work.committed"), [one["data"]["memory"] for one in runs if one["data"]["memory"]]
    breaks = [one["breaks"] for one in data("look.completed") if one["breaks"]]
    starts, built = data("pipeline.started"), {one["task"] for one in data("task.completed")}
    feedback = data("feedback.received")
    return {
        "schema": API_VERSION,
        "kind": "release_check" if release_check else "feature",
        "name": chosen,
        "started": found[0]["time"],
        "updated": found[-1]["time"],
        "versions": starts[-1]["versions"] if starts else None,
        "project": starts[0].get("project") if starts else None,
        "work": {"seconds": round(estimate.worked(runs)), "runs": len(runs), "steps": _steps(runs)},
        "tokens": {name: sum(one["data"]["tokens"][name] for one in runs) for name in TOKENS},
        "tasks": {
            "completed": len(built),
            "rebuilt": len(data("task.completed")) - len(built),
            "refused": len(data("task.refused")),
        },
        "stops": _stops(found),
        "refusals": _refusals(found),
        "pauses": [{key: one[key] for key in ("time", "reason", "until")} for one in data("run.paused")],
        "cut_offs": [
            {key: one[key] for key in ("last_seen", "step", "task", "look")} for one in data("pipeline.cut_off")
        ],
        "refused_actions": len(data("action.refused")),
        "findings": [
            {"review": one["review"], "round": one["round"], **finding}
            for one in data("review.completed")
            for finding in one["findings"]
        ],
        "looks": [{key: one[key] for key in ("look", "findings")} for one in data("look.fixed")],
        "breaks": {name: sum(one[name] for one in breaks) for name in ("tried", "noticed")} if breaks else None,
        "tests": _tests(log, found),
        "commits": sum(len(one["commits"]) for one in committed),
        "lines": _lines(committed),
        "feedback": {
            "rounds": len(feedback),
            **{name: sum(one[name] for one in feedback) for name in ("defects", "gaps", "change_requests")},
        },
        "lowest_free_memory_mb": min((one["lowest_free_mb"] for one in memory), default=None),
    }


def _finished(log: list[dict]) -> list[str]:
    """The features that reached the end of their documentation, oldest first."""
    done = [one["feature"] for one in log if one["type"] == "stage.changed" and one["data"]["to"] == "Close"]
    return list(dict.fromkeys(name for name in done if name))


def _measures(report: dict) -> dict:
    """The numbers of a feature that can be compared with another one. Sizes differ, so work is given for each task."""
    tasks = report["tasks"]["completed"]
    verdicts = [one["severity"] for one in report["findings"] if one["verdict"] == "accepted"]
    return {
        "tasks": tasks,
        "minutes_per_task": round(report["work"]["seconds"] / 60 / tasks, 1) if tasks else None,
        "runs_per_task": round(report["work"]["runs"] / tasks, 1) if tasks else None,
        "refusals_per_task": round(report["tasks"]["refused"] / tasks, 2) if tasks else None,
        "stops": len(report["stops"]),
        "serious_findings": verdicts.count("blocking"),
        "defects_found_by_user": report["feedback"]["defects"] if report["feedback"]["rounds"] else None,
        "gaps_found_by_user": report["feedback"]["gaps"] if report["feedback"]["rounds"] else None,
    }


def _typical(measured: list[dict]) -> dict:
    """The median and the range of each measure, and how many features have it."""
    found = {}
    for name in measured[0]:
        known = [one[name] for one in measured if one[name] is not None]
        spread = {"median": round(median(known), 2), "low": min(known), "high": max(known)} if known else None
        found[name] = {**spread, "features": len(known)} if spread else None
    return found


def overview(root: str) -> dict:
    """Every finished feature, and what is typical, for each version of the workflow. Raises NothingLogged."""
    names = _finished(events.read(root))
    if not names:
        raise NothingLogged("The log holds no finished feature.")
    features = []
    for name in names:
        report = build(root, name)
        version = report["versions"]["workflow"] if report["versions"] else None
        features.append({"name": name, "workflow": version, "finished": report["updated"], **_measures(report)})
    versions = dict.fromkeys(one["workflow"] for one in features)
    keys = [key for key in features[0] if key not in ("name", "workflow", "finished")]
    measured = {
        version: [{key: one[key] for key in keys} for one in features if one["workflow"] == version]
        for version in versions
    }
    return {
        "schema": API_VERSION,
        "features": features,
        "versions": [
            {"workflow": version, "features": len(one), "typical": _typical(one)} for version, one in measured.items()
        ],
    }


def overview_text(found: dict) -> str:
    """The overview for a person."""
    keys = [key for key in found["features"][0] if key not in ("name", "workflow", "finished")]
    names = [key.replace("_", " ") for key in keys]
    lines = []
    for version in found["versions"]:
        count = version["features"]
        lines += [f"Workflow {version['workflow'] or 'unknown'}: {count} feature{'s' if count > 1 else ''}", ""]
        for key, name in zip(keys, names):
            one = version["typical"][key]
            if one:
                spread = (
                    f"   ({one['low']} to {one['high']}, {one['features']} features)" if one["features"] > 1 else ""
                )
                lines.append(f"  {name:<24}{one['median']}{spread}")
        lines.append("")
    lines += ["Features, oldest first:", *(f"  {one['name']}: {one['tasks']} tasks" for one in found["features"])]
    if max(one["features"] for one in found["versions"]) < FEW:
        lines += ["", f"Fewer than {FEW} features of one version show a direction, not a result."]
    return "\n".join(lines)


def as_text(report: dict) -> str:
    """The report for a person."""
    what = "Release check of" if report["kind"] == "release_check" else "Feature"
    spent, tokens = estimate.format_duration(report["work"]["seconds"]), report["tokens"]
    lines = [f"{what} {report['name']}", "", f"Work:      {spent} in {report['work']['runs']} runs"]
    fresh = tokens["input"] + tokens["cache_written"]
    lines.append(
        f"Tokens:    {fresh / 1e6:.1f}M read, {tokens['cache_read'] / 1e6:.1f}M read from the cache, "
        f"{tokens['output'] / 1e6:.2f}M written"
    )
    if report["kind"] == "feature":
        lines.append(
            f"Tasks:     {report['tasks']['completed']} completed, {report['tasks']['refused']} refusals by the check"
        )
    if report["tests"]:
        lines.append(f"Tests:     {report['tests']['before']} before, {report['tests']['after']} after")
    if report["breaks"]:
        lines.append(
            f"Breaks:    {report['breaks']['tried']} tried, {report['breaks']['noticed']} noticed by the tests"
        )
    added = ", ".join(f"{one['added']} of {kind}" for kind, one in report["lines"].items())
    lines.append(f"Commits:   {report['commits']}, with new lines: {added}")
    verdicts = Counter(one["verdict"] for one in report["findings"])
    if verdicts:
        lines.append(f"Findings:  {', '.join(f'{count} {name}' for name, count in verdicts.items())}")
    if report["feedback"]["rounds"]:
        given = report["feedback"]
        lines.append(
            f"Feedback:  {given['defects']} defects, {given['gaps']} gaps, {given['change_requests']} change requests"
        )
    if report["lowest_free_memory_mb"] is not None:
        lines.append(f"Memory:    {report['lowest_free_memory_mb'] / 1024:.1f} GB free at the lowest")
    for title, listed in (
        (
            "Stops",
            [f"{one['time'][:16].replace('T', ' ')}  {shorten(one['message'], TEXT_WIDTH)}" for one in report["stops"]],
        ),
        (
            "Cut off",
            [
                f"{one['last_seen'][:16].replace('T', ' ')}  {one['look'] or one['task'] or one['step']}"
                for one in report["cut_offs"]
            ],
        ),
    ):
        if listed:
            lines += ["", f"{title}:", *(f"  {one}" for one in listed)]
    return "\n".join(lines)
