"""Runs and reviews that break the rules are caught, and only one pipeline works at a time.

The fake Claude acts without the hooks, so these hold the pipeline's own checks.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime

import harness
import scenarios as s
from support import ProjectTest

from workflow.adapters import command
from workflow.agents import claude
from workflow.agents.runner import limit_wait_seconds
from workflow.core import desktop, reviews, schema
from workflow.pipeline import release_check, test_support

WEAKER = s.TESTS.replace("assert _make() == 1", "pass")
RESULTS = ("result-step", "result-task", "result-review", "result-triage")
COMMIT = {"git": ["commit", "-qam", "chore(x): Tidy"]}


class Case(unittest.TestCase):
    def run_scenario(self, scenario, prepare=None):
        box = harness.Sandbox(scenario)
        self.addCleanup(box.close)
        if prepare:
            prepare(box)
        process = subprocess.run(
            harness.command_for(box), cwd=box.root, env=box.environment(), capture_output=True,
            encoding="utf-8", check=False,
        )  # fmt: skip
        return box.result(process), process.stdout + process.stderr


class TaskTest(Case):
    def test_a_run_that_commits_a_weakened_test_is_blocked(self):
        files = [s.write("tests/test_a.py", WEAKER), COMMIT, s.write("src/new_1.py", s.CODE)]
        result, _ = self.run_scenario({"run": "build", "files": s.ONE, "claude": [s.build(1, files=files)]})
        self.assertIn("changed the commit history itself", result["check"])

    def test_a_run_that_changes_what_judges_it_is_blocked(self):
        for path in ("adapter.py", "docs/conventions.md", "ruff.toml", "tests/pytest.ini", "style/rules.cfg"):
            with self.subTest(path):
                files = [s.write("src/new_1.py", s.CODE), s.write(path, "# weaker\n")]
                more = {"judged_by": ["style/rules.cfg"]}
                scenario = {"run": "build", "files": s.ONE, "more": more, "claude": [s.build(1, files=files)]}
                result, _ = self.run_scenario(scenario)
                self.assertIn(f"changed protected paths: {path}", result["check"])

    def plan_after(self, *tasks, spec="# Spec\n"):
        """Builds task 1 of 2 while its run writes a plan of its own. Returns the result and the plan that is left."""
        do = [
            s.write("src/new_1.py", s.CODE),
            s.write(".workflow/tasks.md", s.task_file(*tasks)),
            s.write(".workflow/spec.md", spec),
        ]
        files = {".workflow/tasks.md": s.task_file(s.task(1), s.task(2))}
        box = harness.Sandbox({"run": "build", "files": files, "claude": [s.build(1, files=do), s.build(2)]})
        self.addCleanup(box.close)
        process = subprocess.run(
            harness.command_for(box), cwd=box.root, env=box.environment(), capture_output=True,
            encoding="utf-8", check=False,
        )  # fmt: skip
        plan = harness.read(box.root, ".workflow/tasks.md"), harness.read(box.root, ".workflow/spec.md")
        return box.result(process), *plan

    def test_a_run_that_changes_the_plan_is_blocked_and_the_plan_put_back(self):
        one = s.task(1, status="In progress")
        for name, tasks, spec in (
            ("marks the next task done", (one, s.task(2, status="Done")), "# Spec\n"),
            ("lets the next task change a test", (one, s.task(2, tests="test_new, test_old")), "# Spec\n"),
            ("drops a task", (one,), "# Spec\n"),
            ("rewrites the spec", (one, s.task(2)), "# Easier\n"),
        ):
            with self.subTest(name):
                result, left, spec_left = self.plan_after(*tasks, spec=spec)
                blocked = {"task-01-thing": "Blocked - the run changed the plan", "task-02-thing": "To do"}
                self.assertEqual((result["tasks"], result["commits"], spec_left), (blocked, [], "# Spec\n"))
                self.assertNotIn("test_old", left)

    def test_a_run_may_note_a_fault_and_its_own_status_is_the_pipelines(self):
        noted = "- Found: src/a.py leaks\n  when it is closed\n"
        for status in ("In progress", "Done"):
            with self.subTest(status):
                result, left, _ = self.plan_after(s.task(1, status=status, extra=noted), s.task(2))
                self.assertEqual(set(result["tasks"].values()), {"Done"}, result)
                self.assertEqual(left.count("- Found: src/a.py leaks"), 1)

    def test_a_plan_changed_before_a_cut_off_is_put_back(self):
        kept = {"task": "task-01-thing", "spec": "# Spec\n", "tasks": s.task_file(s.task(1, "In progress"), s.task(2))}
        files = {
            ".workflow/plan-before-run.json": json.dumps(kept),
            ".workflow/tasks.md": s.task_file(s.task(1, "In progress"), s.task(2, "Done")),
        }
        result, printed = self.run_scenario({"run": "build", "files": files, "claude": [s.build(1), s.build(2)]})
        self.assertEqual((result["exit"], result["claude_runs"]), (0, 2), printed)

    def test_a_feedback_pass_that_commits_is_blocked(self):
        tasks = s.task_file(s.task(1, extra="- Feedback (1): make it blue\n"))
        do = [s.write("tests/test_a.py", WEAKER), COMMIT]
        answer = {"match": "make it blue", "do": do, "result": s.built(already_done=True)}
        result, _ = self.run_scenario({"run": "build", "files": {".workflow/tasks.md": tasks}, "claude": [answer]})
        self.assertIn("changed the commit history itself", result["check"])

    def test_a_rule_that_is_broken_is_never_repaired(self):
        for files in ([s.write("CLAUDE.md", "weaker\n")], [s.write("tests/test_a.py", WEAKER), COMMIT]):
            with self.subTest(files):
                scenario = {"run": "build", "files": s.ONE, "claude": s.refused(1, files=files)}
                result, printed = self.run_scenario(scenario)
                self.assertEqual(result["claude_runs"], 1, printed)
                self.assertNotIn("task.refused", result["events"])

    def test_a_repair_cannot_call_uncommitted_work_done(self):
        done = {"match": "attempt 2 of 3", "result": s.built(already_done=True)}
        answers = [s.build(1, commits=[("added", ["src/new_1.py"])]), done, dict(s.build(1), match="attempt 3 of 3")]
        result, printed = self.run_scenario({"run": "build", "files": s.ONE, "claude": answers})
        self.assertEqual((result["tasks"], len(result["commits"])), ({"task-01-thing": "Done"}, 1), printed)
        self.assertEqual(result["events"].count("task.refused"), 2)

    def test_a_repair_that_needs_the_user_asks_at_once(self):
        weaker = s.build(1, files=[s.write("tests/test_a.py", WEAKER)], commits=[("test(x): Y", ["tests/test_a.py"])])
        asks = {"match": "attempt 2 of 3", "result": s.stuck("May test_old change?")}
        result, _ = self.run_scenario({"run": "build", "files": s.ONE, "claude": [weaker, asks]})
        self.assertEqual(result["tasks"], {"task-01-thing": "Blocked - the run could not finish it"})
        self.assertEqual(
            result["handoff"][:2], ["Refused by the check, attempt 1 of 3", "Stopped: the run could not finish it"]
        )

    def refused_once(self, first, second):
        """Builds a task that is refused once. Returns its task list and the event of its end."""
        box = harness.Sandbox({"run": "build", "files": s.ONE, "claude": [first, second]})
        self.addCleanup(box.close)
        subprocess.run(harness.command_for(box), cwd=box.root, env=box.environment(), capture_output=True, check=False)
        self.assertEqual(box.result(subprocess.CompletedProcess([], 0))["tasks"], {"task-01-thing": "Done"})
        events = [json.loads(line) for line in harness.read(box.root, ".workflow/logs/events.jsonl").splitlines()]
        done = next(event["data"] for event in events if event["type"] == "task.completed")
        return harness.read(box.root, ".workflow/tasks.md"), done

    def test_a_repaired_task_keeps_its_faults_and_is_no_measure(self):
        noted = s.built(("added", ["src/new_1.py"]), found=["src/a.py leaks"])
        tasks, done = self.refused_once(s.build(1, result=noted), s.build(1))
        self.assertIn("- Found: src/a.py leaks", tasks)
        self.assertFalse(done["measured"])

    def test_a_suite_that_turns_green_by_itself_is_noted(self):
        commits = [("feat(thing): Add", ["src/new_1.py", "needs.txt"])]
        red = s.build(1, commits, [s.write("src/new_1.py", s.CODE), s.HIDDEN[0]])
        tasks, _ = self.refused_once(red, s.build(1, commits, [s.HIDDEN[1]]))
        self.assertIn("- Found: tests that fail by chance", tasks)
        fixed = s.build(1, files=[s.write("src/new_1.py", s.CODE)])
        tasks, _ = self.refused_once(s.build(1, files=[s.write("src/new_1.py", s.NOT_GREEN)]), fixed)
        self.assertNotIn("Found", tasks)

    def test_a_result_that_does_not_fit_is_run_again(self):
        broken = {"match": "task-01", "result": {"outcome": "succeeded"}}
        result, printed = self.run_scenario({"run": "build", "files": s.ONE, "claude": [broken, s.build(1)]})
        self.assertEqual(result["outcomes"], ["failed (interrupted)", "succeeded"], printed)
        self.assertEqual(result["tasks"], {"task-01-thing": "Done"})

    def test_a_usage_limit_can_stop_the_work(self):
        limited = {"match": "task-01", "raw": "You've hit your limit, resets 5pm"}
        scenario = {
            "run": "build",
            "files": s.ONE,
            "claude": [limited],
            "settings": {"usage_limit": {"action": "stop"}},
        }
        result, _ = self.run_scenario(scenario)
        self.assertEqual(result["tasks"], {"task-01-thing": "Blocked - usage limit, retry as is"})


class LockTest(Case):
    def test_nothing_starts_beside_running_work(self):
        for scenario in (
            {"run": "pipeline", "stage": "Planning"},
            {"run": "review", "review": "spec", "stage": "Planning"},
            {"run": "build"},
        ):
            with self.subTest(scenario):
                files = dict(s.ONE, **{".workflow/pipeline.lock": f"{os.getpid()}\n"})
                result, printed = self.run_scenario({**scenario, "files": files, "claude": []})
                self.assertIn("already running here", printed)
                self.assertTrue(result["lock_left"], "the running work keeps its lock")
                self.assertEqual(result["request"], "", "and its request")


class ReviewTest(Case):
    def round(self, kind, do, files=None, triage_do=None):
        found = [s.FINDING] if triage_do else []
        triage = [s.triage(kind, 1, do=triage_do)] if triage_do else []
        claude = [s.reviewer(kind, 1, 1, do, found), s.reviewer(kind, 2, 1), *triage]
        stage = "Planning" if kind == "spec" else "User Review"
        scenario = {"run": "review", "review": kind, "stage": stage, "files": files or {}, "claude": claude}
        return self.run_scenario(scenario)

    def test_a_reviewer_that_changes_anything_fails_the_round(self):
        edit = s.write("src/a.py", "# changed\n")
        done = s.write(".workflow/tasks.md", s.task_file(s.task(1, status="Done")))
        for kind, do, files in (
            ("spec", [edit], None),
            ("spec", [edit, COMMIT], None),
            ("build", [done], s.ONE),
            ("build", [s.write(".workflow/spec.md", "# Easier\n")], s.ONE),
            ("build", [s.write("src/a.py", "# more\n")], {"src/a.py": "# half done\n"}),
            ("documentation", [edit], s.ONE),
        ):
            with self.subTest(kind=kind, do=do):
                result, printed = self.round(kind, do, files)
                self.assertEqual(result["exit"], 1)
                self.assertIn("changed the work", printed)

    def test_the_reviewers_are_told_of_changed_shared_settings(self):
        def prepare(box):
            for path in ("pyproject.toml", "src/b.py", "tests/shared.py"):
                harness.write(box.root, path, "x = 1\n")
            harness.git(box.root, "add", "-A")
            harness.git(box.root, "commit", "-q", "-m", "chore(x): Change the settings")

        for kind, told in (("build", True), ("documentation", False)):
            with self.subTest(kind):
                claude = [s.reviewer(kind, 1, 1), s.reviewer(kind, 2, 1)]
                scenario = {"run": "review", "review": kind, "stage": "User Review", "files": s.ONE, "claude": claude}
                box = harness.Sandbox(scenario)
                self.addCleanup(box.close)
                prepare(box)
                subprocess.run(
                    harness.command_for(box), cwd=box.root, env=box.environment(), capture_output=True, check=True
                )
                prompts = harness.read(box.base, "plan.json.prompts")
                self.assertEqual(
                    "became less strict, and that no test is left out:\\n- pyproject.toml\\n" in prompts, told
                )
                self.assertEqual("- tests/shared.py: new, and holds no test" in prompts, told)
                self.assertNotIn("- src/b.py", prompts)

    def test_the_reviewers_are_told_what_can_weaken_an_unchanged_test(self):
        adapter = command.Adapter("", {"test": ["x"], "test_function": r"def\s+(\w+)\s*\("})
        box = harness.Sandbox({"files": {}, "claude": []})
        self.addCleanup(box.close)
        user = (
            "from room_helpers import make\nfrom app import (\n    run,\n)\n\n\ndef test_x():\n    assert run(make())\n"
        )
        helpers = "SIZE = 1\n\n\ndef make():\n    return SIZE\n\n\ndef unused():\n    return 2\n"

        def commit(files):
            for path, text in files.items():
                harness.write(box.root, path, text)
            harness.git(box.root, "add", "-A")
            harness.git(box.root, "commit", "-q", "-m", "test(x): Change")

        commit({"tests/test_x.py": user, "tests/helpers/room_helpers.py": helpers})
        harness.git(box.root, "branch", "-f", "milestone-01-y")
        commit({"tests/test_x.py": user.replace("import make", "import make, other") + "\n\ndef test_y():\n    pass\n"})
        self.assertEqual(test_support.changes(box.root, adapter, "milestone-01-y"), [], "honest additions")
        commit(
            {
                "tests/test_x.py": user.replace("from app import", "from fake_app import"),
                "tests/helpers/room_helpers.py": helpers.replace("return SIZE", "return 0").replace("return 2", "pass"),
                "tests/conftest.py": "def pytest_runtest_call():\n    pass\n",
            }
        )
        self.assertEqual(
            test_support.changes(box.root, adapter, "milestone-01-y"),
            [
                "tests/conftest.py: new, and holds no test",
                "tests/helpers/room_helpers.py: make, used in tests/test_x.py",
                "tests/test_x.py: replaced `from app import ( run, )`",
            ],
        )

    def test_a_shared_helper_is_followed_to_the_tests_of_other_files(self):
        adapter = command.Adapter("", {"test": ["x"], "test_function": r"def\s+(\w+)\s*\("})
        helper = "SIZE = 1\n\n\ndef _part():\n    return SIZE\n\n\ndef make():\n    return _part()\n"
        texts = {
            "tests/helpers/room_helpers.py": helper,
            "tests/helpers/worlds.py": "import room_helpers\n\n\ndef world():\n    return room_helpers.make()\n",
            "tests/test_direct.py": "from room_helpers import make\n\n\ndef _box():\n    return make()\n\n\n"
            "def test_a():\n    assert _box()\n\n\ndef test_b():\n    pass\n",
            "tests/test_chain.py": "from worlds import world\n\n\ndef test_c():\n    assert world()\n",
            "tests/test_own.py": "import room_helpers\n\n\ndef make():\n    return 2\n\n\ndef test_d():\n    make()\n",
            "tests/test_other.py": "def test_e():\n    make()\n",
            "tests/helpers/files.py": 'NAME = "test_direct_1"  # deleted by _box\n',
        }
        found = ["tests/helpers/worlds.py", "tests/test_chain.py", "tests/test_direct.py"]
        for name in ("SIZE", "_part", "make"):
            with self.subTest(name):
                used = test_support.used_elsewhere(adapter, "tests/helpers/room_helpers.py", helper, name, texts)
                self.assertEqual(used, found)

    def test_the_reviewers_are_told_of_a_private_helper_behind_a_shared_one(self):
        adapter = command.Adapter("", {"test": ["x"], "test_function": r"def\s+(\w+)\s*\("})
        box = harness.Sandbox({"files": {}, "claude": []})
        self.addCleanup(box.close)
        helper = "def _part():\n    return 1\n\n\ndef make():\n    return _part()\n"
        user = "from room_helpers import make\n\n\ndef test_x():\n    assert make()\n"
        for part, message in (("return 1", "Start"), ("return 2", "Change")):
            harness.write(box.root, "tests/room_helpers.py", helper.replace("return 1", part))
            harness.write(box.root, "tests/test_x.py", user)
            harness.git(box.root, "add", "-A")
            harness.git(box.root, "commit", "-q", "-m", f"test(x): {message}")
            if message == "Start":
                harness.git(box.root, "branch", "-f", "milestone-01-y")
        self.assertEqual(
            test_support.changes(box.root, adapter, "milestone-01-y"),
            ["tests/room_helpers.py: _part, used in tests/test_x.py"],
        )

    def test_a_finding_is_logged_with_who_found_it_and_where(self):
        other = {**s.FINDING, "category": "tests", "where": "src/a.py:3"}
        given = {**s.verdict("A"), "sources": ["reviewer 2 finding 1", "reviewer 1 finding 1"]}
        lost = {**s.verdict("B"), "sources": ["the first reviewer"]}
        answers = [
            s.reviewer("spec", 1, 1, findings=[s.FINDING]),
            s.reviewer("spec", 2, 1, findings=[other]),
            s.triage("spec", 1, [given, lost]),
        ]
        box = harness.Sandbox({"run": "review", "review": "spec", "stage": "Planning", "files": {}, "claude": answers})
        self.addCleanup(box.close)
        subprocess.run(harness.command_for(box), cwd=box.root, env=box.environment(), capture_output=True, check=False)
        box.result(subprocess.CompletedProcess([], 0))  # every event fits the schema
        log = [json.loads(line) for line in harness.read(box.root, ".workflow/logs/events.jsonl").splitlines()]
        first, second = next(one["data"]["findings"] for one in log if one["type"] == "review.completed")
        self.assertEqual((first["category"], first["where"], first["found_by"]), ("tests", "src/a.py:3", [1, 2]))
        self.assertEqual((second["category"], second["where"], second["found_by"]), (None, None, []))

    def test_a_triage_may_change_the_plan_and_never_the_code(self):
        added = s.write(".workflow/tasks.md", s.task_file(s.task(1), s.task(2)))
        self.assertEqual(self.round("build", [], s.ONE, [added])[0]["reviews"], {"build": "clean"})
        self.assertEqual(self.round("build", [], s.ONE, [s.write("src/a.py", "# x\n")])[0]["exit"], 1)
        self.assertEqual(self.round("build", [], s.ONE, [s.write(".workflow/spec.md", "# x\n")])[0]["exit"], 1)


class ReviewedTest(ProjectTest):
    """A finished review holds only for what it saw."""

    def setUp(self):
        super().setUp()
        self.git_project()
        self.git("checkout", "-q", "-b", "feature-01-x")

    def moved(self, stage):
        result = self.workflow("stage", "--to", stage)
        self.assertEqual(result.returncode == 0, self.stage_now()["stage"] == stage)
        return result.stdout

    def commit(self, path, text="changed = 1\n"):
        self.write(path, text)
        self.git("add", path)
        self.git("commit", "-q", "-m", "chore(x): Change")

    def test_a_spec_changed_after_its_review_is_not_approved(self):
        self.stage("Planning", last="Feature")
        self.write(".workflow/spec.md", "# Spec\n\nTen.\n")
        reviews.finish(self.root, "spec", "clean")
        self.write(".workflow/spec.md", "# Spec\n\nTwelve.\n")
        self.assertIn("reviews spec recheck", self.moved("Tasks"))
        self.write(".workflow/spec.md", "# Spec\n\nTen.  \n\n")
        self.assertIn("Stage: Tasks", self.moved("Tasks"))

    def test_a_build_changed_after_its_review_is_not_accepted(self):
        self.stage("User Review", last="Build")
        self.task("Done")
        reviews.finish(self.root, "build", "clean")
        for path in ("docs/decisions.md", "README.md"):
            self.commit(path)
        self.assertEqual(reviews.changed_since(self.root, "build"), [])
        self.write("a.py", "x = 1\n")
        self.assertIn("a.py changed after the review of the build", self.moved("Documentation"))
        self.commit("a.py")
        self.assertIn("reviews build recheck", self.moved("Documentation"))
        self.git("rm", "-q", "a.py")
        self.git("commit", "-q", "-m", "chore(x): Undo")
        self.assertIn("Stage: Documentation", self.moved("Documentation"))

    def test_a_document_changed_after_its_review_counts(self):
        reviews.finish(self.root, "documentation", "clean")
        self.commit("docs/decisions.md")
        self.assertEqual(reviews.changed_since(self.root, "documentation"), [])
        self.commit("docs/documentation/a.md")
        self.assertEqual(reviews.changed_since(self.root, "documentation"), ["docs/documentation/a.md"])

    def test_the_pipelines_own_fixes_are_carried_over_and_nobody_elses(self):
        reviews.finish(self.root, "build", "clean")
        start = self.git("rev-parse", "HEAD").strip()
        self.commit("fix.py")
        reviews.carry_over(self.root, start)
        self.assertEqual(reviews.changed_since(self.root, "build"), [])
        self.commit("mine.py")
        start = self.git("rev-parse", "HEAD").strip()
        self.commit("fix.py", "y = 2\n")
        reviews.carry_over(self.root, start)
        self.assertEqual(reviews.changed_since(self.root, "build"), ["fix.py", "mine.py"])

    def test_a_review_that_is_off_or_older_holds(self):
        reviews.finish(self.root, "build", "skipped")
        self.commit("a.py")
        self.assertEqual(reviews.changed_since(self.root, "build"), [])
        self.write(".workflow/reviews/spec/result.json", {"result": "clean"})
        self.assertEqual(reviews.changed_since(self.root, "spec"), [])


class ReleaseCheckTest(Case):
    """The release check from start to end, with a fake test tool."""

    PLAN = "- [ ] duplication looked - [ ] fixed\n"

    def check(self, *answers):
        scenario = {
            "run": "release", "stage": "Feature Closed", "branch": "milestone-01-y",
            "files": {".workflow/release-check/plan.md": self.PLAN}, "claude": list(answers),
        }  # fmt: skip
        box = harness.Sandbox(scenario)
        self.addCleanup(box.close)
        command = [sys.executable, harness.WORKFLOW, "release-check"]
        result = subprocess.run(
            command, cwd=box.root, env=box.environment(), capture_output=True, encoding="utf-8", check=False
        )
        return box, box.result(result), result.stdout + result.stderr

    def test_it_looks_checks_and_asks_for_the_release(self):
        looked = {
            "match": "Step: duplication-look",
            "do": [
                s.write(".workflow/release-check/plan.md", "- [x] duplication looked - [ ] fixed\n"),
                s.write(".workflow/release-check/duplication.md", "- F1 minor. Status: rejected\n"),
            ],
            "result": s.said(problems=[]),
        }
        box, result, printed = self.check(looked)
        self.assertEqual((result["exit"], result["request"]), (0, "approve_release"), printed)
        checks = harness.read(box.root, ".workflow/release-check/checks.md")
        self.assertIn("Status: Passed", checks)
        self.assertIn("a clean clone", checks)

    def test_a_claim_the_files_do_not_show_stops_it(self):
        box, result, _ = self.check({"match": "Step: duplication-look", "result": s.said(problems=[])})
        self.assertEqual((result["exit"], result["request"]), (1, "unblock_release"))
        self.assertIn("do not show it", harness.read(box.root, ".workflow/release-check/handoff-note.md"))

    def test_the_clone_is_never_in_the_project(self):
        clone = release_check.ReleaseCheck("/x/y").clone
        self.assertTrue(clone.startswith(tempfile.gettempdir()))


class CommandProjectTest(Case):
    """The build with the adapter that comes with the workflow. The other scenarios bring their own."""

    TESTS = "def test_kept():\n    assert True\n"
    CONFIG = {
        "name": "Python", "adapter": "command", "conventions": "docs/conventions.md",
        "version": {"file": "pyproject.toml", "pattern": '^version = "([^"]+)"'},
        "command": {
            "test": [sys.executable, os.path.join(harness.FAKES, "fake_pytest.py"), "--junitxml={junit}"],
            "lint": [[sys.executable, os.path.join(harness.FAKES, "fake_lint.py"), "{files}"]],
            "lint_files": r"\.py$", "test_files": r"^tests/.+\.py$", "test_function": r"def\s+(\w+)\s*\(",
        },
    }  # fmt: skip

    def build(self, tests_after, more=(), before=None):
        def prepare(box):
            harness.write(box.root, "tests/test_app.py", self.TESTS)
            harness.write(box.root, "tests/test_kept_too.py", "def test_too():\n    assert True\n")
            harness.git(box.root, "add", "-A")
            harness.git(box.root, "commit", "-q", "-m", "test(app): Start")
            box.start = harness.git(box.root, "rev-parse", "HEAD").strip()
            if before:
                before(box)

        files = [s.write("app.py", "X = 1\n"), s.write("tests/test_app.py", tests_after), *more]
        commits = [
            ("feat(app): Add the app", ["app.py", *(one["write"] for one in more)]),
            ("test(app): Pin the app", ["tests/test_app.py"]),
        ]
        scenario = {"run": "build", "files": s.ONE, "claude": s.refused(1, commits, files), "config": self.CONFIG}
        return self.run_scenario(scenario, prepare)[0]

    def test_a_good_task_is_committed(self):
        result = self.build(self.TESTS + "\n\ndef test_new():\n    assert True\n")
        self.assertEqual(result["tasks"], {"task-01-thing": "Done"}, result)
        self.assertEqual([one[0] for one in result["commits"]], ["feat(app): Add the app", "test(app): Pin the app"])

    def test_a_weakened_test_is_blocked(self):
        result = self.build("def test_kept():\n    pass\n")
        self.assertIn("test_kept (not on the task)", result["check"])
        self.assertEqual(result["commits"], [])

    def test_a_test_switched_off_from_elsewhere_is_blocked(self):
        added = self.TESTS + "\n\ndef test_new():\n    assert True\n"
        result = self.build(added, [s.write("skip.txt", "test_too\n")])
        self.assertIn("no longer run, and the task does not list them: py :: test_too", result["check"])
        self.assertEqual(result["commits"], [])

    def test_partial_work_does_not_hide_a_lost_test(self):
        def before(box):
            harness.write(box.root, "skip.txt", "test_too\n")

        added = self.TESTS + "\n\ndef test_new():\n    assert True\n"
        result = self.build(added, [s.write("skip.txt", "test_too\n")], before)
        self.assertIn("py :: test_too", result["check"])

    def test_a_red_suite_is_blocked(self):
        result = self.build(self.TESTS + "\n\ndef test_new():\n    assert False\n")
        self.assertIn("py :: test_new", result["check"])


class WaitTest(unittest.TestCase):
    def test_the_wait_ends_two_minutes_after_the_reset(self):
        self.assertEqual(limit_wait_seconds("limit - resets 5:50pm", datetime(2026, 1, 1, 16, 0)), 110 * 60 + 120)
        self.assertEqual(limit_wait_seconds("resets 1am", datetime(2026, 1, 1, 23, 0)), 2 * 3600 + 120)

    def test_an_unclear_or_far_reset_waits_half_an_hour(self):
        for text in ("limit reached", "resets 3pm"):
            self.assertEqual(limit_wait_seconds(text, datetime(2026, 1, 1, 16, 0)), 1800)

    def test_only_a_running_process_has_a_name(self):
        self.assertIn("py", desktop.process_name(os.getpid()))
        ended = subprocess.Popen([sys.executable, "-c", ""])
        ended.wait()
        self.assertEqual(desktop.process_name(ended.pid), "")


class DescribeTest(unittest.TestCase):
    def test_a_path_outside_the_project_is_not_shown(self):
        root = os.path.abspath("project")
        for path, shown in ((os.path.join(root, "src", "a.py"), "src/a.py"), (os.path.abspath("else/b.py"), "b.py")):
            words = claude.describe(root, {"name": "Read", "input": {"file_path": path}})
            self.assertEqual(words, f"Reading {shown}")


class SchemaTest(unittest.TestCase):
    def test_what_the_scenarios_report_fits_the_schemas(self):
        for name, result in (
            ("result-step", s.said(problems=[])),
            ("result-task", s.built(("feat(x): Y", ["a"]))),
            ("result-review", s.reviewer("spec", 1, 1)["result"]),
            ("result-triage", s.triage("spec", 1, [s.verdict("A")])["result"]),
        ):
            self.assertEqual(schema.problems(result, schema.load(name)), [], name)

    def test_every_way_to_be_wrong_is_named(self):
        broken = s.built(("feat(x): Y", ["a"]))
        broken.update(outcome="great", extra=1, found="none")
        del broken["needs"]
        found = " ".join(schema.problems(broken, schema.load("result-task")))
        for part in ("'great'", "unknown 'extra'", "no 'needs'", "found is not array"):
            self.assertIn(part, found)

    def test_the_agent_gets_the_whole_schema(self):
        def required(value, where=""):
            if isinstance(value, dict):
                known = value.get("properties", {})
                yield from (f"{where}.{name}" for name in value.get("required", []) if name not in known)
                for name, one in value.items():
                    yield from required(one, f"{where}.{name}")

        for name in RESULTS:
            self.assertEqual(list(required(json.loads(schema.for_agent(name)))), [], name)

    def test_the_schema_survives_a_command_line(self):
        for name in RESULTS:
            self.assertNotRegex(schema.for_agent(name), r"[&|<>^%\n]")


if __name__ == "__main__":
    unittest.main()
