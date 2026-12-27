"""The parts that stand alone: adapters, commits, publishing, settings."""

import argparse
import json
import os
import shutil
import stat
import sys
import unittest
from unittest import mock

from support import ProjectTest

from workflow.adapters import base, command
from workflow.core import commit, files, publish, settings
from workflow.core.tasks import Task
from workflow.pipeline import clean_copy, task_check

SPLIT = {"test_function": r"def\s+(\w+)\s*\("}


class PublishTest(ProjectTest):
    def plan(self, line, current, main="main"):
        parser = argparse.ArgumentParser()
        publish.add_arguments(parser)
        try:
            return publish.plan(self.root, parser.parse_args(line.split()), current, main)
        except publish.Refused:
            return None

    def test_the_workflows_merges(self):
        for name, current in (
            ("feature-01-x", "milestone-01-y"), ("milestone-01-y", "main"),
            ("main", "milestone-01-y"), ("milestone-01-y", "feature-01-x"),
        ):  # fmt: skip
            self.assertEqual(self.plan(f"merge {name}", current), ["merge", name])

    def test_every_other_merge(self):
        for name, current in (
            ("feature-01-x", "main"),
            ("main", "feature-01-x"),
            ("feature-01-x", "feature-02-z"),
            ("topic", "main"),
            ("milestone-01-y", ""),
        ):
            self.assertIsNone(self.plan(f"merge {name}", current), (name, current))

    def test_a_feature_branch_is_pushed_once(self):
        self.assertIsNone(self.plan("push feature-01-x", "feature-01-x"))
        pushed = ["push", "-u", "origin", "feature-01-x"]
        self.assertEqual(self.plan("push feature-01-x --set-upstream", "feature-01-x"), pushed)

    def test_without_a_remote_a_push_is_skipped_and_a_wrong_one_still_refused(self):
        self.git_project()
        self.git("checkout", "-q", "-b", "milestone-01-y")
        pushed = self.workflow("publish", "push", "milestone-01-y", "--set-upstream")
        self.assertEqual((pushed.returncode, pushed.stdout[:7]), (0, "Skipped"), pushed.stdout)
        self.assertEqual(self.workflow("publish", "push", "topic").returncode, 1)

    def test_the_main_branch_has_the_name_the_settings_give_it(self):
        self.assertEqual(self.plan("push main", "main"), ["push", "origin", "main"])
        self.assertIsNone(self.plan("push main", "main", main="trunk"))
        self.assertEqual(self.plan("merge milestone-01-y", "trunk", main="trunk"), ["merge", "milestone-01-y"])

    def test_a_tag_is_made_only_for_the_version_on_main(self):
        self.git_project()
        self.write("version.txt", "version=0.1.0\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore(version): Release 0.1.0")
        self.assertEqual(self.plan("tag v0.1.0", "main"), ["tag", "-a", "v0.1.0", "-m", "v0.1.0"])
        self.assertIsNone(self.plan("tag v0.2.0", "main"))
        self.assertIsNone(self.plan("tag v0.1.0", "milestone-01-y"))

    def test_what_is_not_a_feature_or_a_milestone_is_never_deleted(self):
        self.assertIsNone(self.plan("delete-remote main", "main"))
        self.assertIsNone(self.plan("push-tag latest", "main"))


class CommitTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git_project()

    def commit(self, message, *files):
        return commit.commit(self.root, message, list(files))

    def assert_refused(self, reason, message, *files):
        before = self.git("rev-parse", "HEAD")
        with self.assertRaises(commit.Refused) as caught:
            self.commit(message, *files)
        self.assertIn(reason, str(caught.exception))
        self.assertEqual(self.git("rev-parse", "HEAD"), before)

    def test_only_the_named_files_are_committed(self):
        self.write("docs/a.md", "a")
        self.write("docs/b.md", "b")
        self.commit("docs(a): Add a\n\nBecause.", "docs/a.md")
        self.assertEqual(
            self.git("show", "--format=%B", "--name-only", "HEAD").split(),
            ["docs(a):", "Add", "a", "Because.", "docs/a.md"],
        )
        self.assertIn("docs/b.md", self.git("status", "--porcelain"))

    def test_a_file_moved_with_git_is_committed(self):
        self.write("docs/a.md", "a")
        self.commit("docs(a): Add a", "docs/a.md")
        self.git("mv", "docs/a.md", "docs/b.md")
        self.commit("docs(a): Rename a", "docs/a.md", "docs/b.md")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_what_is_refused(self):
        self.write("docs/a.md", "a")
        self.write("src/a.py", "a")
        self.assert_refused("is not <type>(<system>)", "added a", "docs/a.md")
        self.assert_refused("temporary", "docs(task-01): Add a", "docs/a.md")
        self.assert_refused("not documentation", "docs(a): Add a", "src/a.py")
        self.assert_refused("its own commit", "feat(a): Add a", "docs/a.md")
        self.assert_refused("main branch", "feat(a): Add a", "src/a.py")
        self.assert_refused("Nothing changed", "docs(a): Add a", "docs/none.md")
        self.git("add", "src/a.py")
        self.assert_refused("Something else is staged", "docs(a): Add a", "docs/a.md")


class SettingsTest(ProjectTest):
    def load(self, project=None, personal=None):
        self.write("workflow.json", {"settings": project or {}})
        self.write(".workflow/settings.json", personal or {})
        return settings.load(self.root)

    def test_each_layer_goes_over_the_one_before(self):
        chosen = self.load({"preset": "light", "models": {"build": "opus"}}, {"reviews": {"spec": {"reviewers": 2}}})
        self.assertEqual(chosen.get("models.build"), "opus")
        self.assertEqual(chosen.get("reviews.spec.reviewers"), 2)
        self.assertEqual(chosen.get("reviews.spec.max_rounds"), 1)
        self.assertEqual(chosen.get("models.review"), "opus")
        names = ("models.build", "reviews.spec.reviewers", "reviews.spec.max_rounds", "models.review")
        sources = ["workflow.json", ".workflow/settings.json", "preset light", "default"]
        self.assertEqual([chosen.sources[name] for name in names], sources)

    def test_a_person_may_choose_another_preset(self):
        self.assertEqual(self.load({"preset": "light"}, {"preset": "thorough"}).get("reviews.build.reviewers"), 3)

    def test_a_mistake_names_the_setting_and_the_file(self):
        for project, parts in (
            ({"reviews": {"spec": {"reviewer": 2}}}, ("workflow.json", "reviews.spec.reviewer", "Did you mean")),
            ({"keep_awake": "yes"}, ("keep_awake", "true or false")),
            ({"usage_limit": {"action": "pay"}}, ("wait, stop",)),
            ({"reviews": {"spec": {"reviewers": 0}}}, ("1 or more",)),
            ({"reviews": 3}, ("no setting 'reviews'",)),
            ({"preset": "heavy"}, ("light, standard, thorough",)),
        ):
            with self.subTest(project), self.assertRaises(settings.SettingsError) as caught:
                self.load(project)
            for part in parts:
                self.assertIn(part, str(caught.exception))

    def test_every_preset_is_made_of_known_settings(self):
        for preset in settings.PRESETS:
            self.assertEqual(self.load({"preset": preset}).preset, preset)

    def test_no_setting_turns_a_safety_rule_off(self):
        words = ("commit", "approve", "protect", "unattended", "hook", "gate")
        self.assertFalse([name for name in settings.KNOWN if any(word in name for word in words)])


