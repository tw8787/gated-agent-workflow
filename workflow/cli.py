"""The workflow's one command.

    python .claude/workflow <command> [options]

Every command works on the project in the current folder, or in --root. Exit
code 0 means yes or done, 1 no or refused, and 2 that it could not be tried.
"""

import argparse
import json
import os
import re
import sys

from workflow import VERSION
from workflow.core import commit, layout, project, publish, reviews, rules, settings, state
from workflow.core.files import git, read_text, remove
from workflow.core.paths import CHANGED_PLAN, HANDOFF, PLAN_COPY, REVIEWS, SPEC, TASKS


class Unusable(Exception):
    """The command cannot be tried here; the message says why."""


def _json(value) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False))


# --- Unattended work ---


def cmd_run(options) -> int:
    """Run the unattended stages until the user is needed."""
    from workflow.pipeline import pipeline  # noqa: PLC0415 - the hooks start this module many times a minute

    return pipeline.run(options.root, window=not options.no_window)


def cmd_release_check(options) -> int:
    """Run the release check's unattended steps."""
    from workflow.pipeline import release_check  # noqa: PLC0415

    if options.dry_run:
        try:
            print(release_check.next_step(options.root))
        except release_check.Stop as stop:
            raise Unusable(str(stop)) from stop
        return 0
    return release_check.run(options.root, window=not options.no_window)


# --- Looking ---


def cmd_status(options) -> int:
    """Show where the work is, what runs, and who is next."""
    from workflow.reporting import status, text  # noqa: PLC0415

    if options.json:
        _json(status.snapshot(options.root))
    else:
        print(text.as_text(status.snapshot(options.root)))
    return 0


def cmd_events(options) -> int:
    """Print the event log, one JSON object per line."""
    from workflow.reporting import events  # noqa: PLC0415

    position = events.end(options.root)  # taken first, so that nothing is lost between the past and what follows
    past = events.read_until(options.root, position, *options.type)
    for event in past[-options.last :] if options.last else []:
        print(json.dumps(event, ensure_ascii=False), flush=True)
    if options.follow:
        try:
            for event in events.follow(options.root, position):
                if not options.type or event["type"] in options.type:
                    print(json.dumps(event, ensure_ascii=False), flush=True)
        except KeyboardInterrupt:
            pass
    return 0


def cmd_feedback(options) -> int:
    """Record how many defects, gaps, and change requests the user found by using the feature."""
    from workflow.reporting import events  # noqa: PLC0415

    if events.place(options.root)["feature"] is None:
        raise Unusable("No feature is open.")
    counts = {"defects": options.defects, "gaps": options.gaps, "change_requests": options.change_requests}
    if min(counts.values()) < 0:
        raise Unusable("A count is not below 0.")
    events.emit(options.root, "feedback.received", counts)
    print("Recorded: " + ", ".join(f"{count} {name.replace('_', ' ')}" for name, count in counts.items()) + ".")
    return 0


def cmd_report(options) -> int:
    """Sum up how a feature, a release check, or all features went."""
    from workflow.reporting import report  # noqa: PLC0415

    try:
        found = (
            report.overview(options.root)
            if options.all
            else report.build(options.root, options.name, options.release_check)
        )
    except report.NothingLogged as nothing:
        raise Unusable(str(nothing)) from nothing
    if options.json:
        _json(found)
    else:
        print(report.overview_text(found) if options.all else report.as_text(found))
    return 0


def cmd_settings(options) -> int:
    """Show the settings in force and where each comes from."""
    chosen = settings.load(options.root)
    if options.name:
        print(json.dumps(chosen.get(options.name)))
        return 0
    if options.json:
        _json({"preset": chosen.preset, "settings": chosen.values, "sources": chosen.sources})
        return 0
    print(f"Preset: {chosen.preset}\n")
    width = max(map(len, chosen.sources))
    for name, source in chosen.sources.items():
        print(f"{name:<{width}}  {json.dumps(chosen.get(name)):<8}  {source}")
    return 0


