"""What Claude is refused before it acts, in a project that links to this repository."""

import json
import os
import subprocess
import sys
import unittest

import harness
from support import ProjectTest

from workflow.core import files
from workflow.setup import links


class GuardrailTest(ProjectTest):
    """A linked project. ask() is what Claude Code does before a tool call."""

    def setUp(self):
        super().setUp()
        links.make_link(os.path.join(self.root, ".claude", "workflow"), harness.WORKFLOW)
        links.make_link(self.skill(""), os.path.join(harness.KIT, "skills", "close-feature"))
        self.addCleanup(self.unlink)
        self.write("workflow.json", {"protected": ["my-notes", "docs/ideas.md"]})
        self.stage("User Review")
        os.makedirs(os.path.join(self.root, ".git"))

    def skill(self, file):
        return os.path.join(self.root, ".claude", "skills", "close-feature", file).rstrip("/\\")

    def unlink(self):
        for path in (os.path.join(self.root, ".claude", "workflow"), self.skill("")):
            if os.path.lexists(path):
                links.remove_link(path)

    def ask(self, event, payload, unattended=False, kind="task"):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": self.root, "CLAUDE_RUN_KIND": kind}
        env["CLAUDE_UNATTENDED"] = "1" if unattended else ""
        command = [sys.executable, os.path.join(self.root, ".claude", "workflow"), "hook", event]
        return subprocess.run(
            command, input=json.dumps(payload), env=env, capture_output=True, encoding="utf-8", check=False
        )

    def allowed(self, tool, unattended=False, kind="task", **given):
        result = self.ask("pre-tool-use", {"tool_name": tool, "tool_input": given}, unattended, kind)
        self.assertIn(result.returncode, (0, 2), result.stderr)
        return result.returncode == 0

    def assert_commands(self, allowed, *commands, unattended=False, kind="task"):
        for command in commands:
            with self.subTest(command):
                self.assertEqual(self.allowed("Bash", unattended, kind, command=command), allowed)

    def path(self, *parts):
        return os.path.join(self.root, *parts)


class SkillTest(GuardrailTest):
    def test_a_skill_at_the_wrong_stage(self):
        self.assertFalse(self.allowed("Skill", skill="close-feature"))
        self.stage("Close")
        self.assertTrue(self.allowed("Skill", skill="close-feature"))

    def test_a_typed_command_at_the_wrong_stage(self):
        result = self.ask("prompt", {"command_name": "close-feature"})
        self.assertEqual(json.loads(result.stdout)["decision"], "block")
        self.stage("Close")
        self.assertEqual(self.ask("prompt", {"command_name": "/close-feature"}).stdout, "")

    def test_a_run_reads_a_skill_only_where_it_may_follow_it(self):
        self.assertFalse(self.allowed("Read", True, file_path=self.skill("SKILL.md")))
        real = os.path.join(harness.KIT, "skills", "close-feature", "SKILL.md")
        self.assertFalse(self.allowed("Read", True, file_path=real))
        self.assertTrue(self.allowed("Read", file_path=self.skill("SKILL.md")))

    def test_a_skill_of_the_projects_own_is_not_its_business(self):
        self.write(".claude/skills/deploy/SKILL.md", "x")
        self.assertTrue(self.allowed("Skill", skill="deploy"))
        self.assertTrue(self.allowed("Skill", skill="plugin:close-feature"))


class StateTest(GuardrailTest):
    def test_only_the_stage_command_writes_the_state(self):
        self.assertFalse(self.allowed("Write", file_path=self.path(".workflow", "state.json")))
        self.assert_commands(False, "echo x > .workflow/state.json", "cd .workflow && rm state.json")
        self.assert_commands(True, "cat .workflow/state.json", "python .claude/workflow stage --to Build")


