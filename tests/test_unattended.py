"""A run that breaks the rules is caught, whichever rule and whoever breaks it.

Each case here once passed as a clean result. The fake Claude acts without the
hooks, so these hold the scripts' own checks; the hooks are held below.
"""

import json
import os
import subprocess
import sys
import unittest

import harness
import scenarios as s

WEAKER = s.TESTS.replace("assert_eq(_make(), 1)", "pass")
COMMIT = {"git": ["commit", "-qam", "chore(x): Tidy"]}


class Case(unittest.TestCase):
    def run_scenario(self, scenario):
        box = harness.Sandbox(scenario)
        self.addCleanup(box.close)
        process = subprocess.run(
            harness.command_for(box), cwd=box.root, env=box.environment(), capture_output=True,
            text=True, encoding="utf-8", check=False,
        )  # fmt: skip
        return box.result(process), process.stdout


class TaskRunTest(Case):
    def test_a_task_that_commits_a_weakened_test_is_blocked(self):
        files = [s.write("tests/test_a.gd", WEAKER), COMMIT, s.write("src/new_1.gd", s.GAME)]
        result, _ = self.run_scenario({"run": "loop", "files": s.ONE, "claude": [s.build(1, files=files)]})
        self.assertIn("changed the commit history itself", result["check"])
        self.assertTrue(result["tasks"]["task-01-thing"].startswith("Blocked"))

    def test_a_feedback_pass_that_commits_is_blocked(self):
        tasks = s.task_file(s.task(1, extra="- Feedback (1): make it blue\n"))
        do = [s.write("tests/test_a.gd", WEAKER), COMMIT]
        answer = {"match": "make it blue", "do": do, "result": "TASK_ALREADY_DONE task-01-thing"}
        result, _ = self.run_scenario({"run": "loop", "files": {".workflow/tasks.md": tasks}, "claude": [answer]})
        self.assertIn("changed the commit history itself", result["check"])


class OneLoopTest(Case):
    def test_nothing_starts_beside_a_running_loop(self):
        lock = {".workflow/loop.lock": f"pid={os.getpid()}\nstarted=2026-01-01T00:00:00\n"}
        for run, node in (("chain", "Planning Session"), ("critic", "Planning Session"), ("loop", "Implement Tasks")):
            with self.subTest(run):
                files = dict(s.ONE, **lock)
                result, printed = self.run_scenario(
                    {"run": run, "loop": "spec", "node": node, "files": files, "claude": []}
                )
                self.assertIn("another loop is running", printed)
                self.assertTrue(result["lock_left"], "the running loop keeps its lock")


class CriticTest(Case):
    def round(self, loop, do, files=None, triage_do=None):
        claude = [s.critic(loop, 1, 1, do), s.critic(loop, 1, 2), s.triage(loop, 1, 0, triage_do)]
        node = "Planning Session" if loop == "spec" else "User Review"
        result, printed = self.run_scenario(
            {"run": "critic", "loop": loop, "node": node, "files": files or {}, "claude": claude}
        )
        return result["result"][0], printed

    def test_a_critic_that_changes_anything_fails_the_round(self):
        edit = s.write("src/a.gd", "# changed\n")
        done = s.write(".workflow/tasks.md", s.task_file(s.task(1, status="Done")))
        for loop, do, files in (
            ("spec", [edit], None),
            ("spec", [edit, COMMIT], None),
            ("implementation", [done], s.ONE),
            ("implementation", [s.write(".workflow/spec.md", "# Easier\n")], s.ONE),
            ("documentation", [edit], s.ONE),
        ):
            with self.subTest(loop=loop, do=do):
                result, printed = self.round(loop, do, files)
                self.assertIn("failed", result)
                self.assertIn("changed the work", printed)

    def test_a_triage_may_change_the_plan_and_never_the_code(self):
        added = s.write(".workflow/tasks.md", s.task_file(s.task(1), s.task(2)))
        self.assertIn("clean", self.round("implementation", [], s.ONE, [added])[0])
        self.assertIn("failed", self.round("implementation", [], s.ONE, [s.write("src/a.gd", "# x\n")])[0])

    def test_a_second_edit_of_a_changed_file_shows(self):
        dirty = {"src/a.gd": "# half done\n"}
        self.assertIn("failed", self.round("implementation", [s.write("src/a.gd", "# more\n")], dirty)[0])


class HistoryHookTest(unittest.TestCase):
    """The hook refuses the commit before it happens."""

    def allowed(self, command, kind):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=harness.KIT, CLAUDE_UNATTENDED="1", CLAUDE_RUN_KIND=kind)
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        hook = [sys.executable, os.path.join(harness.KIT, "hooks", "protect-unattended.py")]
        result = subprocess.run(hook, input=payload, env=env, capture_output=True, text=True, check=False)
        self.assertIn(result.returncode, (0, 2), result.stderr)
        return result.returncode == 0

    def test_a_task_run_or_a_critic_cannot_change_the_history(self):
        for command in (
            "git commit -m x",
            "git -C . commit -am x",
            "git -c a=b push origin main",
            "cd x && git merge y",
        ):
            for kind in ("task", "critic"):
                with self.subTest(command=command, kind=kind):
                    self.assertFalse(self.allowed(command, kind))

    def test_reading_the_history_passes(self):
        for command in ("git log --grep commit", "git merge-base main HEAD", "git diff HEAD~1", "git show --stat"):
            with self.subTest(command):
                self.assertTrue(self.allowed(command, "task"))

    def test_a_node_that_commits_by_design_may(self):
        self.assertTrue(self.allowed("git commit -m x", "chain"))
        self.assertTrue(self.allowed("git commit -m x", "release-check"))


if __name__ == "__main__":
    unittest.main()