def cmd_reviews(options) -> int:
    """Show a review, start a recheck, or record an answer."""
    kind = options.kind
    if options.action == "recheck":
        kept = reviews.start_recheck(options.root, kind)
        print(f"The next review of the {kind} checks only what changed since the last one.")
        if kept:
            print(f"The last one is kept in {os.path.relpath(kept, options.root)}.")
    elif options.action == "answer":
        if len(options.words) < 2:
            raise Unusable("Give the question's id and the answer.")
        try:
            reviews.answer(options.root, kind, options.words[0], " ".join(options.words[1:]))
        except KeyError:
            raise Unusable(f"The review of the {kind} has no open question {options.words[0]}.") from None
        print(f"Answered. Still open: {len(reviews.open_questions(options.root, kind))}.")
    elif options.json:
        _json(reviews.verdicts(options.root, kind))
    else:
        print(reviews.as_text(options.root, kind))
    return 0


# --- The project's tools ---


def _adapter(root: str):
    adapter = project.load(root).adapter
    problem = adapter.missing()
    if problem:
        raise Unusable(problem)
    return adapter


def cmd_test(options) -> int:
    """Run the project's tests, all or some."""
    adapter = _adapter(options.root)
    absent = [path for path in options.files if not os.path.isfile(os.path.join(options.root, path))]
    if absent:
        raise Unusable(f"There is no {', '.join(absent)}.")
    if options.prepare:
        problem = adapter.prepare(options.root)
        print(problem or "Prepared.")
        return 1 if problem else 0
    targets = {"files": options.files, "name": options.name} if options.files or options.name else {}
    result = adapter.run_suite(options.root, "tests", **targets)
    if not result.problem:
        print(f"Green: all {result.tests} tests passed.")
        return 0
    if result.tests:
        print(f"Red: {result.tests} tests ran. {result.problem}\nThe whole output is in artifacts/tests.log.")
        return 1
    print(f"No test ran, which is not a pass. {result.problem}\nThe whole output is in artifacts/tests.log.")
    return 2


def cmd_lint(options) -> int:
    """Check lint and format, changing nothing."""
    adapter = project.load(options.root).adapter
    if not adapter.has_lint():
        print("No linter is configured, so nothing was checked.")
        return 0
    problems = adapter.lint([path.replace("\\", "/") for path in options.files] or adapter.source_files())
    print(problems or "Clean.")
    return 1 if problems else 0


def cmd_affected_tests(options) -> int:
    """List the tests that a change to a helper or a value of a test file touches."""
    from workflow.pipeline.task_check import tests_using  # noqa: PLC0415
    from workflow.pipeline.test_support import test_texts, used_elsewhere  # noqa: PLC0415

    path = options.file.replace("\\", "/").removeprefix("./")
    full = os.path.join(options.root, path)
    if not os.path.isfile(full):
        raise Unusable(f"There is no {path}.")
    adapter = project.load(options.root).adapter
    if not adapter.is_test_file(path):
        raise Unusable(f"{path} is not a test file.")
    text = read_text(full)
    if adapter.functions(text) is None:
        print(f"{path} cannot be split into its tests, so a task that changes it names the file itself.")
        return 0
    found, elsewhere, texts = [], set(), test_texts(options.root, adapter)
    for name in options.names:
        tests = tests_using(adapter, text, name)
        if tests is None:
            raise Unusable(f"{path} defines no {name}.")
        found += [test for test in tests if test not in found]
        elsewhere.update(used_elsewhere(adapter, path, text, name, texts))
    if not elsewhere:
        print("\n".join(found) or "No test uses it.")
        return 0
    print("\n".join(found) or "No test in this file uses it.")
    # Naming them would let the task change them, and the check does not ask for it.
    print("\nOther test files use it too. Name the helper or value itself in the task, and not their tests:")
    print("\n".join(f"- {other}" for other in sorted(elsewhere)))
    return 0


# --- Moving on ---