class RunTest(GuardrailTest):
    """An unattended run."""

    def test_a_run_never_changes_the_workflow(self):
        for path in (
            self.path("workflow.json"),
            self.path("CLAUDE.md"),
            self.path(".claude", "settings.json"),
            self.path(".claude", "workflow", "rules.json"),
            os.path.join(harness.WORKFLOW, "rules.json"),
            os.path.join(harness.KIT, "skills", "close-feature", "SKILL.md"),
        ):
            with self.subTest(path):
                self.assertFalse(self.allowed("Edit", True, file_path=path))
        self.assertTrue(self.allowed("Edit", True, file_path=self.path("src", "a.py")))
        kit = harness.KIT.replace("\\", "/")
        self.assert_commands(
            False,
            f"echo x > {kit}/workflow/rules.json",
            f"cd '{kit}' && sed -i s/a/b/ workflow/rules.json",
            "echo x > CLAUDE.md",
            "cp weak.json .claude/workflow/rules.json",
            unattended=True,
        )
        self.assert_commands(True, f"cat {kit}/workflow/rules.json", "echo x > src/a.py", unattended=True)

    def test_a_task_run_never_edits_the_spec(self):
        spec, tasks = self.path(".workflow", "spec.md"), self.path(".workflow", "tasks.md")
        self.assertFalse(self.allowed("Edit", True, file_path=spec))
        self.assertTrue(self.allowed("Edit", True, file_path=tasks), "it notes faults there")
        self.assertTrue(self.allowed("Edit", True, "review", file_path=spec), "the triage applies findings")
        self.assertTrue(self.allowed("Edit", file_path=spec))

    def test_a_run_uses_only_the_commands_meant_for_it(self):
        own = "python .claude/workflow"
        self.assert_commands(True, f"{own} test > artifacts/out.txt", f"{own} lint src/a.py", unattended=True)
        self.assert_commands(True, f"{own} affected-tests tests/test_a.py box", unattended=True)
        self.assert_commands(
            False,
            f"{own} stage --to Build",
            f"{own} run",
            f"{own} reviews spec; {own} publish push main",
            f"{own} test; echo x > .claude/settings.json",
            unattended=True,
        )

    def test_the_history_is_left_to_the_pipeline(self):
        commits = ("git commit -m x", "git -C . commit -am x", "git -c a=b push origin main", "cd x && git merge y")
        own = "python .claude/workflow commit -m 'docs(x): Y' docs/x.md"
        for kind in ("task", "review"):
            self.assert_commands(False, *commits, own, unattended=True, kind=kind)
        self.assert_commands(True, "git commit -m x", own, unattended=True, kind="step")
        reads = ("git log --grep commit", "git merge-base main HEAD", "git diff HEAD~1", "git show --stat")
        self.assert_commands(True, *reads, unattended=True)
        self.assert_commands(False, "git commit --no-verify -m x", unattended=True, kind="step")

    def test_the_user_may_edit_the_workflow(self):
        self.assertTrue(self.allowed("Edit", file_path=os.path.join(harness.WORKFLOW, "rules.json")))


