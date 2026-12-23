"""The parts the scenarios do not reach: logs under load, waits, adapters, publishing, the release check."""

import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

import harness

sys.path.insert(0, os.path.join(harness.KIT, "scripts"))
import desktop
import git_publish
import loop_log
import run_claude
import run_release_check
import task_check
from adapters import base, command
from task_list import Task


def log_many(root):
    """One writer among several."""
    for _ in range(25):
        loop_log.log_run(root, "x", "critic", "opus", "Reported")
        loop_log.update_status(root, step="x")


class Folder(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="gaw-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)


class LogTest(Folder):
    def test_parallel_writers_lose_no_row(self):
        with ProcessPoolExecutor(4) as pool:
            list(pool.map(log_many, [self.root] * 4))
        rows = list(csv.DictReader(io.StringIO(harness.read(self.root, ".workflow/logs/runs.csv"))))
        self.assertEqual(len(rows), 100)
        self.assertEqual({row["outcome"] for row in rows}, {"Reported"})
        self.assertEqual(json.loads(harness.read(self.root, ".workflow/logs/status.json"))["step"], "x")

    def test_the_log_keeps_its_latest_rows(self):
        path = os.path.join(self.root, "log.csv")
        for number in range(30):
            loop_log._append_row(path, {"n": number}, 10)
        rows = harness.read(self.root, "log.csv").splitlines()
        self.assertEqual((rows[0], rows[-1]), ('"n"', '"29"'))
        self.assertLessEqual(len(rows), 12)

    def test_the_estimate_follows_the_timed_tasks(self):
        self.assertEqual(loop_log.seconds_per_unit(self.root), 15)
        loop_log.log_task_time(self.root, "task-01-a", 40, 1800)
        self.assertEqual(loop_log.seconds_per_unit(self.root), 30)


class RunnerTest(unittest.TestCase):
    def test_the_wait_ends_two_minutes_after_the_reset(self):
        at = datetime(2026, 1, 1, 16, 0)
        self.assertEqual(run_claude.usage_wait_seconds("limit - resets 5:50pm", at), 110 * 60 + 120)
        self.assertEqual(run_claude.usage_wait_seconds("resets 1am", datetime(2026, 1, 1, 23, 0)), 2 * 3600 + 120)

    def test_an_unclear_or_far_reset_waits_the_fallback(self):
        at = datetime(2026, 1, 1, 16, 0)
        self.assertEqual(run_claude.usage_wait_seconds("limit reached", at), 1800)
        self.assertEqual(run_claude.usage_wait_seconds("resets 3pm", at), 1800)

    def test_only_a_running_process_has_a_name(self):
        self.assertIn("py", desktop.process_name(os.getpid()))
        ended = subprocess.Popen([sys.executable, "-c", ""])
        ended.wait()
        self.assertEqual(desktop.process_name(ended.pid), "")


class PublishTest(unittest.TestCase):
    def plan(self, line, current):
        operation, name, *flags = line.split()
        options = git_publish.argparse.Namespace(
            operation=operation, name=name, no_ff="--no-ff" in flags, message="", set_upstream="--set-upstream" in flags
        )
        try:
            return git_publish.plan(options, current)
        except git_publish.Refused:
            return None

    def test_the_workflow_merges_are_allowed(self):
        for name, current in (
            ("feature-01-x", "milestone-01-y"), ("milestone-01-y", "main"),
            ("main", "milestone-01-y"), ("milestone-01-y", "feature-01-x"),
        ):  # fmt: skip
            self.assertEqual(self.plan(f"merge {name}", current), ["merge", name])

    def test_every_other_merge_is_refused(self):
        for name, current in (
            ("feature-01-x", "main"),
            ("main", "feature-01-x"),
            ("feature-01-x", "feature-02-z"),
            ("topic", "main"),
            ("milestone-01-y", ""),
        ):
            self.assertIsNone(self.plan(f"merge {name}", current), (name, current))

    def test_a_feature_branch_is_pushed_only_at_creation(self):
        self.assertIsNone(self.plan("push feature-01-x", "feature-01-x"))
        self.assertEqual(
            self.plan("push feature-01-x --set-upstream", "feature-01-x"), ["push", "-u", "origin", "feature-01-x"]
        )
        self.assertEqual(self.plan("push main", "main"), ["push", "origin", "main"])
        self.assertIsNone(self.plan("push --force", "main"))

    def test_a_branch_that_is_not_a_feature_or_milestone_is_never_deleted(self):
        self.assertIsNone(self.plan("delete-remote main", "main"))
        self.assertIsNone(self.plan("push-tag latest", "main"))


class JunitTest(Folder):
    def result(self, xml):
        harness.write(self.root, "r.xml", xml)
        return base.read_junit(os.path.join(self.root, "r.xml"), "log")

    def test_nested_suites_are_counted_once(self):
        xml = '<testsuites tests="2"><testsuite tests="2"><testsuite name="a" tests="2"><testcase name="x"/><testcase name="y"/></testsuite></testsuite></testsuites>'
        self.assertEqual(self.result(xml), base.SuiteResult(2, ""))

    def test_an_error_is_a_failure(self):
        self.assertIn(
            "a :: x",
            self.result('<testsuite name="a" tests="1"><testcase name="x"><error/></testcase></testsuite>').problem,
        )

    def test_no_tests_and_no_report_are_failures(self):
        self.assertIn("Zero tests", self.result('<testsuites><testsuite tests="0"/></testsuites>').problem)
        self.assertIn("wrote no JUnit", base.read_junit(os.path.join(self.root, "none.xml"), "log").problem)


class CommandAdapterTest(Folder):
    """The same loop checks on a Python project: nothing in them is about Godot."""

    BEFORE = "def helper():\n    return 1\n\n\ndef test_a():\n    assert helper()\n"

    def changes(self, after, tests, config):
        harness.write(self.root, "tests/test_x.py", self.BEFORE)
        harness.git(self.root, "init", "-q")
        harness.git(self.root, "add", "-A")
        harness.git(self.root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "start")
        harness.write(self.root, "tests/test_x.py", after)
        task = Task("task-01-a", "g", "", "", "", tests, "", "", "To do")
        adapter = command.Adapter(self.root, {"test": ["pytest"], **config})
        return task_check.protected_test_changes(self.root, adapter, task, ["tests/test_x.py"])

    def test_an_unlisted_test_is_protected(self):
        weaker = self.BEFORE.replace("assert helper()", "pass")
        split = {"test_function": r"def\s+(\w+)\s*\("}
        self.assertEqual(len(self.changes(weaker, "test_b", split)), 1)

    def test_a_new_test_beside_it_is_fine(self):
        split = {"test_function": r"def\s+(\w+)\s*\("}
        self.assertEqual(self.changes(self.BEFORE + "\n\ndef test_b():\n    pass\n", "test_b", split), [])

    def test_a_file_that_cannot_be_split_is_protected_whole(self):
        self.assertEqual(len(self.changes(self.BEFORE + "#\n", "test_b", {})), 1)

    def test_a_task_may_name_the_file(self):
        self.assertEqual(self.changes(self.BEFORE + "#\n", "tests/test_x.py", {}), [])


class ReleaseCheckTest(unittest.TestCase):
    """The release check end to end, on the Godot adapter with a fake engine."""

    PLAN = "- [ ] duplication looked - [ ] fixed\n"

    def test_it_looks_checks_and_finishes(self):
        looked = "- [x] duplication looked - [ ] fixed\n"
        answer = {
            "match": "Step: duplication-look",
            "do": [
                {"write": ".workflow/release-check/plan.md", "text": looked},
                {"write": ".workflow/release-check/duplication.md", "text": "- F1 minor. Status: dropped\n"},
            ],
            "result": "RELEASE_STEP_DONE duplication-look",
        }
        result, box = self.run_check([answer])
        self.assertIn("LOOP_RESULT: ready", result.stdout, result.stdout + result.stderr)
        self.assertIn("Status: Passed", harness.read(box.root, ".workflow/release-check/checks.md"))
        self.assertIn("a clean clone", harness.read(box.root, ".workflow/release-check/checks.md"))

    def test_a_claim_the_files_do_not_show_stops_it(self):
        answer = {"match": "Step: duplication-look", "result": "RELEASE_STEP_DONE duplication-look"}
        result, box = self.run_check([answer])
        self.assertEqual(result.returncode, 1)
        self.assertIn("do not show it", harness.read(box.root, ".workflow/release-check/handoff-note.md"))

    def run_check(self, answers):
        box = harness.Sandbox(
            {
                "run": "release", "node": "Implementation Done", "branch": "milestone-01-y",
                "files": {".workflow/release-check/plan.md": self.PLAN}, "claude": answers,
            }
        )  # fmt: skip
        self.addCleanup(box.close)
        command_line = [sys.executable, os.path.join(box.root, "scripts", "run_release_check.py")]
        result = subprocess.run(
            command_line,
            cwd=box.root,
            env=box.environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        return result, box

    def test_the_clone_is_never_in_the_repository(self):
        self.assertFalse(run_release_check.ReleaseCheck("/x/y").clone.startswith("/x"))


class RunTestsScriptTest(unittest.TestCase):
    """The command the skills use, on the Godot adapter with a fake engine."""

    def setUp(self):
        self.box = harness.Sandbox({"files": {}, "claude": []})
        self.addCleanup(self.box.close)

    def script(self, name, *arguments):
        command_line = [sys.executable, os.path.join(self.box.root, "scripts", name), *arguments]
        result = subprocess.run(
            command_line, cwd=self.box.root, env=self.box.environment(), capture_output=True, text=True, check=False
        )
        return result.returncode, result.stdout.splitlines()[-1]

    def test_the_whole_suite_some_files_and_one_test_run(self):
        for arguments in ((), ("tests/test_a.gd",), ("--name", "test_old"), ("tests/test_a.gd", "--name", "test_old")):
            with self.subTest(arguments):
                self.assertEqual(self.script("run_tests.py", *arguments), (0, "TESTS_RESULT: green tests=5"))

    def test_red_and_a_missing_file_are_told_apart(self):
        self.assertEqual(self.script("run_tests.py", "tests/none.gd"), (2, "TESTS_RESULT: setup-failure tests=0"))
        harness.write(self.box.root, "src/b.gd", "# SUITEBAD LINTBAD\n")
        self.assertEqual(self.script("run_tests.py"), (1, "TESTS_RESULT: red tests=5"))
        self.assertEqual(self.script("run_lint.py", "src/b.gd"), (1, "LINT_RESULT: problems"))
        self.assertEqual(self.script("run_lint.py", "src/a.gd"), (0, "LINT_RESULT: clean"))

    def test_the_lock_is_told_apart(self):
        self.assertEqual(self.script("check_lock.py")[1], "")
        harness.write(self.box.root, ".workflow/loop.lock", "pid=999999\n")
        self.assertEqual(self.script("check_lock.py")[1], "pid=999999")


if __name__ == "__main__":
    unittest.main()
