"""The status API: what another program can rely on."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from concurrent.futures import ProcessPoolExecutor
from unittest import mock

import harness
from support import ProjectTest

from workflow.agents import runner
from workflow.core import desktop, reviews, schema
from workflow.core.tasks import Task
from workflow.reporting import activity, cut_off, estimate, events, report, requests, status, text


def write_many(root):
    """One writer among several."""
    for _ in range(25):
        events.emit(root, "run.started", {"run": "x"})
        activity.update(root, doing="x")


STEPS = {"task": "build-task", "review": "review-build", "step": "create-tasks", "release-check": "hunt-look"}


def ran(root, kind, seconds, **more):
    """Logs a finished run, whole."""
    about = {"run": "r", "kind": kind, "step": STEPS[kind], "task": None, "round": None, "look": None}
    tokens = {"input": 1, "cache_written": 2, "cache_read": 100, "output": 5}
    memory = {"total_mb": 16000, "free_mb": 8000, "lowest_free_mb": 4000}
    data = {
        **about, "model": "m", "attempt": 1, "outcome": "succeeded", "reason": None, "summary": "Did it.",
        "seconds": seconds, "turns": 3, "tokens": tokens, "memory": memory, **more,
    }  # fmt: skip
    return events.emit(root, "run.finished", data)


def looked(root, look, seconds=600):
    """Logs a look and its fix."""
    step = "hunt" if look.startswith("hunt") else look
    ran(root, "release-check", seconds, step=f"{step}-look", look=look)
    ran(root, "release-check", 60, step=f"{step}-fix", look=look)


class StatusCase(ProjectTest):
    def assert_fits(self, value, name):
        self.assertEqual(schema.problems(value, schema.load(name)), [])


class EventTest(StatusCase):
    def test_every_event_fits_the_schema(self):
        self.stage("Build")
        for name in events.TYPES:
            event = events.emit(self.root, name, {})
            self.assert_fits(event, "event")
            self.assertIn(name, schema.load("event")["$defs"])
            self.assertEqual((event["stage"], event["feature"]), ("Build", "feature-01-x"))
        self.assertEqual([event["type"] for event in events.read(self.root)], list(events.TYPES))
        self.assertEqual(list(events.TYPES), schema.load("event")["properties"]["type"]["enum"])

    def test_a_closed_feature_is_not_worked_on(self):
        self.stage("Feature Closed")
        event = events.emit(self.root, "request.closed", {})
        self.assertEqual((event["milestone"], event["feature"]), ("milestone-01-y", None))

    def test_lines_of_another_version_are_not_read(self):
        self.write(".workflow/logs/events.jsonl", '{"schema": 1, "type": "run.finished", "data": {}}\n')
        self.assertEqual(events.read(self.root), [])

    def test_a_refused_action_is_logged_without_what_it_was(self):
        self.git_project()
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git commit -m secret"}})
        for unattended, count in (("", 0), ("1", 1)):
            environment = {"CLAUDE_UNATTENDED": unattended, "CLAUDE_RUN_KIND": "task", "CLAUDE_RUN_ID": "abc"}
            self.workflow("hook", "pre-tool-use", stdin=payload, CLAUDE_PROJECT_DIR=self.root, **environment)
            found = events.read(self.root, "action.refused")
            self.assertEqual(len(found), count)
        self.assertEqual(found[0]["data"], {"run": "abc", "tool": "Bash", "rule": "run"})
        self.assertEqual(schema.event_problems(found[0]), [])

    def test_writers_side_by_side_lose_nothing(self):
        with ProcessPoolExecutor(4) as pool:
            list(pool.map(write_many, [self.root] * 4))
        self.assertEqual(len(events.read(self.root, "run.started")), 100)
        self.assertEqual(activity.read(self.root)["doing"], "x")

    def test_a_cut_off_line_is_skipped_and_an_old_log_kept(self):
        events.emit(self.root, "run.started", {"n": 1})
        with open(os.path.join(self.root, ".workflow/logs/events.jsonl"), "a", encoding="utf-8") as handle:
            handle.write('{"type": "run.st')
        self.assertEqual(len(events.read(self.root)), 1)
        with mock.patch.object(events, "MAX_BYTES", 10):
            events.emit(self.root, "run.started", {"n": 2})
        self.assertEqual([event["data"]["n"] for event in events.read(self.root)], [1, 2])

    def test_an_event_between_reading_and_following_is_not_lost(self):
        events.emit(self.root, "run.started", {"n": 1})
        position = events.end(self.root)
        events.emit(self.root, "run.started", {"n": 2})
        self.assertEqual([event["data"]["n"] for event in events.read_until(self.root, position)], [1])
        self.assertEqual(next(events.follow(self.root, position))["data"], {"n": 2})

    def test_a_reader_can_follow(self):
        events.emit(self.root, "run.started", {"n": 1})
        command = [sys.executable, "-u", harness.WORKFLOW, "events", "--follow", "--last", "1", "--root", self.root]
        with subprocess.Popen(command, stdout=subprocess.PIPE, encoding="utf-8") as reader:
            try:
                self.assertEqual(json.loads(reader.stdout.readline())["data"], {"n": 1})
                events.emit(self.root, "run.started", {"n": 2})
                self.assertEqual(json.loads(reader.stdout.readline())["data"], {"n": 2})
            finally:
                reader.kill()


class SnapshotTest(StatusCase):
    def running(self, stage, **doing):
        """Work that runs at a stage: this process holds the lock."""
        self.git_project()
        self.stage(stage)
        self.write(".workflow/pipeline.lock", f"{os.getpid()}\n")
        activity.update(self.root, **doing)

    def snapshot(self):
        found = status.snapshot(self.root)
        self.assert_fits(found, "status")
        self.assertEqual(set(found), set(schema.load("status")["properties"]))
        return found

    def test_a_folder_with_nothing_in_it(self):
        found = self.snapshot()
        self.assertEqual((found["state"], found["stage"], found["feature"], found["tasks"]), ("idle", None, None, []))
        self.assertIn("not started", text.as_text(found))

    def test_work_that_runs(self):
        self.running("Build", doing="task", task="task-02-b", task_started=events.now())
        self.write(
            ".workflow/tasks.md",
            "### task-01-a: First\n- Tests: test_x\n- Code files: a.py\n- Status: Done\n\n"
            "### task-02-b: Second\n- Tests: test_y, test_z\n- Code files: b.py\n- Status: In progress\n",
        )
        entry = {"type": "agent", "step": "build-task", "task": "task-02-b", "model": "sonnet", "attempt": 1}
        activity.begin(self.root, "r1", doing="Starting", **entry)
        activity.doing(self.root, "r1", "Running tests")
        found = json.loads(self.workflow("status", "--json").stdout)
        self.assert_fits(found, "status")
        self.assertEqual((found["project"], found["state"], found["parts"]), ("Test", "running", []))
        self.assertEqual([one["state"] for one in found["tasks"]], ["done", "in_progress"])
        self.assertAlmostEqual(found["estimate"]["seconds"], 90, delta=5)
        shown = text.as_text(found)
        for part in ("Test / feature-01-x", "1 of 2 tasks", "Second", "Running tests", "Nothing needs you."):
            self.assertIn(part, shown)

    def test_agents_side_by_side_are_all_shown(self):
        self.running("User Review", doing="review", round=1)
        for key in ("r1", "r2"):
            activity.begin(self.root, key, type="agent", step="review-build", doing=f"Reading {key}")
        self.assertEqual([one["doing"] for one in self.snapshot()["active"]], ["Reading r1", "Reading r2"])
        activity.end(self.root, "r1")
        activity.doing(self.root, "r1", "too late")
        self.assertEqual([one["id"] for one in self.snapshot()["active"]], ["r2"])

    def test_the_summary_tells_the_same_stage_apart(self):
        self.running("Build")
        for stage, doing, feedback, summary, current in (
            ("Build", "task", False, "Building the feature", "build"),
            ("User Review", "review", False, "Reviewing the build", "build_review"),
            ("User Review", "task", False, "Fixing what the build review found", "build_review"),
            ("Build", "task", True, "Building the changes from your feedback", "build"),
            ("User Review", "review", True, "Reviewing the changes from your feedback", "build_review"),
            ("Tasks", "create-tasks", True, "Updating the tasks after your feedback", "tasks"),
            ("Documentation", "verify-documentation", False, "Checking the documentation", "documentation"),
            ("Documentation", "task", False, "Fixing what the documentation review found", "documentation"),
            ("Feature Closed", "", False, "Checking the milestone before its release", None),
        ):
            with self.subTest(summary):
                self.stage(stage)
                activity.update(self.root, doing=doing)
                shutil.rmtree(os.path.join(self.root, ".workflow/reviews"), ignore_errors=True)
                if feedback:
                    reviews.start_recheck(self.root, "build")
                found = self.snapshot()
                self.assertEqual(found["summary"], summary)
                now = [step["id"] for step in found["steps"] if step["state"] == "current"]
                self.assertEqual(now, [current] if current else [])

    def test_the_parts_of_the_documentation(self):
        self.running("Documentation", doing="verify-documentation")
        events.emit(self.root, "stage.changed", {"from": "User Review", "to": "Documentation", "by": "skill"})

        def states(**doing):
            activity.update(self.root, **doing)
            return [one["state"] for one in self.snapshot()["parts"]]

        self.assertEqual(states(), ["current", "todo", "optional", "optional"])
        ran(self.root, "step", 180, step="verify-documentation")
        self.assertEqual(states(doing="review", round=1), ["done", "current", "optional", "optional"])
        for seconds in (120, 240):  # side by side, so they took 4 minutes together
            ran(self.root, "review", seconds, step="review-documentation", round=1)
        self.assertEqual(states(doing="task"), ["done", "done", "current", "optional"])
        ran(self.root, "task", 100)
        self.assertEqual(states(doing="review", round=2), ["done", "done", "done", "current"])
        found = self.snapshot()["parts"]
        self.assertEqual([one["seconds"] for one in found], [180, 240, 100, None])
        self.assertEqual(found[3]["usual"], {"low": 120, "high": 240})
        self.assertIn("[x] Check the documents", text.as_text(self.snapshot()))

    def release_check(self, *lines):
        self.running("Feature Closed", doing="look")
        plan = "".join(f"- [{looked}] {name} looked - [{fixed}] fixed\n" for name, looked, fixed in lines)
        self.write(".workflow/release-check/plan.md", f"# Release check\n\n{plan}")

    def test_the_parts_of_a_release_check(self):
        self.release_check(
            ("docs", "x", "x"), ("hunt-saves", "x", "x"), ("hunt-items", " ", " "), ("hunt-loot", " ", " ")
        )
        self.assertIsNone(self.snapshot()["estimate"], "nothing is known yet")
        looked(self.root, "docs", 300)
        looked(self.root, "hunt-saves")
        found = self.snapshot()
        names = [(one["name"], one["state"]) for one in found["parts"]]
        self.assertEqual(names[1:3], [("Bug hunt: saves", "done"), ("Bug hunt: items", "current")])
        self.assertEqual(names[-1], ("Final checks", "todo"))
        self.assertEqual(
            found["estimate"]["seconds"], 2 * 660 + 585, "two hunts, and checks as long as an average part"
        )
        self.assertIn("2 of 5 parts", text.as_text(found))
        self.assertIsNone(found["parts"][2]["usual"], "one hunt says too little")

    def test_a_pause_is_reported_with_its_end(self):
        self.running("Build", pause={"reason": "usage_limit", "until": "2026-01-01T17:50:00+00:00"})
        found = self.snapshot()
        self.assertEqual(found["state"], "paused")
        self.assertIn("It goes on at about 17:50", text.as_text(found))

    def test_work_that_was_cut_off(self):
        self.release_check(("docs", "x", "x"), ("hunt-items", " ", " "))
        events.emit(self.root, "pipeline.started", {"work": "release_check"})
        activity.begin(self.root, "r1", type="agent", step="hunt-look", look="hunt-items", doing="Running tests")
        self.assertEqual(self.snapshot()["state"], "running")
        os.remove(os.path.join(self.root, ".workflow/pipeline.lock"))
        found = self.snapshot()
        self.assertEqual((found["state"], found["cut_off"]["look"], found["active"]), ("cut_off", "hunt-items", []))
        for part in ("during: Bug hunt: items", "/release-check"):
            self.assertIn(part, text.as_text(found))
        cut_off.record(self.root)
        self.assertEqual(schema.event_problems(events.read(self.root)[-1]), [])
        self.assertEqual(self.snapshot()["state"], "idle", "it is told once")

    def test_the_window_prints_once_without_a_terminal(self):
        self.stage("Planning")
        requests.open_request(self.root, "approve_spec", "Something happened.")
        self.assert_window("Waiting for you", "► Planning", "Something happened.", "/plan-feature")

    def assert_window(self, *parts):
        path = os.path.join(harness.KIT, "status-window", "status_window.py")
        shown = subprocess.run(
            [sys.executable, path, "--root", self.root], capture_output=True, encoding="utf-8", check=False
        )
        self.assertEqual(shown.returncode, 0, shown.stderr)
        for part in parts:
            self.assertIn(part, shown.stdout)
        self.assertNotIn("\x1b", shown.stdout)

    def test_the_window_shows_the_release_check(self):
        self.release_check(("docs", "x", "x"), ("hunt-saves", "x", "x"), ("hunt-items", " ", " "))
        looked(self.root, "docs", 300)
        looked(self.root, "hunt-saves")
        looked(self.root, "hunt-saves", 1200)
        found = {"look": "hunt-saves", "findings": [], "breaks": {"tried": 9, "noticed": 8}}
        events.emit(self.root, "look.completed", found)
        activity.begin(self.root, "r1", type="agent", step="hunt-look", model="opus", attempt=1, doing="Running tests")
        self.assert_window(
            "Running", "2 of 4 parts done", "► Bug hunt: items", "usually 10 to 20 min", "left (",
            "Bug hunt saves: 0 findings, the tests noticed 8 of 9 breaks",
        )  # fmt: skip

    def test_a_request_is_who_is_next(self):
        for kind in requests.KINDS:
            opened = requests.open_request(self.root, kind, "Something happened.")
            self.assert_fits(opened, "request")
            found = self.snapshot()
            self.assertEqual((found["state"], found["request"]["id"]), ("needs_user", opened["id"]))
            self.assertIn("Action required", text.as_text(found))
        requests.close(self.root)
        self.assertEqual(self.snapshot()["state"], "idle")
        self.assertEqual(events.read(self.root)[-1]["type"], "request.closed")


class ReadingTest(StatusCase):
    """What the documentation promises of the commands that read."""

    def test_reading_changes_nothing_and_starts_no_agent(self):
        self.git_project()
        self.stage("Build")
        ran(self.root, "task", 60)
        folder = os.path.join(self.base, "bin")
        os.makedirs(folder)
        harness.fake_command(folder, "claude", "fake_claude.py")
        plan = os.path.join(self.base, "plan.json")
        harness.write(self.base, "plan.json", '[{"match": ""}]')

        def files():
            return {
                path: (os.stat(path).st_mtime_ns, os.stat(path).st_size)
                for place, _, names in os.walk(self.base)
                for path in (os.path.join(place, name) for name in names)
            }

        before = files()
        path = folder + os.pathsep + os.environ["PATH"]
        for command in (("status",), ("status", "--json"), ("events",), ("report",), ("report", "--json")):
            with self.subTest(command):
                result = self.workflow(*command, PATH=path, FAKE_CLAUDE_PLAN=plan, CLAUDE_UNATTENDED="1")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(files(), before)


class ReportTest(StatusCase):
    def test_a_feature_in_one_object(self):
        self.stage("Build")
        ran(self.root, "task", 100, task="task-01-a")
        for seconds in (60, 90):
            ran(self.root, "review", seconds, round=1)
        why = {"code": "unlisted_tests", "message": "the run changed tests", "tests": ["test_a"]}
        events.emit(self.root, "task.refused", {"task": "task-01-a", "title": "A", "attempt": 1, "attempts": 3, **why})
        ran(self.root, "task", 0, task="task-02-b", summary="Something else.")
        ran(self.root, "task", 0, task="task-01-a", summary="Put it back.")
        self.workflow("feedback", "--defects", "1", "--change-requests", "2")
        for passed in (10, 12):
            given = {"purpose": "task_check", "report": "x", "failed": 0, "skipped": 0, "failing": [], "problem": None}
            events.emit(self.root, "tests.finished", {**given, "passed": passed, "seconds": 1})
        whose, few = {"task": "task-01-a", "step": "build-task", "look": None}, {"added": 5, "removed": 2}
        commits = {
            "commits": [{"id": "a", "subject": "feat(a): B"}],
            "files": 1,
            "lines": {**dict.fromkeys(("code", "tests", "documents"), few)},
        }
        events.emit(self.root, "work.committed", {**whose, **commits})
        why = {"code": "needs_input", "message": "Which color?"}
        events.emit(self.root, "task.blocked", {"task": "task-01-a", "title": "A", **why})
        requests.open_request(self.root, "unblock_task", "Red or blue?")
        requests.open_request(self.root, "review_feature", "Look at it.")
        self.stage("Feature Closed")
        found = json.loads(self.workflow("report", "--json").stdout)
        self.assert_fits(found, "report")
        self.assertEqual(set(found), set(schema.load("report")["properties"]))
        self.assertEqual((found["name"], found["work"]["runs"]), ("feature-01-x", 5))
        self.assertLessEqual(found["work"]["seconds"], 101, "work side by side counts once")
        self.assertEqual(found["tokens"], {"input": 5, "cache_written": 10, "cache_read": 500, "output": 25})
        stops = [(one["task"], one["code"], one["message"]) for one in found["stops"]]
        self.assertEqual(stops, [("task-01-a", "needs_input", "Which color?")])
        self.assertEqual(found["refusals"][0]["tests"], ["test_a"])
        self.assertEqual(found["refusals"][0]["repair"], "Put it back.")
        self.assertEqual(found["feedback"], {"rounds": 1, "defects": 1, "gaps": 0, "change_requests": 2})
        self.assertEqual(found["tests"], {"before": 10, "after": 12, "suite_runs": 2})
        self.assertEqual((found["commits"], found["lines"]["tests"]), (1, few))
        self.assertEqual(found["lowest_free_memory_mb"], 4000)
        self.assertIn("Which color?", self.workflow("report", "feature-01-x").stdout)

    def test_a_release_check_since_the_last_feature(self):
        suite = {"purpose": "x", "report": "x", "failed": 0, "skipped": 0, "failing": [], "problem": None, "seconds": 1}
        self.stage("Build")
        events.emit(self.root, "tests.finished", {**suite, "passed": 10})
        self.stage("Feature Closed")
        looked(self.root, "hunt-old")
        events.emit(self.root, "stage.changed", {"from": "Close", "to": "Feature Closed", "by": "skill"})
        events.emit(self.root, "pipeline.started", {"work": "release_check", "versions": {}, "project": None})
        looked(self.root, "hunt-saves")
        for tried in (5, 7):
            events.emit(
                self.root, "look.completed", {"look": "a", "findings": [], "breaks": {"tried": tried, "noticed": 4}}
            )
        events.emit(self.root, "tests.finished", {**suite, "passed": 14})
        found = report.build(self.root, release_check=True)
        self.assertEqual(found["tests"], {"before": 10, "after": 14, "suite_runs": 1})
        self.assertEqual((found["name"], found["work"]["runs"]), ("milestone-01-y", 2))
        self.assertEqual(found["breaks"], {"tried": 12, "noticed": 8})
        self.assertIn("12 tried, 8 noticed", report.as_text(found))

    def feature(self, number, version, tasks, seconds, defects=None):
        """Logs a finished feature."""
        name = f"feature-{number:02d}-x.md"
        self.stage("Build", feature=name)
        events.emit(
            self.root, "pipeline.started", {"work": "feature", "versions": {"workflow": version}, "project": None}
        )
        for task in range(tasks):
            ran(self.root, "task", seconds, task=f"task-{task}")
            events.emit(self.root, "task.completed", {"task": f"task-{task}"})
        if defects is not None:
            events.emit(self.root, "feedback.received", {"defects": defects, "gaps": 0, "change_requests": 0})
        self.stage("Close", feature=name)
        events.emit(self.root, "stage.changed", {"from": "Documentation", "to": "Close", "by": "pipeline"})

    def test_all_features_by_version(self):
        with mock.patch.object(estimate, "worked", lambda runs: sum(one["data"]["seconds"] for one in runs)):
            self.feature(1, "0.1.0", 2, 120)
            for number, seconds, defects in ((2, 60, 0), (3, 120, 3), (4, 240, 1)):
                self.feature(number, "0.2.0", 4, seconds, defects)
            self.stage("Build", feature="feature-05-x.md")
            ran(self.root, "task", 60)
            found = report.overview(self.root)
        self.assert_fits(found, "overview")
        self.assertEqual(
            [one["name"][8:10] for one in found["features"]], ["01", "02", "03", "04"], "5 is not finished"
        )
        first, second = found["versions"]
        self.assertEqual((first["workflow"], first["features"]), ("0.1.0", 1))
        self.assertIsNone(first["typical"]["defects_found_by_user"], "never recorded is not none found")
        spread = {"median": 2.0, "low": 1.0, "high": 4.0, "features": 3}
        self.assertEqual(second["typical"]["minutes_per_task"], spread)
        self.assertEqual(second["typical"]["defects_found_by_user"]["high"], 3)
        shown = report.overview_text(found)
        for part in ("Workflow 0.2.0: 3 features", "2.0   (1.0 to 4.0, 3 features)", "a direction, not a result"):
            self.assertIn(part, shown)

    def test_feedback_needs_an_open_feature(self):
        self.stage("Feature Closed")
        self.assertEqual(self.workflow("feedback").returncode, 2)
        self.stage("User Review")
        self.assertEqual(self.workflow("feedback", "--gaps", "-1").returncode, 2)
        self.assertEqual(self.workflow("feedback", "--gaps", "1").returncode, 0)
        found = events.read(self.root, "feedback.received")
        self.assertEqual([one["data"]["gaps"] for one in found], [1])
        self.assertEqual(schema.event_problems(found[0]), [])

    def test_what_was_never_logged(self):
        for command in (("report",), ("report", "feature-09-z"), ("report", "--release-check"), ("report", "--all")):
            result = self.workflow(*command)
            self.assertEqual(result.returncode, 2)
            self.assertIn("The log holds no", result.stdout)


class EstimateTest(StatusCase):
    def test_it_follows_the_tasks_that_were_measured(self):
        self.assertEqual(estimate.seconds_per_unit(self.root), 15)
        events.emit(self.root, "task.completed", {"seconds": 1800, "size": 40, "measured": True})
        events.emit(self.root, "task.completed", {"seconds": 9, "size": 40, "measured": False})
        self.assertEqual(estimate.seconds_per_unit(self.root), 30)

    def test_a_task_counts_its_tests_and_files(self):
        task = Task("task-01-a", "", "", "", "", "test_a, test_b, test_a", "", "a.py, b.py", "To do")
        self.assertEqual(estimate.units(task), 7)

    def test_the_usual_time_needs_runs_that_did_their_work(self):
        ran(self.root, "review", 60)
        ran(self.root, "review", 5, outcome="failed")
        self.assertIsNone(estimate.usual(events.read(self.root), "review-build"))
        ran(self.root, "review", 200)
        self.assertEqual(estimate.usual(events.read(self.root), "review-build"), {"low": 60, "high": 200})

    def test_the_budget_counts_the_open_feature(self):
        self.stage("Build")
        ran(self.root, "task", 60)
        self.assertEqual(runner.tokens_used(self.root), 108)
        self.stage("Feature Closed")
        self.assertEqual(runner.tokens_used(self.root), 0)

    def test_the_memory_of_this_computer(self):
        total, free = desktop.memory_mb()
        self.assertGreater(total, free)
        self.assertGreater(free, 0)


class ReviewTest(StatusCase):
    def test_a_question_is_open_until_it_is_answered(self):
        self.question("spec")
        self.assertIn("r1-1 [minor] A", self.workflow("reviews", "spec").stdout)
        self.assertEqual(self.workflow("reviews", "spec", "answer", "r9-9", "x").returncode, 2)
        self.assertEqual(self.workflow("reviews", "spec", "answer", "r1-1", "The first.").returncode, 0)
        self.assertEqual(reviews.open_questions(self.root, "spec"), [])
        self.assertIn("Answered: The first.", self.workflow("reviews", "spec").stdout)

    def test_a_recheck_keeps_the_last_review(self):
        self.write(".workflow/spec.md", "old")
        self.question("spec")
        self.assertIn("spec-pass-1", self.workflow("reviews", "spec", "recheck").stdout)
        self.assertTrue(reviews.is_recheck(self.root, "spec"))
        self.assertEqual(reviews.rounds_done(self.root, "spec"), 0)
        self.assertIn("recheck.md", reviews.scope_note(self.root, "spec", 1))
        self.assertIn("spec-pass-2", reviews.start_recheck(self.root, "spec"))

    def test_a_recheck_compares_with_what_was_reviewed(self):
        self.write(".workflow/spec.md", "reviewed")
        reviews.finish(self.root, "spec", "clean")
        self.write(".workflow/spec.md", "changed first")
        for _ in range(2):  # also when the recheck is asked for twice
            reviews.start_recheck(self.root, "spec")
            self.assertEqual(self.read(".workflow/reviews/spec/recheck.md"), "reviewed")


if __name__ == "__main__":
    unittest.main()