def cmd_stage(options) -> int:
    """Show the stage, or move to the next one when the rules allow it."""
    given = (options.feature, options.milestone, options.last_completed)
    if not options.to:
        now = state.read_state(options.root)
    elif options.manual:
        now = state.move_manually(options.root, options.to, *given)
    elif any(given):
        raise Unusable("--feature, --milestone, and --last-completed go with --manual, a move the user directs.")
    else:
        now = state.move(options.root, options.to, by="skill")
    print(f"Stage: {now.stage}")
    print(f"Last completed: {now.last_completed or 'nothing'}" + (f" ({now.note})" if now.note else ""))
    print(f"Feature: {now.feature or 'not picked'}")
    print(f"Milestone: {now.milestone or 'not picked'}")
    return 0


def cmd_commit(options) -> int:
    """Make one commit in the workflow's format."""
    print(commit.commit(options.root, options.message, options.files, options.empty))
    return 0


def cmd_check_message(options) -> int:
    """Check the message of a commit that Git is about to make, for a commit-msg hook."""
    with open(options.file, encoding="utf-8") as handle:
        subject = handle.readline().strip()
    if re.match(r"(Merge|Revert) ", subject):
        return 0
    staged = git(options.root, "diff", "--cached", "--name-only", "--no-renames").splitlines()
    commit.check_subject(subject, staged, layout.load(options.root))
    return 0


def cmd_publish(options) -> int:
    """Make a merge or a push the workflow defines, and no other."""
    return publish.run(options.root, options)


def cmd_clear_feature(options) -> int:
    """Delete a merged feature's working files."""
    import shutil  # noqa: PLC0415

    now = state.read_state(options.root)
    if now.stage != "Close":
        raise Unusable(f"A feature's files are cleared at the stage Close. The work is at '{now.stage}'.")
    problem = state.check(options.root, "feature-branch-merged", now.feature, now.milestone)
    if problem:
        raise Unusable(f"Nothing was deleted: {problem}.")
    for name in (SPEC, TASKS, HANDOFF, PLAN_COPY):
        remove(os.path.join(options.root, name))
    shutil.rmtree(os.path.join(options.root, CHANGED_PLAN), ignore_errors=True)
    shutil.rmtree(os.path.join(options.root, REVIEWS), ignore_errors=True)
    artifacts = os.path.join(options.root, "artifacts")
    for name in os.listdir(artifacts) if os.path.isdir(artifacts) else []:
        path = os.path.join(artifacts, name)
        shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else remove(path)
    print("Deleted the spec, the tasks, the reviews, and the test output.")
    return 0


# --- Setting up ---


def cmd_detect(options) -> int:
    """Say what kind of project a folder holds, as JSON."""
    from workflow.setup import detect  # noqa: PLC0415

    _json(detect.detect(options.root))
    return 0


def cmd_install(options) -> int:
    """Set up a project, or bring one up to date."""
    from workflow.setup import install  # noqa: PLC0415

    return install.run(options.root, options)


def cmd_doctor(options) -> int:
    """Check that everything the workflow needs is in place."""
    from workflow.setup import doctor  # noqa: PLC0415

    return doctor.run(options.root, options.quick, options.json)


def cmd_hook(options) -> int:
    """Answer Claude Code before it acts. Not for people."""
    from workflow.hooks import guardrails  # noqa: PLC0415

    return guardrails.run(options.event)


