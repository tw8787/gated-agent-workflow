"""Setting up a project: nothing of its own is lost, and what is set up works."""

import json
import os
import sys
import unittest

import harness
from support import ProjectTest

from workflow.core import project, settings
from workflow.setup import detect, install, links

OWN = {"permissions": {"allow": ["Bash(npm *)"], "deny": ["Edit(/secrets/**)"], "ask": ["Edit"]}, "model": "opus"}


class DetectTest(ProjectTest):
    def found(self, **files):
        for name, text in files.items():
            self.write(name.replace("__", "/").replace("_dot_", "."), text)
        return detect.detect(self.root)

    def test_python(self):
        found = self.found(
            pyproject_dot_toml='version = "0.1.0"\n[tool.ruff]\n[tool.pytest]\n', tests__test_a_dot_py=""
        )
        self.assertEqual(found["kind"], "Python")
        self.assertEqual(found["proposal"]["command"]["test"][0], "pytest")
        self.assertEqual(len(found["proposal"]["command"]["lint"]), 2)

    def test_node(self):
        package = {"version": "1.0.0", "devDependencies": {"vitest": "1", "eslint": "9"}}
        found = self.found(package_dot_json=package)
        self.assertEqual(found["proposal"]["command"]["test"][:3], ["npx", "vitest", "run"])
        self.assertEqual(found["proposal"]["command"]["lint"], [["npx", "eslint", "{files}"]])
        self.assertEqual(found["proposal"]["command"]["prepare"], [["npm", "install"]])
        self.assertEqual(
            self.found(package_dot_json=package, **{"package-lock_dot_json": "{}"})["proposal"]["command"]["prepare"],
            [["npm", "ci"]],
        )

    def test_go(self):
        self.assertEqual(self.found(go_dot_mod="module x\n")["proposal"]["command"]["test"][0], "gotestsum")

    def test_what_it_does_not_know_it_asks(self):
        found = detect.detect(self.root)
        self.assertEqual(found["kind"], "unknown")
        self.assertIn("not a git repository", " ".join(found["unsure"]))
        self.assertIn("{junit}", " ".join(found["unsure"]))

    def test_every_proposal_is_one_the_workflow_can_read(self):
        for name in ("pyproject.toml", "package.json", "go.mod", "other.txt"):
            with self.subTest(name):
                self.write(name, "{}")
                self.write("workflow.json", detect.detect(self.root)["proposal"])
                project.load.cache_clear()
                self.assertTrue(project.load(self.root).adapter)
                settings.load(self.root)
                os.remove(os.path.join(self.root, name))


class OwnAdapterTest(ProjectTest):
    """A project may bring its own adapter, as a file in it."""

    GOOD = "class Adapter:\n    def __init__(self, root, options):\n        self.options = options\n"

    def load(self, path="tools/adapter.py", text=GOOD):
        if text:
            self.write("tools/adapter.py", text)
        version = {"file": "version.txt", "pattern": "x"}
        given = {"name": "x", "adapter": path, "conventions": "docs/style.md", "version": version}
        self.write("workflow.json", {**given, "adapter_options": {"speed": 2}})
        project.load.cache_clear()
        return project.load(self.root)

    def test_it_is_loaded_with_its_options_and_leaves_nothing_behind(self):
        found = self.load()
        self.assertEqual(found.adapter.options, {"speed": 2})
        self.assertEqual(found.judged_by, ("docs/style.md", "tools/adapter.py"))
        self.assertEqual(os.listdir(os.path.join(self.root, "tools")), ["adapter.py"])

    def test_a_bad_one_is_refused_with_the_reason(self):
        harness.write(self.base, "outside.py", self.GOOD)
        for path, text, reason in (
            ("tools/none.py", "", "there is no adapter"),
            ("../outside.py", "", "is not in the project"),
            ("tools/adapter.py", "x = 1\n", "has no class Adapter"),
            ("tools/adapter.py", "import nothing_like_it\n", "ModuleNotFoundError"),
            ("../../x", "", "bad adapter"),
        ):
            with self.subTest(reason), self.assertRaisesRegex(project.ConfigError, reason):
                self.load(path, text)


class InstallTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        for name, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            self.git("config", name, value)
        self.write("pyproject.toml", 'version = "0.1.0"\n')
        self.write(".gitignore", "*.pyc\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore(repo): Start")
        self.addCleanup(install.remove, self.root)

    def install(self, *arguments):
        return self.workflow("install", *arguments)

    def test_it_shows_first_and_changes_only_when_told(self):
        shown = self.install()
        self.assertIn("Would: Write workflow.json", shown.stdout)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.install("--apply").returncode, 0)
        self.assertIn("up to date", self.install().stdout)

    def test_git_sees_the_projects_files_and_none_of_the_workflows(self):
        self.install("--apply")
        seen = self.git("status", "--porcelain", "--untracked-files=all")
        for path in ("workflow.json", ".claude/settings.json", "docs/decisions.md", "docs/conventions.md"):
            self.assertIn(path, seen)
        self.assertNotIn("SKILL.md", seen)
        self.assertNotIn(".workflow/", seen)

    def test_the_projects_own_things_stay(self):
        self.write(".claude/settings.json", OWN)
        self.write(".claude/skills/deploy/SKILL.md", "mine")
        self.write("docs/decisions.md", "mine")
        self.install("--apply")
        found = json.loads(self.read(".claude/settings.json"))
        self.assertEqual(found["model"], "opus")
        for group, rules in OWN["permissions"].items():
            self.assertTrue(set(rules) <= set(found["permissions"][group]))
        self.assertNotIn("Edit", found["permissions"]["allow"], "the project asks before every edit, and still does")
        self.assertEqual(self.read(".claude/skills/deploy/SKILL.md"), "mine")
        self.assertEqual(self.read("docs/decisions.md"), "mine")
        self.assertTrue(self.read(".gitignore").startswith("*.pyc\n"))

    def test_running_it_again_adds_only_what_is_new(self):
        self.install("--apply")
        found = json.loads(self.read(".claude/settings.json"))
        found["permissions"]["ask"].remove("Bash(git push)")
        del found["hooks"]["SessionStart"]
        self.write(".claude/settings.json", found)
        links.remove_link(os.path.join(self.root, ".claude", "skills", "add-feature"))
        printed = self.install().stdout
        self.assertEqual(printed.count("Would: "), 2, printed)
        self.assertIn("ask Bash(git push); hook SessionStart", printed)
        self.assertIn("Link .claude/skills/add-feature", printed)

    def test_what_is_missing_is_said_in_words(self):
        self.write("workflow.json", {"name": "x", "adapter": "command", "conventions": "a.md"})
        self.assertIn('needs "version"', self.install().stdout)
        self.write("workflow.json", {"name": "x"})
        self.assertIn('needs "adapter"', self.install().stdout)
        self.write("workflow.json", "{")
        self.assertIn("not valid JSON", self.install().stdout)

    def test_a_repository_without_a_commit_is_refused(self):
        self.git("update-ref", "-d", "HEAD")
        self.assertIn("has no commit yet", self.install("--apply").stdout)

    def test_a_project_without_a_linter_or_a_remote_is_ready_and_told(self):
        version = {"file": "pyproject.toml", "pattern": '^version = "([^"]+)"'}
        test = [sys.executable, os.path.join(harness.FAKES, "fake_pytest.py"), "--junitxml={junit}"]
        given = {"name": "x", "adapter": "command", "conventions": "docs/conventions.md", "version": version}
        self.write("tests/test_a.py", "def test_a():\n    assert True\n")
        self.write("workflow.json", {**given, "command": {"test": test, "test_files": "^tests/"}})
        self.install("--apply")
        found = {check["name"]: check for check in json.loads(self.workflow("doctor", "--json").stdout)}
        self.assertIn("Commit what is new", found["Clean copy"]["detail"], "git does not hold the test yet")
        self.git("add", "tests")
        self.git("commit", "-q", "-m", "test(a): Start")
        for lint in ({}, {"lint": []}):
            with self.subTest(lint):
                self.write("workflow.json", {**given, "command": {"test": test, "test_files": "^tests/", **lint}})
                self.install("--apply")
                found = {check["name"]: check for check in json.loads(self.workflow("doctor", "--json").stdout)}
                self.assertEqual(
                    {one["status"] for name, one in found.items() if name not in ("Trust", "Claude Code")},
                    {"ok"},
                    found,
                )
                self.assertIn("no linter", found["Lint"]["detail"])
                self.assertIn("stays on this computer", found["Remote"]["detail"])
                self.assertIn("nothing was checked", self.workflow("lint").stdout)
        self.write("workflow.json", {**given, "command": {"test": []}})
        found = {check["name"]: check for check in json.loads(self.workflow("doctor", "--json").stdout)}
        self.assertIn("no test command", found["Tools"]["detail"])

    def test_a_skill_that_is_gone_loses_its_link(self):
        self.install("--apply")
        old = os.path.join(self.root, ".claude", "skills", "old-name")
        links.make_link(old, os.path.join(harness.KIT, "templates"))
        self.assertIn("Remove the old link .claude/skills/old-name", self.install("--apply").stdout)
        self.assertFalse(os.path.lexists(old))

    def test_a_branch_that_tracks_a_linked_folder_is_refused(self):
        self.git("checkout", "-q", "-b", "old")
        self.write(".claude/workflow/mine.py", "old")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore(x): Old")
        self.git("checkout", "-q", "main")
        result = self.install("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("git tracks files where a link must go, on: old", result.stdout)

    def test_a_real_folder_is_never_replaced(self):
        self.write(".claude/skills/add-feature/SKILL.md", "mine")
        self.assertIn("is not a link", self.install("--apply").stdout)
        self.assertEqual(self.read(".claude/skills/add-feature/SKILL.md"), "mine")

    def test_taking_it_out_keeps_the_workflow(self):
        self.install("--apply")
        self.assertEqual(self.install("--remove").returncode, 0)
        self.assertFalse(os.path.lexists(os.path.join(self.root, ".claude", "workflow")))
        self.assertTrue(os.path.isfile(os.path.join(harness.WORKFLOW, "rules.json")))

    def test_the_doctor_names_what_is_wrong(self):
        self.write("workflow.json", {"name": "x"})
        found = {check["name"]: check for check in json.loads(self.workflow("doctor", "--json").stdout)}
        self.assertEqual(found["workflow.json"]["status"], "problem")
        self.assertIn('needs "adapter"', found["Installation"]["detail"])


if __name__ == "__main__":
    unittest.main()
