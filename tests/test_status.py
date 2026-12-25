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

from workflow.core import reviews, schema
from workflow.core.tasks import Task
from workflow.reporting import activity, estimate, events, requests, status, text


def write_many(root):
    """One writer among several."""
    for _ in range(25):
        events.emit(root, "run.started", {"label": "x"})
        activity.update(root, step="x")


class StatusCase(ProjectTest):
    def assert_fits(self, value, name):
        self.assertEqual(schema.problems(value, schema.load(name)), [])


class EventTest(StatusCase):
    def test_every_event_fits_the_schema(self):
        self.stage("Build")
        for name in events.TYPES:
            event = events.emit(self.root, name, {})
            self.assert_fits(event, "event")
            self.assertEqual((event["stage"], event["feature"]), ("Build", "feature-01-x"))
        self.assertEqual([event["type"] for event in events.read(self.root)], list(events.TYPES))
        self.assertEqual(list(events.TYPES), schema.load("event")["properties"]["type"]["enum"])

    def test_writers_side_by_side_lose_nothing(self):
        with ProcessPoolExecutor(4) as pool:
            list(pool.map(write_many, [self.root] * 4))
        self.assertEqual(len(events.read(self.root, "run.started")), 100)
        self.assertEqual(activity.read(self.root)["step"], "x")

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
    def test_a_folder_with_nothing_in_it(self):
        found = status.snapshot(self.root)
        self.assert_fits(found, "status")
        self.assertEqual((found["state"], found["stage"], found["tasks"]), ("idle", "", []))
        self.assertIn("not started", text.as_text(found))

    def test_work_that_runs(self):
        self.git_project()
        self.stage("Build")
        self.write(
            ".workflow/tasks.md",
            "### task-01-a: First\n- Tests: test_x\n- Code files: a.py\n- Status: Done\n\n"
            "### task-02-b: Second\n- Tests: test_y, test_z\n- Code files: b.py\n- Status: In progress\n",
        )
        self.write(".workflow/pipeline.lock", f"{os.getpid()}\n")
        now = events.now()
        activity.update(
            self.root, activity="task-02: Second", step="Running tests", task="task-02-b", task_started=now,
            run_label="task-02-b", run_kind="task", run_model="sonnet", run_started=now, run_attempt=1,
        )  # fmt: skip
        printed = self.workflow("status", "--json").stdout
        found = json.loads(printed)
        self.assert_fits(found, "status")
        self.assertEqual((found["project"], found["state"]), ("Test", "running"))
        self.assertEqual(found["progress"], {"done": 1, "total": 2, "percent": 50})
        self.assertAlmostEqual(found["estimate"]["seconds"], 90, delta=5)
        shown = text.as_text(found)
        for part in ("Test / feature-01-x", "1 of 2 tasks", "task-02: Second", "Running tests", "Nothing needs you."):
            self.assertIn(part, shown)

    def test_the_phase_tells_the_same_stage_apart(self):
        self.git_project()
        self.write(".workflow/pipeline.lock", f"{os.getpid()}\n")
        for stage, doing, feedback, phase, current in (
            ("Build", "task", False, "Building the feature", "Build"),
            ("User Review", "review", False, "Reviewing the build", "Build Review"),
            ("User Review", "task", False, "Fixing what the build review found", "Build Review"),
            ("Build", "task", True, "Building the changes from your feedback", "Build"),
            ("User Review", "review", True, "Reviewing the changes from your feedback", "Build Review"),
            ("Tasks", "create-tasks", True, "Updating the tasks after your feedback", "Tasks"),
            ("Documentation", "verify-documentation", False, "Checking the documentation", "Documentation"),
            ("Documentation", "task", False, "Fixing what the documentation review found", "Documentation"),
            ("Feature Closed", "", False, "Checking the milestone before its release", None),
        ):
            with self.subTest(phase):
                self.stage(stage)
                activity.update(self.root, doing=doing)
                shutil.rmtree(os.path.join(self.root, ".workflow/reviews"), ignore_errors=True)
                if feedback:
                    reviews.start_recheck(self.root, "build")
                found = status.snapshot(self.root)
                self.assert_fits(found, "status")
                self.assertEqual(found["phase"], phase)
                now = [step["name"] for step in found["steps"] if step["status"] == "current"]
                self.assertEqual(now, [current] if current else [])

    def test_a_pause_is_reported_with_its_end(self):
        self.write(".workflow/pipeline.lock", f"{os.getpid()}\n")
        activity.update(self.root, waiting={"reason": "usage_limit", "until": "2026-01-01T17:50:00+00:00"})
        found = status.snapshot(self.root)
        self.assert_fits(found, "status")
        self.assertIn("It goes on at about 17:50", text.as_text(found))

    def test_the_window_prints_once_without_a_terminal(self):
        self.stage("Planning")
        requests.open_request(self.root, "approve_spec", "Something happened.")
        path = os.path.join(harness.KIT, "status-window", "status_window.py")
        shown = subprocess.run(
            [sys.executable, path, "--root", self.root], capture_output=True, encoding="utf-8", check=False
        )
        self.assertEqual(shown.returncode, 0, shown.stderr)
        for part in ("Waiting for you", "► Planning", "Something happened.", "/plan-feature"):
            self.assertIn(part, shown.stdout)
        self.assertNotIn("\x1b", shown.stdout)

    def test_a_request_is_who_is_next(self):
        for kind in requests.KINDS:
            opened = requests.open_request(self.root, kind, "Something happened.")
            self.assert_fits(opened, "request")
            found = status.snapshot(self.root)
            self.assert_fits(found, "status")
            self.assertEqual((found["state"], found["request"]["id"]), ("waiting", opened["id"]))
            self.assertIn("Action required", text.as_text(found))
        requests.close(self.root)
        self.assertEqual(status.snapshot(self.root)["state"], "idle")
        self.assertEqual(events.read(self.root)[-1]["type"], "request.closed")


class EstimateTest(StatusCase):
    def test_it_follows_the_tasks_that_were_timed(self):
        self.assertEqual(estimate.seconds_per_unit(self.root), 15)
        events.emit(self.root, "task.completed", {"seconds": 1800, "units": 40, "timed": True})
        events.emit(self.root, "task.completed", {"seconds": 9, "units": 40, "timed": False})
        self.assertEqual(estimate.seconds_per_unit(self.root), 30)

    def test_a_task_counts_its_tests_and_files(self):
        task = Task("task-01-a", "", "", "", "", "test_a, test_b, test_a", "", "a.py, b.py", "To do")
        self.assertEqual(estimate.units(task), 7)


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