def parser() -> argparse.ArgumentParser:
    """Every command and its options."""
    top = argparse.ArgumentParser(
        prog="workflow", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    top.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    commands = top.add_subparsers(dest="command", required=True, metavar="<command>")

    def add(name: str, handler, hidden: bool = False) -> argparse.ArgumentParser:
        about = handler.__doc__.strip()
        shown = {} if hidden else {"help": about}
        one = commands.add_parser(name, description=about, **shown)
        one.add_argument("--root", default=os.getcwd(), help="the project (default: the current folder)")
        one.set_defaults(handler=handler)
        return one

    one = add("run", cmd_run)
    one.add_argument("--no-window", action="store_true", help="do not open the status window")
    one = add("status", cmd_status)
    one.add_argument("--json", action="store_true", help="the whole status, for another program")
    one = add("events", cmd_events)
    one.add_argument("--follow", action="store_true", help="go on with every new event, until Ctrl+C")
    one.add_argument("--last", type=int, default=50, help="how many past events to print first (default 50)")
    one.add_argument("--type", action="append", default=[], help="only this type; may be given again")
    one = add("feedback", cmd_feedback)
    for name, about in (
        ("defects", "contradicts what was decided, or breaks"),
        ("gaps", "nobody had decided"),
        ("change-requests", "works as decided"),
    ):
        one.add_argument(
            f"--{name}", type=int, default=0, metavar="N", help=f"how many things the user found that {about}"
        )
    one = add("report", cmd_report)
    one.add_argument("--all", action="store_true", help="every finished feature, and what is typical for each version")
    one.add_argument(
        "name", nargs="?", default="", help="a feature or, with --release-check, a milestone (default: the latest)"
    )
    one.add_argument("--release-check", action="store_true", help="the release check of a milestone, not a feature")
    one.add_argument("--json", action="store_true", help="the whole report, for another program")
    one = add("settings", cmd_settings)
    one.add_argument("name", nargs="?", help="print only this setting's value")
    one.add_argument("--json", action="store_true")
    one = add("reviews", cmd_reviews)
    one.add_argument("kind", choices=reviews.KINDS)
    one.add_argument("action", nargs="?", choices=("show", "recheck", "answer"), default="show")
    one.add_argument("words", nargs="*", help="for answer: the question's id, then the answer")
    one.add_argument("--json", action="store_true")
    one = add("test", cmd_test)
    one.add_argument("files", nargs="*", help="test files (default: the full suite)")
    one.add_argument("--name", default="", help="only the test with this name")
    one.add_argument("--prepare", action="store_true", help="make the project's generated files, and run no test")
    one = add("lint", cmd_lint)
    one.add_argument("files", nargs="*", help="files to check (default: every source file)")
    one = add("affected-tests", cmd_affected_tests)
    one.add_argument("file", help="the test file")
    one.add_argument("names", nargs="+", help="helpers, shared values, or tests a task will change in it")
    one = add("stage", cmd_stage)
    one.add_argument("--to", default="", help="the stage to move to (default: show the stage)")
    one.add_argument("--manual", action="store_true", help="a move the user directs, to any stage")
    for name in ("feature", "milestone", "last-completed"):
        one.add_argument(f"--{name}", default="", help="with --manual")
    one = add("commit", cmd_commit)
    one.add_argument("-m", "--message", required=True, help="<type>(<system>): <summary>, and a body if needed")
    one.add_argument("files", nargs="*")
    one.add_argument("--empty", action="store_true", help="a commit that only records something")
    one = add("check-message", cmd_check_message)
    one.add_argument("file", help="the file that holds the message")
    publish.add_arguments(add("publish", cmd_publish))
    add("clear-feature", cmd_clear_feature)
    one = add("release-check", cmd_release_check)
    one.add_argument("--dry-run", action="store_true", help="print the next step and stop")
    one.add_argument("--no-window", action="store_true", help="do not open the status window")
    add("detect", cmd_detect)
    one = add("install", cmd_install)
    one.add_argument("--apply", action="store_true", help="make the changes (default: only show them)")
    one.add_argument("--config", default="", help="a JSON file with the workflow.json to write")
    one.add_argument("--remove", action="store_true", help="take the links out again")
    one = add("doctor", cmd_doctor)
    one.add_argument("--quick", action="store_true", help="do not run the tests and the linter")
    one.add_argument("--json", action="store_true")
    one = add("hook", cmd_hook, hidden=True)
    one.add_argument("event", choices=("pre-tool-use", "prompt", "session-start"))
    return top


EXPECTED = (
    Unusable,
    layout.LayoutError,
    project.ConfigError,
    settings.SettingsError,
    state.Refused,
    commit.Refused,
    rules.RulesError,
)


def main(arguments: list[str] | None = None) -> int:
    """Runs a command."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    options = parser().parse_args(arguments)
    options.root = os.path.abspath(options.root)
    try:
        return options.handler(options)
    except EXPECTED as error:
        print(error)
        return 2 if isinstance(error, (Unusable, project.ConfigError, settings.SettingsError)) else 1
