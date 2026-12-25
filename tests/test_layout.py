"""A project may keep its documents elsewhere, and name its branches its own way."""

import json
import os
import re
import unittest

import harness
import scenarios as s
from support import ProjectTest
from test_runs import Case

from workflow.core import layout
from workflow.setup import detect, install

OTHER = {
    "documents": {
        "milestones": "planning/epics", "features": "planning/stories", "documentation": "handbook",
        "decisions": "planning/decisions.md",
    },
    "branches": {"milestone": "release/{name}", "feature": "{name}"},
}  # fmt: skip


class LayoutTest(unittest.TestCase):
    def test_what_is_left_out_has_the_default(self):
        found = layout.from_config({"documents": {"features": "stories/"}})
        self.assertEqual(found.path("features", "a.md"), "stories/a.md")
        self.assertEqual(found.path("decisions"), "docs/decisions.md")
        self.assertEqual(layout.from_config({}).notice(), "")

    def test_branches_and_documents_name_each_other(self):
        for pattern, document, branch in (
            ("feature-{nn}-{slug}", "feature-01-login.md", "feature-01-login"),
            ("feature/{name}", "login.md", "feature/login"),
            ("PROJ-{nn}-{slug}", "PROJ-12-login.md", "PROJ-12-login"),
            ("team/story/{nn}_{slug}", "7_login.md", "team/story/7_login"),
        ):
            with self.subTest(pattern):
                found = layout.from_config({"branches": {"feature": pattern}})
                self.assertEqual(found.branch_of("feature", document), branch)
                self.assertEqual(found.document_of(branch), document)
                self.assertEqual(found.kind(branch), "feature")
                self.assertEqual(found.kind("milestone-01-y"), "milestone")
                self.assertEqual(found.branch_of("feature", ""), "")

    def test_a_layout_that_cannot_work_is_refused(self):
        for config, reason in (
            ({"documents": {"feature": "x"}}, "has no feature"),
            ({"documents": {"features": "../x"}}, "inside the project"),
            ({"documents": {"features": "C:/x"}}, "inside the project"),
            ({"documents": {"features": "x.md"}}, "must be a folder"),
            ({"documents": {"decisions": "adr"}}, "must be a .md file"),
            ({"documents": {"features": "docs/milestones"}}, "the same path"),
            ({"documents": "x"}, "names and texts"),
            ({"branches": {"feature": "feature"}}, "needs {slug} or {name}"),
            ({"branches": {"feature": "{name}/x"}}, "needs {slug} or {name}"),
            ({"branches": {"feature": "{nn}/{slug}"}}, "not a branch name"),
            ({"branches": {"feature": "a b {slug}"}}, "not a branch name"),
            ({"branches": {"feature": "{name}", "milestone": "{name}"}}, "must tell"),
            ({"branches": {"feature": "{name}"}}, "must tell"),
        ):
            with self.subTest(config), self.assertRaisesRegex(layout.LayoutError, re.escape(reason)):
                layout.from_config(config)

    def test_only_the_layout_knows_the_default_places(self):
        for folder, _, names in os.walk(harness.WORKFLOW):
            for name in names:
                if name.endswith(".py") and name != "layout.py":
                    text = harness.read(folder, name)
                    with self.subTest(name):
                        self.assertNotRegex(text, r"docs/(milestones|features|documentation|decisions|system-map)")


class OtherLayoutTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git_project(OTHER)

    def test_the_stages_find_the_documents_and_the_branches(self):
        self.stage("Milestone", last="Release")
        self.git("checkout", "-q", "-b", "release/one")
        self.assertIn("planning/epics/one.md does not exist", self.workflow("stage", "--to", "Feature").stdout)
        self.write("planning/epics/one.md", "# One\n")
        moved = self.workflow("stage", "--to", "Feature")
        self.assertEqual((moved.returncode, self.stage_now()["milestone"]), (0, "one.md"), moved.stdout + moved.stderr)
        self.git("checkout", "-q", "-b", "PROJ-7-login")
        self.write("planning/stories/PROJ-7-login.md", "# Login\n")
        self.assertEqual(self.workflow("stage", "--to", "Planning").returncode, 0)
        self.assertEqual(self.stage_now()["feature"], "PROJ-7-login.md")

    def test_a_document_is_committed_apart_from_code(self):
        self.write("handbook/a.md", "# A\n")
        self.write("a.py", "X = 1\n")
        self.git("checkout", "-q", "-b", "PROJ-7-login")
        self.assertNotEqual(self.workflow("commit", "-m", "feat(a): Add A", "a.py", "handbook/a.md").returncode, 0)
        self.assertEqual(self.workflow("commit", "-m", "docs(a): Describe A", "handbook/a.md").returncode, 0)

    def test_a_session_is_told_and_the_default_place_is_refused(self):
        def hook(event, payload):
            environment = {"CLAUDE_PROJECT_DIR": self.root}
            return self.workflow("hook", event, stdin=json.dumps(payload), **environment)

        told = hook("session-start", {}).stdout
        self.assertIn("`docs/features` is `planning/stories` here", told)
        self.assertIn("the branch `release/example` has `planning/epics/example.md`", told)
        for path, code in (("docs/features/a.md", 2), ("planning/stories/a.md", 0), ("docs/system-map.md", 0)):
            with self.subTest(path):
                given = {"tool_name": "Write", "tool_input": {"file_path": os.path.join(self.root, path)}}
                answer = hook("pre-tool-use", given)
                self.assertEqual(answer.returncode, code, answer.stderr)
        given = {"tool_name": "Write", "tool_input": {"file_path": os.path.join(self.root, "docs/features/a.md")}}
        self.assertIn("planning/stories/a.md", hook("pre-tool-use", given).stderr)

    def test_the_installation_starts_the_documents_there(self):
        wanted = [change.what for change in install.plan(self.root)]
        for line in ("Start planning/decisions.md", "Start docs/system-map.md", "Make planning/stories/"):
            self.assertIn(line, wanted)
        self.assertFalse([line for line in wanted if "docs/features" in line])


class DetectTest(ProjectTest):
    def test_a_documents_folder_and_rules_that_are_there_are_proposed(self):
        self.write("documentation/index.md", "# Hello\n")
        self.write("CONTRIBUTING.md", "# Contributing\n")
        found = detect.detect(self.root)
        self.assertEqual(found["proposal"]["documents"]["features"], "documentation/features")
        self.assertEqual(found["proposal"]["conventions"], "CONTRIBUTING.md")
        self.assertIn("CONTRIBUTING.md is proposed as the conventions", " ".join(found["unsure"]))
        layout.from_config(found["proposal"])


class BuildTest(Case):
    def test_a_task_is_built_and_every_run_is_told_the_layout(self):
        def prepare(box):
            harness.write(box.root, "planning/stories/login.md", "# Login\n")
            harness.write(box.root, "planning/epics/one.md", "# One\n")
            harness.git(box.root, "add", "-A")
            harness.git(box.root, "commit", "-q", "-m", "docs(x): Plan")
            harness.git(box.root, "branch", "release/one")
            harness.git(box.root, "checkout", "-q", "-b", "login")
            box.start = harness.git(box.root, "rev-parse", "HEAD").strip()
            state = json.loads(harness.read(box.root, ".workflow/state.json"))
            harness.write(
                box.root, ".workflow/state.json", json.dumps({**state, "feature": "login.md", "milestone": "one.md"})
            )

        run = dict(s.build(1), match="`docs/features` is `planning/stories` here")
        result, printed = self.run_scenario({"run": "build", "files": s.ONE, "claude": [run], "more": OTHER}, prepare)
        self.assertEqual(result["tasks"], {"task-01-thing": "Done"}, printed)


if __name__ == "__main__":
    unittest.main()