class ProtectedTest(GuardrailTest):
    """The paths a project protects come from workflow.json, by whatever name it gives them."""

    def test_a_listed_path_is_read_only(self):
        for path in ("my-notes/a.md", "docs/ideas.md"):
            with self.subTest(path):
                self.assertFalse(self.allowed("Edit", file_path=self.path(path)))
                self.assert_commands(False, f"echo x > {path}")
                self.assert_commands(True, f"cat {path}")

    def test_a_path_that_is_not_listed_may_change(self):
        for path in ("my-notes-2/a.md", "docs/b.md", "src/my-notes/a.md"):
            with self.subTest(path):
                self.assertTrue(self.allowed("Edit", file_path=self.path(path)))

    def test_a_run_never_changes_what_it_is_judged_by(self):
        self.write(
            "workflow.json", {"conventions": "docs/style.md", "adapter": "tools/adapter.py", "judged_by": ["a.cfg"]}
        )
        for path in ("docs/style.md", "tools/adapter.py", "a.cfg", "ruff.toml", "web/eslint.config.js"):
            with self.subTest(path):
                self.assertFalse(self.allowed("Edit", unattended=True, file_path=self.path(path)))
                self.assertTrue(self.allowed("Edit", file_path=self.path(path)), "the user's own session may")
                self.assert_commands(False, f"echo x > {path}", unattended=True)
                self.assert_commands(True, f"cat {path}", unattended=True)

    def test_a_file_with_other_things_in_it_may_change(self):
        for path in ("pyproject.toml", "package.json", "src/ruff.py"):
            with self.subTest(path):
                self.assertTrue(self.allowed("Edit", unattended=True, file_path=self.path(path)))

    def test_a_broken_settings_file_does_not_lift_the_protection(self):
        for text in ("{", '{"protected": "my-notes"}', '{"protected": ["."]}'):
            with self.subTest(text):
                self.write("workflow.json", text)
                self.assert_commands(False, "echo x > src/a.py")

    def test_the_list_itself_changes_only_through_the_edit_tool(self):
        self.assert_commands(
            False,
            "sed -i s/my-notes// workflow.json",
            "rm workflow.json",
            "python -c \"open('workflow.json','w')\"",
            "echo {} > .claude/settings.json",
        )
        self.assert_commands(True, "cat workflow.json")
        self.assertTrue(self.allowed("Edit", file_path=self.path("workflow.json")))
        with open(os.path.join(harness.KIT, "templates", "settings.json"), encoding="utf-8") as handle:
            asked = json.load(handle)["permissions"]["ask"]
        self.assertTrue({"Edit(/workflow.json)", "Edit(/.claude/**)"} <= set(asked), "the user is asked")


class DeleteTest(GuardrailTest):
    def test_a_folder_inside_the_project_may_go(self):
        self.assert_commands(
            True,
            "rm -rf .workflow/reviews",
            "rm -f .workflow/spec.md && rm -rf .workflow/reviews artifacts/*",
            'rm -rf "$S/copy"; mkdir "$S/copy"',
            "rm -rf src/__pycache__",
            "rm notes.md",
        )

    def test_what_git_cannot_bring_back_stays(self):
        self.assert_commands(
            False,
            "rm -rf .",
            "rm -rf ./*",
            "cd src && rm -fr ..",
            "rm -r -f /",
            "rm -rf /*",
            "rm -rf //",
            "Remove-Item -Recurse Q:/",
            "rm -rf ~",
            "rm -rf .git",
            "rm -rf .claude",
            "rm -rf .claude/skills/close-feature/*",
            "rm -rf my-notes",
            f"rm -rf '{self.root}'",
            f"rm -rf {harness.KIT}",
            "Remove-Item -Recurse -Force .claude/workflow",
            "git clean -fdx",
        )

    def test_a_link_by_another_name_is_found(self):
        links.make_link(self.path("tools"), os.path.join(harness.KIT, "templates"))
        self.addCleanup(links.remove_link, self.path("tools"))
        self.assert_commands(False, "rm -rf tools")


class HookTest(GuardrailTest):
    def test_the_guide_is_loaded_and_fits(self):
        text = self.ask("session-start", {}).stdout
        self.assertIn("## Skills", text)
        self.assertLess(len(text), 10_000)

    def test_a_guardrail_that_fails_refuses(self):
        self.write("workflow.json", "{}")
        self.assertEqual(self.ask("pre-tool-use", {"tool_name": "Bash", "tool_input": "not an object"}).returncode, 2)

    def test_a_missing_link_refuses_everything(self):
        self.unlink()
        self.assertEqual(self.ask("pre-tool-use", {}).returncode, 2)


class FingerprintTest(unittest.TestCase):
    def test_every_file_a_run_follows_is_covered(self):
        found = files.workflow_files()
        for path in ("workflow/rules.json", "workflow/pipeline/build.py", "skills/build-tasks/SKILL.md"):
            self.assertIn(path, found)
        changed = files.changed_workflow_files(found, {**found, "skills/new/SKILL.md": "x", "workflow/rules.json": "y"})
        self.assertEqual(changed, ["skills/new/SKILL.md", "workflow/rules.json"])


if __name__ == "__main__":
    unittest.main()