class LimitationTest(ProjectTest):
    """What the documents gained under Limitations is handed to the reviewers by name."""

    def test_only_the_lines_that_are_new(self):
        self.git_project()
        page = "# A\n\n## Limitations\n- Old.\n{}\n## Tests\n- `x`\n"
        self.write("docs/documentation/a.md", page.format(""))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "docs(a): Start")
        self.git("checkout", "-q", "-b", "feature-01-x")
        self.write("docs/documentation/a.md", page.format("- It sorts backwards.\n"))
        self.write("docs/documentation/b.md", "# B\n\n## Limitations\nNone.\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "docs(a): Change")
        self.assertEqual(
            files.added_limitations(self.root, "main", "docs/documentation"),
            ["docs/documentation/a.md: It sorts backwards."],
        )


class JunitTest(ProjectTest):
    def result(self, xml):
        self.write("r.xml", xml)
        return base.read_junit(os.path.join(self.root, "r.xml"), "log")

    def test_nested_suites_are_counted_once(self):
        inner = '<testsuite name="a" tests="2"><testcase name="x"/><testcase name="y"/></testsuite>'
        xml = f'<testsuites tests="2"><testsuite tests="2">{inner}</testsuite></testsuites>'
        self.assertEqual((self.result(xml).tests, self.result(xml).problem), (2, ""))

    def test_an_error_is_a_failure(self):
        xml = '<testsuite name="a" tests="1"><testcase name="x"><error/></testcase></testsuite>'
        self.assertIn("a :: x", self.result(xml).problem)

    def test_a_skipped_test_did_not_pass(self):
        xml = '<testsuite name="a" tests="2"><testcase name="x"/><testcase name="y"><skipped/></testcase></testsuite>'
        found = self.result(xml)
        self.assertEqual((found.problem, found.passed, found.skipped), ("", {"a :: x"}, {"a :: y"}))
        self.assertIn("Every test was skipped", self.result(xml.replace('"x"/>', '"x"><skipped/></testcase>')).problem)

    def test_no_tests_and_no_report_are_failures(self):
        self.assertIn("Zero tests", self.result('<testsuites><testsuite tests="0"/></testsuites>').problem)
        self.assertIn("wrote no JUnit", base.read_junit(os.path.join(self.root, "none.xml"), "log").problem)


class ProtectedTestsTest(ProjectTest):
    BEFORE = "def helper():\n    return 1\n\n\ndef test_a():\n    assert helper()\n"

    def changes(self, after, tests, config, before=None):
        self.git_project()
        self.write("tests/test_x.py", before or self.BEFORE)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "test(x): Start")
        self.write("tests/test_x.py", after)
        task = Task("task-01-a", "g", "", "", "", tests, "", "", "To do")
        adapter = command.Adapter(self.root, {"test": ["pytest"], **config})
        return list(map(str, task_check.protected_test_changes(self.root, adapter, task, ["tests/test_x.py"])))

    def test_an_unlisted_test(self):
        self.assertEqual(len(self.changes(self.BEFORE.replace("assert helper()", "pass"), "test_b", SPLIT)), 1)

    def test_a_new_test_beside_it_is_fine(self):
        self.assertEqual(self.changes(self.BEFORE + "\n\ndef test_b():\n    pass\n", "test_b", SPLIT), [])

    STUB = "def test_a():\n    assert {}\n\n\ndef helper():\n    return 1\n\n\nclass Stub:\n    def hit(self):\n        return 1\n"

    def test_a_stub_class_is_not_part_of_the_function_above_it(self):
        before = self.STUB.format("helper()")
        self.assertEqual(self.changes(before.replace("hit(self)", "hit(self, x=1)"), "test_b", SPLIT, before), [])

    def test_a_stub_class_an_unlisted_test_uses(self):
        before = self.STUB.format("Stub().hit()")
        found = self.changes(before.replace("hit(self)", "hit(self, x=1)"), "test_b", SPLIT, before)
        self.assertEqual(found, ["tests/test_x.py: helper Stub, used by unlisted test_a"])

    AROUND = (
        "LIMIT = 5\nROWS = [\n    1,\n]\n\n\n@fixture\ndef box():\n    return [1]\n\n\n"
        "def test_a(box):\n    assert len(box) < LIMIT\n\n\n@rows(\n    ROWS,\n)\ndef test_b(n):\n    assert n\n"
    )

    def test_what_a_test_rests_on(self):
        for old, new, found in (
            ("def test_a", "@skip\ndef test_a", "test_a (not on the task)"),
            ("LIMIT = 5", "LIMIT = 500", "value LIMIT, used by unlisted test_a"),
            ("    1,\n", "", "value ROWS, used by unlisted test_b"),
            ("return [1]", "return []", "helper box, used by unlisted test_a"),
            ("@fixture", "@fixture(1)", "helper box, used by unlisted test_a"),
            ("LIMIT = 5", "LIMIT = 5\nbox = None", "helper box, used by unlisted test_a"),
        ):
            with self.subTest(new):
                changed = self.changes(self.AROUND.replace(old, new, 1), "test_new", SPLIT, self.AROUND)
                self.assertEqual(changed, [f"tests/test_x.py: {found}"])

    def test_what_a_task_may_add_around_the_tests(self):
        for old, new in (
            ("LIMIT = 5", "import os\n\nLIMIT = 5\nOTHER = 6"),
            ("    1,\n", "    1,\n    2,\n"),
            ("assert n\n", "assert n\n\n\n@rows(\n    ROWS,\n)\ndef test_new(n):\n    assert n\n"),
        ):
            with self.subTest(new):
                self.assertEqual(self.changes(self.AROUND.replace(old, new), "test_new", SPLIT, self.AROUND), [])

    def lost(self, tests, passed, skipped=(), before=("t.py :: test_a[1]", "t.py :: test_a[2]", "t.py :: test_b")):
        task = Task("task-01-a", "g", "", "", "", tests, "", "", "To do")
        suite = base.SuiteResult(9, "", frozenset(passed), frozenset(skipped))
        adapter = command.Adapter(self.root, {"test": ["pytest"], **SPLIT})
        return task_check.lost_tests(self.root, adapter, task, [], frozenset(before), suite)

    def test_a_test_that_no_longer_runs(self):
        rows, other = ["t.py :: test_a[1]", "t.py :: test_a[2]"], "t.py :: test_b"
        self.assertEqual(self.lost("test_c", [*rows, other]), [])
        self.assertEqual(self.lost("test_c", rows), [other])
        self.assertEqual(self.lost("test_b (gone)", rows), [])
        self.assertEqual(self.lost("test_c", [rows[0], other]), [], "a table may have other rows")
        self.assertEqual(self.lost("test_c", [rows[0], other], [rows[1]]), [rows[1]])
        self.assertEqual(self.lost("new in `tests/test_b.py`: test_c", rows), [other], "a file's name lists no test")

    def test_a_listed_file_that_is_protected_whole_may_lose_its_tests(self):
        self.git_project()
        self.write("tests/a.js", "it('adds two', () => {})\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "test(a): Start")
        adapter = command.Adapter(self.root, {"test": ["x"]})
        for listed, lost in (("tests/a.js", []), ("tests/b.js", ["a :: adds two"])):
            task = Task("task-01-a", "g", "", "", "", listed, "", "", "To do")
            suite = base.SuiteResult(1, "", frozenset({"a :: other"}))
            found = task_check.lost_tests(self.root, adapter, task, ["tests/a.js"], frozenset({"a :: adds two"}), suite)
            self.assertEqual(found, lost)

    def test_tests_may_have_other_names(self):
        before = self.BEFORE.replace("test_a", "adds_two")
        after = before.replace("assert helper()", "pass")
        for prefix, found in (("", 1), ("adds", 1), ("test", 0)):
            with self.subTest(prefix):
                config = {**SPLIT, "test_prefix": prefix}
                self.assertEqual(len(self.changes(after, "other_name", config, before)), found)
                self.assertEqual(self.changes(after, "adds_two", config, before), [])

    def test_a_file_that_cannot_be_split_is_protected_whole(self):
        self.assertEqual(len(self.changes(self.BEFORE + "#\n", "test_b", {})), 1)

    def test_a_task_may_name_the_file(self):
        self.assertEqual(self.changes(self.BEFORE + "#\n", "tests/test_x.py", {}), [])


class CommandTest(ProjectTest):
    def test_green_red_and_no_test_are_told_apart(self):
        self.git_project()
        self.assertEqual(self.workflow("test").returncode, 2)
        self.write("tests/test_a.py", "def test_a():\n    assert True\n")
        self.assertEqual((self.workflow("test").returncode, self.workflow("test", "tests/no.py").returncode), (0, 2))
        self.write("tests/test_a.py", "def test_a():\n    assert False\n")
        red = self.workflow("test")
        self.assertEqual(red.returncode, 1)
        self.assertIn("test_a", red.stdout)

    def test_a_copy_is_prepared_and_the_project_is_not(self):
        copy = os.path.join(self.base, "copy")
        os.makedirs(copy)
        make = [sys.executable, "-c", "open('ready.txt', 'w').close()"]
        adapter = command.Adapter(self.root, {"test": ["x"], "prepare": [make]})
        self.assertEqual((adapter.prepare(self.root), adapter.prepare(copy)), ("", ""))
        self.assertEqual((os.listdir(self.root), os.listdir(copy)), ([], ["ready.txt"]))
        failing = command.Adapter(self.root, {"test": ["x"], "prepare": [[sys.executable, "-c", "exit('no network')"]]})
        self.assertIn("no network", failing.prepare(copy))

    def test_a_copy_that_cannot_be_deleted_does_not_stop_the_work(self):
        self.git_project()
        adapter, copy = command.Adapter(self.root, {"test": ["x"]}), os.path.join(self.base, "copy")
        self.assertEqual(clean_copy.make(self.root, adapter, copy), "")
        held = os.path.join(copy, "workflow.json")
        os.chmod(held, stat.S_IREAD)
        clean_copy.remove(copy)
        self.assertFalse(os.path.exists(copy), "a read-only file is deleted")
        clean_copy.make(self.root, adapter, copy)
        with mock.patch.object(clean_copy, "WAIT_SECONDS", 0):
            with mock.patch.object(clean_copy.shutil, "rmtree", side_effect=PermissionError):
                clean_copy.remove(copy)
                self.assertIn("cannot be deleted", clean_copy.make(self.root, adapter, copy))
            delete, tries = shutil.rmtree, []

            def held_at_first(path, **options):
                tries.append(path)
                if len(tries) == 1:
                    raise PermissionError
                delete(path, **options)

            with mock.patch.object(clean_copy.shutil, "rmtree", held_at_first):
                clean_copy.remove(copy)
        self.assertFalse(os.path.exists(copy))

    def test_the_tests_a_change_touches_are_listed(self):
        rules = {"command": {"test": ["x"], "test_files": r"^tests/", **SPLIT}}
        self.git_project(rules)
        self.write("tests/test_x.py", ProtectedTestsTest.AROUND)
        for names, found in (
            (["LIMIT"], "test_a"),
            (["ROWS", "box"], "test_b\ntest_a"),
            (["test_a", "box"], "test_a"),
        ):
            with self.subTest(names):
                result = self.workflow("affected-tests", "tests/test_x.py", *names)
                self.assertEqual((result.returncode, result.stdout.strip()), (0, found))
        self.write("src/a.py", "")
        for arguments in (("tests/test_x.py", "other"), ("tests/no.py", "box"), ("src/a.py", "box")):
            self.assertEqual(self.workflow("affected-tests", *arguments).returncode, 2, arguments)
        whole = {**json.loads(self.read("workflow.json")), "command": {"test": ["x"], "test_files": "^tests/"}}
        self.write("workflow.json", whole)
        self.assertIn("names the file itself", self.workflow("affected-tests", "tests/test_x.py", "box").stdout)

    def test_other_files_are_named_without_their_tests(self):
        self.git_project({"command": {"test": ["x"], "test_files": r"^tests/", **SPLIT}})
        self.write("tests/shared.py", "def _part():\n    return 1\n\n\ndef make():\n    return _part()\n")
        self.write("tests/test_x.py", "from shared import make\n\n\ndef test_a():\n    assert make()\n")
        result = self.workflow("affected-tests", "tests/shared.py", "_part")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("No test in this file uses it.", result.stdout)
        self.assertIn("- tests/test_x.py\n", result.stdout)
        self.assertNotIn("test_a", result.stdout)

    def test_what_is_listed_is_what_the_check_asks_for(self):
        adapter = command.Adapter(self.root, {"test": ["pytest"], **SPLIT})
        for name, old, new in (("LIMIT", "LIMIT = 5", "LIMIT = 6"), ("box", "return [1]", "return []")):
            listed = ", ".join(task_check.tests_using(adapter, ProtectedTestsTest.AROUND, name))
            with self.subTest(name):
                after = ProtectedTestsTest.AROUND.replace(old, new)
                self.assertEqual(ProtectedTestsTest.changes(self, after, listed, SPLIT, ProtectedTestsTest.AROUND), [])

    def test_a_folder_that_is_no_project(self):
        result = self.workflow("test")
        self.assertEqual(result.returncode, 2)
        self.assertIn("workflow.json is missing", result.stdout)


if __name__ == "__main__":
    unittest.main()
