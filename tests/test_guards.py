"""The guards around the workflow's own files, in a project that links to this repository."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import harness

sys.path.insert(0, os.path.join(harness.KIT, "scripts"))
import files

LINK = os.path.join(harness.KIT, "link.py")
IGNORED = "/.claude/skills\n/.claude/hooks\n/.claude/workflow\n/scripts\n/.workflow/state.md\n"


class LinkedProject(unittest.TestCase):
    """A project linked to a copy of this repository, so a test never edits the real one."""

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="gaw-"))
        self.kit = os.path.join(self.base, "kit")
        for name in ("skills", "hooks", "workflow", "scripts"):
            shutil.copytree(
                os.path.join(harness.KIT, name),
                os.path.join(self.kit, name),
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        shutil.copy(LINK, self.kit)
        self.project = os.path.join(self.base, "project")
        harness.write(self.project, ".gitignore", IGNORED)
        harness.write(self.project, ".workflow/state.md", "Current node: User Review\nLast completed: Task list\n")
        harness.git(self.project, "init", "-q")
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.addCleanup(self.link, "--remove")
        self.assertEqual(self.link().returncode, 0)

    def link(self, *arguments):
        command = [sys.executable, os.path.join(self.kit, "link.py"), self.project, *arguments]
        return subprocess.run(command, capture_output=True, text=True, check=False)

    def hook(self, name, tool, tool_input, unattended=True):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.project, CLAUDE_UNATTENDED="1" if unattended else "")
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
        command = [sys.executable, os.path.join(self.project, ".claude", "hooks", name)]
        result = subprocess.run(
            command, input=json.dumps(payload), capture_output=True, text=True, env=env, check=False
        )
        self.assertIn(result.returncode, (0, 2), result.stderr)
        return result.returncode == 0


class HookTest(LinkedProject):
    def allowed(self, tool, unattended=True, **tool_input):
        return self.hook("protect-unattended.py", tool, tool_input, unattended)

    def test_an_edit_through_the_link_is_blocked(self):
        self.assertFalse(self.allowed("Edit", file_path=os.path.join(self.project, "scripts", "state.py")))
        self.assertFalse(
            self.allowed("Write", file_path=os.path.join(self.project, ".claude", "skills", "commit", "SKILL.md"))
        )

    def test_an_edit_of_the_real_file_behind_the_link_is_blocked(self):
        self.assertFalse(self.allowed("Edit", file_path=os.path.join(self.kit, "scripts", "state.py")))
        self.assertFalse(self.allowed("Write", file_path=os.path.join(self.kit, "skills", "commit", "SKILL.md")))
        self.assertFalse(
            self.allowed("Edit", file_path=os.path.join(self.project, "..", "kit", "hooks", "enforce-state.py"))
        )

    def test_a_shell_write_to_the_real_repository_is_blocked(self):
        for command in (
            f"echo x > {self.kit}/scripts/state.py",
            f"cd '{self.kit}' && sed -i s/a/b/ hooks/enforce-state.py",
            "cd .workflow && echo x > state.md",
            "cp weak.json ../kit/workflow/state-rules.json",
        ):
            with self.subTest(command):
                self.assertFalse(self.allowed("Bash", command=command))

    def test_reading_and_ordinary_work_pass(self):
        self.assertTrue(self.allowed("Bash", command=f"cat {self.kit}/scripts/state.py"))
        self.assertTrue(self.allowed("Edit", file_path=os.path.join(self.project, "src", "a.py")))
        self.assertTrue(self.allowed("Bash", command="echo x > src/a.py"))

    def test_a_test_run_may_write_its_output(self):
        self.assertTrue(self.allowed("Bash", command="python scripts/run_tests.py > artifacts/out.txt"))
        self.assertFalse(self.allowed("Bash", command="python scripts/run_tests.py; echo x > scripts/state.py"))

    def test_an_interactive_session_may_edit_the_workflow(self):
        self.assertTrue(self.allowed("Edit", unattended=False, file_path=os.path.join(self.kit, "scripts", "state.py")))

    def test_the_map_is_loaded_and_fits(self):
        command = [sys.executable, os.path.join(self.project, ".claude", "hooks", "load-workflow.py")]
        text = subprocess.run(command, capture_output=True, encoding="utf-8", check=True).stdout
        self.assertIn("## Skill index", text)
        self.assertIn("## Branching", text)
        self.assertNotIn("mermaid", text)
        self.assertLess(len(text), 10_000)

    def test_the_project_settings_are_protected(self):
        self.assertFalse(self.allowed("Edit", file_path=os.path.join(self.project, "workflow.json")))

    def test_reading_a_skill_by_its_real_path_obeys_the_state_rules(self):
        path = os.path.join(self.kit, "skills", "finish-feature", "SKILL.md")
        self.assertFalse(self.hook("enforce-state.py", "Read", {"file_path": path}))

    def test_a_missing_link_refuses_everything(self):
        self.link("--remove")
        command = [sys.executable, os.path.join(self.project, ".claude", "hooks", "protect-unattended.py")]
        self.assertEqual(subprocess.run(command, capture_output=True, check=False).returncode, 2)


class ProtectedPathTest(LinkedProject):
    """The paths a project protects come from workflow.json, by whatever name it gives them."""

    def setUp(self):
        super().setUp()
        harness.write(self.project, "workflow.json", '{"protected": ["my-notes", "docs/ideas.md"]}')

    def allowed(self, tool, **tool_input):
        return self.hook("protect-folders.py", tool, tool_input, unattended=False)

    def test_a_listed_path_is_read_only(self):
        for path in ("my-notes/a.md", "docs/ideas.md"):
            with self.subTest(path):
                self.assertFalse(self.allowed("Edit", file_path=os.path.join(self.project, path)))
                self.assertFalse(self.allowed("Bash", command=f"echo x > {path}"))
                self.assertTrue(self.allowed("Bash", command=f"cat {path}"))
        self.assertFalse(self.allowed("Bash", command="rm -rf my-notes"))

    def test_a_path_that_is_not_listed_may_change(self):
        for path in ("my-notes-2/a.md", "docs/ideas.md.bak.txt/../b.md", "src/my-notes/a.md"):
            with self.subTest(path):
                self.assertTrue(self.allowed("Edit", file_path=os.path.join(self.project, path)))

    def test_a_broken_settings_file_does_not_lift_the_protection(self):
        for text in ("{", '{"protected": "my-notes"}', '{"protected": ["."]}'):
            with self.subTest(text):
                harness.write(self.project, "workflow.json", text)
                self.assertFalse(self.allowed("Bash", command="echo x > src/a.py"))

    def test_the_list_itself_changes_only_through_the_edit_tool(self):
        # The Edit tool asks the user: templates/settings.json, "ask".
        for command in (
            "sed -i s/my-notes// workflow.json",
            "echo {} > workflow.json",
            "rm workflow.json",
            "python -c \"open('workflow.json','w')\"",
            "echo {} > .claude/settings.json",
        ):
            with self.subTest(command):
                self.assertFalse(self.allowed("Bash", command=command))
        self.assertTrue(self.allowed("Bash", command="cat workflow.json"))
        self.assertTrue(self.allowed("Edit", file_path=os.path.join(self.project, "workflow.json")))
        with open(os.path.join(harness.KIT, "templates", "settings.json"), encoding="utf-8") as handle:
            asked = json.load(handle)["permissions"]["ask"]
        self.assertTrue({"Edit(/workflow.json)", "Edit(/.claude/**)"} <= set(asked))

    def test_a_renamed_link_is_still_covered(self):
        files_link = os.path.join(self.project, "tools-link")
        harness.link_folder(os.path.join(self.kit, "skills"), files_link)
        self.addCleanup(
            lambda: os.path.lexists(files_link) and (os.rmdir if os.name == "nt" else os.remove)(files_link)
        )
        self.assertFalse(self.allowed("Bash", command="rm -rf tools-link"))


class DeleteTest(LinkedProject):
    def allowed(self, command):
        return self.hook("protect-folders.py", "Bash", {"command": command}, unattended=False)

    def test_a_folder_inside_the_project_may_be_deleted(self):
        for command in (
            "rm -rf .workflow/critic",
            "rm -f .workflow/spec.md && rm -rf .workflow/critic artifacts/*",
            f'rm -rf "{self.base}/copy"',
            'rm -rf "$S/copy"; mkdir "$S/copy"',
            "rm -rf scripts/__pycache__",
            "rm notes.md",
        ):
            with self.subTest(command):
                self.assertTrue(self.allowed(command))

    def test_a_delete_git_cannot_undo_is_blocked(self):
        for command in (
            "rm -rf .",
            "rm -rf ./*",
            "rm -rf *",
            "cd src && rm -fr ..",
            "rm -r -f /",
            "rm -rf ~",
            "rm -rf .git",
            "rm -rf .claude",
            "rm -rf scripts/",
            "rm -rf .claude/skills/*",
            f"rm -rf '{self.project}'",
            f"rm -rf {self.kit}",
            "Remove-Item -Recurse -Force scripts",
        ):
            with self.subTest(command):
                self.assertFalse(self.allowed(command))


class FingerprintTest(LinkedProject):
    def test_an_edit_git_cannot_see_is_found(self):
        before = files.workflow_files(self.project)
        harness.write(self.kit, "scripts/state.py", "# weaker\n")
        harness.write(self.kit, "skills/new/SKILL.md", "# new\n")
        self.assertEqual(files.git(self.project, "status", "--porcelain", "--", "scripts", ".claude"), "")
        changed = files.changed_workflow_files(before, files.workflow_files(self.project))
        self.assertEqual(changed, [".claude/skills/new/SKILL.md", "scripts/state.py"])


class LinkTest(LinkedProject):
    def test_linking_twice_is_fine(self):
        self.assertEqual(self.link().returncode, 0)

    def test_removing_keeps_the_repository(self):
        self.assertEqual(self.link("--remove").returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.project, "scripts")))
        self.assertTrue(os.path.isfile(os.path.join(self.kit, "scripts", "state.py")))

    def test_a_real_folder_is_never_replaced(self):
        self.link("--remove")
        harness.write(self.project, "scripts/mine.py", "keep\n")
        self.assertEqual(self.link().returncode, 1)
        self.assertEqual(self.link("--remove").returncode, 1)
        self.assertEqual(harness.read(self.project, "scripts/mine.py"), "keep\n")
        self.assertFalse(os.path.exists(os.path.join(self.project, ".claude", "skills")))

    def test_a_tracked_folder_is_refused(self):
        self.link("--remove")
        harness.write(self.project, "scripts/mine.py", "keep\n")
        harness.git(self.project, "add", "-f", "scripts/mine.py")
        shutil.rmtree(os.path.join(self.project, "scripts"))
        result = self.link()
        self.assertEqual(result.returncode, 1)
        self.assertIn("still tracks", result.stdout)

    def test_a_branch_that_still_tracks_a_folder_is_refused(self):
        # Checking such a branch out writes its files through the links.
        self.link("--remove")
        commit = ("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
        harness.git(self.project, *commit)
        harness.git(self.project, "checkout", "-q", "-b", "old")
        harness.write(self.project, "scripts/mine.py", "old\n")
        harness.git(self.project, "add", "-f", "scripts/mine.py")
        harness.git(self.project, *commit)
        harness.git(self.project, "checkout", "-q", "-")
        result = self.link()
        self.assertEqual(result.returncode, 1)
        self.assertIn("still track", result.stdout)
        self.assertIn("old", result.stdout)

    def test_a_folder_git_does_not_ignore_is_refused(self):
        self.link("--remove")
        harness.write(self.project, ".gitignore", "")
        self.assertIn("does not ignore", self.link().stdout)


if __name__ == "__main__":
    unittest.main()
