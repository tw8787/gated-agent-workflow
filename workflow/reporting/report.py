"""How a feature or a release check went, summed up from the event log alone.

`report --json` prints it. docs/status-api.md describes it, and
schemas/report.schema.json gives its shape. Times are times of work: how long
something waited for the user is not part of it.
"""

from collections import Counter
from textwrap import shorten

from workflow import API_VERSION
from workflow.reporting import estimate, events

TOKENS = ("input", "cache_written", "cache_read", "output")
RELEASE_STAGE = "Feature Closed"
STOPS = ("unblock_task", "unblock_release", "fix_setup")
TEXT_WIDTH = 150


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


def _tests(found: list[dict]) -> dict | None:
    """The tests before and after. A suite that could not run says nothing."""
    totals = [
        sum(one["data"][name] for name in ("passed", "failed", "skipped"))
        for one in found
        if one["type"] == "tests.finished" and not one["data"]["problem"]
    ]
    return {"before": totals[0], "after": totals[-1], "suite_runs": len(totals)} if totals else None


def _stops(found: list[dict]) -> list[dict]:
    """Each time the work could not go on without the user, with the task and the code of what blocked it."""
    stops, blocked = [], {}
    for one in found:
        if one["type"] in ("pipeline.started", "task.blocked"):
            blocked = one["data"] if one["type"] == "task.blocked" else {}
        elif one["type"] == "request.opened" and one["data"]["request"]["kind"] in STOPS:
            request = one["data"]["request"]
            why = {"task": blocked.get("task"), "code": blocked.get("code")}
            stops.append({"time": one["time"], "kind": request["kind"], **why, "message": request["message"]})
    return stops


def build(root: str, name: str = "", release_check: bool = False) -> dict:
    """The report. Raises NothingLogged."""
    chosen, found = _pick(events.read(root), name, release_check)

    def data(type: str) -> list[dict]:
        return [{"time": one["time"], **one["data"]} for one in found if one["type"] == type]

    runs = [one for one in found if one["type"] == "run.finished"]
    committed, memory = data("work.committed"), [one["data"]["memory"] for one in runs if one["data"]["memory"]]
    breaks = [one["breaks"] for one in data("look.completed") if one["breaks"]]
    versions = [one["versions"] for one in data("pipeline.started")]
    return {
        "schema": API_VERSION,
        "kind": "release_check" if release_check else "feature",
        "name": chosen,
        "started": found[0]["time"],
        "updated": found[-1]["time"],
        "versions": versions[-1] if versions else None,
        "work": {"seconds": round(estimate.worked(runs)), "runs": len(runs), "steps": _steps(runs)},
        "tokens": {name: sum(one["data"]["tokens"][name] for one in runs) for name in TOKENS},
        "tasks": {"completed": len(data("task.completed")), "refused": len(data("task.refused"))},
        "stops": _stops(found),
        "refusals": [
            {key: one[key] for key in ("time", "task", "attempt", "code", "message", "tests")}
            for one in data("task.refused")
        ],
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
        "tests": _tests(found),
        "commits": sum(len(one["commits"]) for one in committed),
        "lines": {name: sum(one["lines"][name] for one in committed) for name in ("added", "removed")},
        "lowest_free_memory_mb": min((one["lowest_free_mb"] for one in memory), default=None),
    }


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
            f"Tasks:     {report['tasks']['completed']} completed, {report['tasks']['refused']} refused and repaired"
        )
    if report["tests"]:
        lines.append(f"Tests:     {report['tests']['before']} before, {report['tests']['after']} after")
    if report["breaks"]:
        lines.append(
            f"Breaks:    {report['breaks']['tried']} tried, {report['breaks']['noticed']} noticed by the tests"
        )
    changed = report["lines"]
    lines.append(f"Commits:   {report['commits']}, {changed['added']} lines added, {changed['removed']} removed")
    verdicts = Counter(one["verdict"] for one in report["findings"])
    if verdicts:
        lines.append(f"Findings:  {', '.join(f'{count} {name}' for name, count in verdicts.items())}")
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
