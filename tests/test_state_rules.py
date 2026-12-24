"""Tests for the state rules: .claude/workflow/state-rules.json, enforced by
hooks/enforce-state.py and scripts/set_state.py.

    python tests/test_state_rules.py

The expected tables below are written out by hand, apart from the rules file,
on purpose: a change to where a skill may run changes this file too, so it is
never made by accident.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_FILE = os.path.join(REPO_ROOT, "workflow", "state-rules.json")
HOOK_FILE = os.path.join(REPO_ROOT, "hooks", "enforce-state.py")
SET_STATE = os.path.join(REPO_ROOT, "scripts", "set_state.py")
VERSION = {"file": "version.txt", "pattern": "^version=(.+)$"}

NODES = [
    "Milestone",
    "Feature",
    "Planning Session",
    "Tasks",
    "Implement Tasks",
    "User Review",
    "Verify Documentation",
    "Close Feature",
    "Implementation Done",
]
ALL = set(NODES)
CARDS = {"Implement Tasks", "User Review", "Verify Documentation"}

# Where each skill may run when no condition holds (no spec, tasks, or critic files).
EXPECTED_INVOKE = {
    "add-milestone": {"Milestone"},
    "add-feature": {"Feature", "Implementation Done"},
    "planning-session": {"Planning Session"},
    "write-spec": {"Planning Session", "User Review"},
    "update-decisions": {"Planning Session", "User Review"},
    "spec-critic": set(),
    "create-tasks": {"Tasks"},
    "implement-tasks": {"Implement Tasks"},
    "implementation-critic": set(),
    "user-review": {"User Review"},
    "verify-documentation": set(),
    "documentation-critic": set(),
    "write-documentation": set(),
    "run-tests": {"Close Feature", "Implementation Done"},
    "finish-feature": {"Close Feature"},
    "release-check": {"Implementation Done"},
    "release-milestone": {"Implementation Done"},
    "commit": ALL,
    "update-state": ALL,
}
EXPECTED_UNATTENDED = {
    "add-milestone": set(),
    "add-feature": set(),
    "planning-session": set(),
    "write-spec": set(),
    "update-decisions": set(),
    "spec-critic": {"Planning Session"},
    "create-tasks": {"Tasks"},
    "implement-tasks": CARDS | {"Implementation Done"},
    "implementation-critic": {"User Review"},
    "user-review": set(),
    "verify-documentation": {"Verify Documentation"},
    "documentation-critic": {"Verify Documentation"},
    "write-documentation": CARDS | {"Implementation Done"},
    "run-tests": CARDS,
    "finish-feature": set(),
    "release-check": {"Implementation Done"},
    "release-milestone": set(),
    "commit": {"Verify Documentation", "Implementation Done"},
    "update-state": set(),
}


def load_hook():
    """Imports enforce-state.py (its name has a hyphen) as a module."""
    spec = importlib.util.spec_from_file_location("enforce_state", HOOK_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HOOK = load_hook()


class Project:
    """A throwaway project folder: the real rules file, every skill folder, and a state."""

    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="state-rules-")
        os.makedirs(os.path.join(self.root, ".claude", "workflow"))
        shutil.copy(RULES_FILE, os.path.join(self.root, ".claude", "workflow"))
        for name in EXPECTED_INVOKE:
            os.makedirs(os.path.join(self.root, ".claude", "skills", name))

    def write(self, relative, text):
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)

    def state(self, node, last="Tasks"):
        self.write(
            ".workflow/state.md",
            "# State\n\nCurrent node: %s\nFeature: feature-01-x.md\nMilestone: milestone-01-y.md\n\n"
            "Spec: not yet written\nTasks: not yet created\n\nLast completed: %s\n  - done\n" % (node, last),
        )

    def remove(self, relative):
        os.remove(os.path.join(self.root, relative))

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_hook(self, payload, unattended=False):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        env.pop("CLAUDE_UNATTENDED", None)
        if unattended:
            env["CLAUDE_UNATTENDED"] = "1"
        return subprocess.run(
            [sys.executable, HOOK_FILE],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )


class RulesFileTest(unittest.TestCase):
    def setUp(self):
        with open(RULES_FILE, encoding="utf-8") as handle:
            self.rules = json.load(handle)

    def test_rules_list_the_nine_nodes(self):
        self.assertEqual(self.rules["nodes"], NODES)

    def test_every_skill_folder_has_an_entry(self):
        folders = sorted(
            name
            for name in os.listdir(os.path.join(REPO_ROOT, "skills"))
            if os.path.isdir(os.path.join(REPO_ROOT, "skills", name))
        )
        self.assertEqual(sorted(self.rules["skills"]), folders)
        self.assertEqual(sorted(EXPECTED_INVOKE), folders)

    def test_moves_name_listed_nodes_and_movers(self):
        for move in self.rules["moves"]:
            self.assertIn(move["from"], NODES)
            self.assertIn(move["to"], NODES)
            self.assertTrue(set(move["by"]) <= {"chain", "skill"}, move)
            self.assertTrue(move["sub_line"])

    def test_chain_moves_are_exactly_its_three(self):
        chain = sorted((m["from"], m["to"]) for m in self.rules["moves"] if "chain" in m["by"])
        self.assertEqual(
            chain,
            sorted(
                [
                    ("Tasks", "Implement Tasks"),
                    ("Implement Tasks", "User Review"),
                    ("Verify Documentation", "Close Feature"),
                ]
            ),
        )

    def test_loops_run_only_where_their_skill_may_be_read(self):
        def unattended_nodes(skill):
            nodes = set()
            for rule in self.rules["skills"][skill]["unattended"]:
                nodes |= set(rule["nodes"])
            return nodes

        self.assertEqual(self.rules["loops"]["task-loop"], ["Implement Tasks"])
        self.assertTrue(set(self.rules["loops"]["task-loop-fixes"]) <= unattended_nodes("implement-tasks"))
        self.assertTrue(set(self.rules["loops"]["release-check"]) <= unattended_nodes("release-check"))


class SkillMatrixTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()

    def tearDown(self):
        self.project.cleanup()

    def assert_matrix(self, mode, expected):
        for node in NODES:
            self.project.state(node)
            for skill, allowed in expected.items():
                reason = HOOK.check_skill(self.project.root, skill, mode)
                with self.subTest(mode=mode, skill=skill, node=node):
                    if node in allowed:
                        self.assertIsNone(reason)
                    else:
                        self.assertIsNotNone(reason)

    def test_invoke_matrix_matches_the_expected_table(self):
        self.assert_matrix("invoke", EXPECTED_INVOKE)

    def test_unattended_matrix_matches_the_expected_table(self):
        self.assert_matrix("unattended", EXPECTED_UNATTENDED)


class ConditionTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()

    def tearDown(self):
        self.project.cleanup()

    def allowed(self, skill, node, mode="invoke", last="Tasks"):
        self.project.state(node, last)
        return HOOK.check_skill(self.project.root, skill, mode) is None

    def test_implement_tasks_resumes_a_blocked_fix_task(self):
        self.project.write(".workflow/tasks.md", "### task-01-a: A\n- Status: Blocked (x)\n")
        self.assertTrue(self.allowed("implement-tasks", "User Review"))
        self.assertTrue(self.allowed("implement-tasks", "Verify Documentation"))
        self.assertFalse(self.allowed("implement-tasks", "Tasks"))

    def test_implement_tasks_refused_after_implement_tasks_without_a_blocked_task(self):
        self.project.write(".workflow/tasks.md", "### task-01-a: A\n- Status: To do\n")
        self.assertFalse(self.allowed("implement-tasks", "User Review"))
        self.assertFalse(self.allowed("implement-tasks", "Verify Documentation"))

    def test_user_review_answers_a_loops_open_calls_at_its_node(self):
        self.project.write(".workflow/critic/spec/open-calls.md", "# Open calls\n\n- F1: x\n")
        self.assertTrue(self.allowed("user-review", "Tasks"))
        self.assertFalse(self.allowed("user-review", "Verify Documentation"))
        self.project.write(".workflow/critic/documentation/open-calls.md", "# Open calls\n- F2\n")
        self.assertTrue(self.allowed("user-review", "Verify Documentation"))

    def test_open_calls_heading_alone_is_not_a_call(self):
        self.project.write(".workflow/critic/spec/open-calls.md", "# Open calls - spec\n")
        self.assertFalse(self.allowed("user-review", "Tasks"))

    def test_post_spec_critic_reads_at_tasks_only_during_a_recheck(self):
        self.project.write(".workflow/critic/spec/recheck-base.md", "base")
        self.assertTrue(self.allowed("spec-critic", "Tasks", "unattended"))
        self.project.write(".workflow/critic/spec/done", "clean")
        self.assertFalse(self.allowed("spec-critic", "Tasks", "unattended"))

    def test_create_tasks_stop_report_after_user_review_only(self):
        self.assertTrue(self.allowed("create-tasks", "Implement Tasks", last="User Review"))
        self.assertFalse(self.allowed("create-tasks", "Implement Tasks", last="Tasks"))


class FailClosedTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.project.state("Implementation Done")

    def tearDown(self):
        self.project.cleanup()

    def test_project_skill_without_an_entry_is_refused(self):
        os.makedirs(os.path.join(self.project.root, ".claude", "skills", "new-skill"))
        self.assertIsNotNone(HOOK.check_skill(self.project.root, "new-skill", "invoke"))

    def test_skill_outside_the_project_passes(self):
        result = self.project.run_hook(
            {"hook_event_name": "PreToolUse", "tool_name": "Skill", "tool_input": {"skill": "code-review"}}
        )
        self.assertEqual(result.returncode, 0)
        result = self.project.run_hook(
            {"hook_event_name": "PreToolUse", "tool_name": "Skill", "tool_input": {"skill": "x:finish-feature"}}
        )
        self.assertEqual(result.returncode, 0)

    def test_unreadable_rules_refuse_every_project_skill(self):
        self.project.write(".claude/workflow/state-rules.json", "{ not json")
        self.assertIsNotNone(HOOK.check_skill(self.project.root, "commit", "invoke"))

    def test_unknown_condition_is_refused(self):
        with open(RULES_FILE, encoding="utf-8") as handle:
            rules = json.load(handle)
        rules["skills"]["finish-feature"]["invoke"] = [{"nodes": ["*"], "when": "made-up"}]
        self.project.write(".claude/workflow/state-rules.json", json.dumps(rules))
        self.assertIsNotNone(HOOK.check_skill(self.project.root, "finish-feature", "invoke"))

    def test_missing_state_allows_only_update_state(self):
        self.project.remove(".workflow/state.md")
        self.assertIsNone(HOOK.check_skill(self.project.root, "update-state", "invoke"))
        self.assertIsNotNone(HOOK.check_skill(self.project.root, "commit", "invoke"))

    def test_unlisted_node_is_refused(self):
        self.project.state("Somewhere Else")
        self.assertIsNotNone(HOOK.check_skill(self.project.root, "commit", "invoke"))


class HookEventTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.project.state("Implementation Done")

    def tearDown(self):
        self.project.cleanup()

    def tool(self, tool, tool_input, unattended=False):
        return self.project.run_hook(
            {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input},
            unattended,
        )

    def test_skill_tool_at_the_wrong_node_is_denied(self):
        result = self.tool("Skill", {"skill": "finish-feature"})
        self.assertEqual(result.returncode, 2)
        self.assertIn("finish-feature cannot run at 'Implementation Done'", result.stderr)

    def test_skill_tool_at_the_right_node_passes(self):
        self.assertEqual(self.tool("Skill", {"skill": "release-check"}).returncode, 0)

    def test_typed_command_at_the_wrong_node_is_blocked(self):
        result = self.project.run_hook({"hook_event_name": "UserPromptExpansion", "command_name": "implement-tasks"})
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["decision"], "block")

    def test_typed_command_at_the_right_node_passes(self):
        result = self.project.run_hook({"hook_event_name": "UserPromptExpansion", "command_name": "release-check"})
        self.assertEqual(result.stdout.strip(), "")

    def test_unattended_read_of_a_skill_at_the_wrong_node_is_denied(self):
        path = os.path.join(self.project.root, ".claude", "skills", "user-review", "SKILL.md")
        self.assertEqual(self.tool("Read", {"file_path": path}, unattended=True).returncode, 2)

    def test_unattended_read_of_a_skill_at_the_right_node_passes(self):
        path = os.path.join(self.project.root, ".claude", "skills", "release-check", "SKILL.md")
        self.assertEqual(self.tool("Read", {"file_path": path}, unattended=True).returncode, 0)

    def test_interactive_read_of_any_skill_passes(self):
        path = os.path.join(self.project.root, ".claude", "skills", "user-review", "SKILL.md")
        self.assertEqual(self.tool("Read", {"file_path": path}).returncode, 0)

    def test_direct_state_edit_is_denied_in_every_session(self):
        path = os.path.join(self.project.root, ".workflow/state.md")
        self.assertEqual(self.tool("Write", {"file_path": path}).returncode, 2)
        self.assertEqual(self.tool("Edit", {"file_path": path}, unattended=True).returncode, 2)

    def test_shell_write_to_state_is_denied(self):
        for command in (
            "echo x > .workflow/state.md",
            "python -c \"open('.workflow/state.md','w').write('x')\"",
            "Set-Content .workflow/state.md x",
            "sed -i s/a/b/ .workflow/state.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.tool("Bash", {"command": command}).returncode, 2)

    def test_shell_read_of_state_passes(self):
        self.assertEqual(self.tool("Bash", {"command": "head -5 .workflow/state.md"}).returncode, 0)

    def test_set_state_script_is_denied_to_unattended_runs_only(self):
        command = "python scripts/set_state.py --to Milestone"
        self.assertEqual(self.tool("Bash", {"command": command}, unattended=True).returncode, 2)
        self.assertEqual(self.tool("Bash", {"command": command}).returncode, 0)


class SetStateScriptTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        subprocess.run(["git", "init", "-q", self.project.root], check=True)

    def tearDown(self):
        self.project.cleanup()

    def set_state(self, *args):
        result = subprocess.run(
            [sys.executable, SET_STATE, "--root", self.project.root, *args],
            capture_output=True,
            text=True,
            check=False,
        )
        return result

    def node(self):
        state = HOOK.read_state(self.project.root)
        return state["node"] if state else None

    def test_a_listed_skill_move_with_its_checks_moves_the_state(self):
        self.project.state("User Review", "Implement Tasks")
        self.project.write(".workflow/tasks.md", "### task-01-a-b: A\n- Status: To do\n")
        result = self.set_state("--to", "Implement Tasks")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.node(), "Implement Tasks")
        self.assertEqual(HOOK.read_state(self.project.root)["last_completed"], "User Review")

    def test_a_move_whose_check_fails_writes_nothing(self):
        self.project.state("User Review", "Implement Tasks")
        self.project.write(".workflow/tasks.md", "### task-01-a-b: A\n- Status: To do\n")
        result = self.set_state("--to", "Verify Documentation")
        self.assertEqual(result.returncode, 1)
        self.assertIn("all-tasks-done", result.stdout)
        self.assertEqual(self.node(), "User Review")

    def test_a_gate_is_not_passed_before_its_critics_have_finished(self):
        for node, destination, loop in (
            ("Planning Session", "Tasks", "spec"),
            ("User Review", "Verify Documentation", "implementation"),
        ):
            with self.subTest(node):
                self.project.state(node, "Implement Tasks")
                self.project.write(".workflow/spec.md", "spec")
                self.project.write(".workflow/tasks.md", "### task-01-a-b: A\n- Status: Done\n")
                result = self.set_state("--to", destination)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"the {loop} critic loop is not done", result.stdout)
                self.project.write(f".workflow/critic/{loop}/done", "clean\n")
                self.assertEqual(self.set_state("--to", destination).returncode, 0)
                self.assertEqual(self.node(), destination)

    def test_planning_ends_only_when_every_changed_document_is_committed(self):
        self.project.state("Planning Session", "Feature")
        self.project.write(".workflow/spec.md", "spec")
        self.project.write(".workflow/critic/spec/done", "clean\n")
        self.project.write("docs/documentation/stats.md", "a link update-decisions repointed\n")
        result = self.set_state("--to", "Tasks")
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/ has uncommitted changes", result.stdout)
        self.assertEqual(self.node(), "Planning Session")

    def test_an_unlisted_move_is_refused(self):
        self.project.state("Implementation Done")
        result = self.set_state("--to", "Implement Tasks")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no move from 'Implementation Done' to 'Implement Tasks'", result.stdout)
        self.assertEqual(self.node(), "Implementation Done")

    def test_a_chain_move_is_refused_to_a_skill(self):
        self.project.state("Tasks")
        self.project.write(".workflow/spec.md", "spec")
        self.project.write(".workflow/tasks.md", "### task-01-a-b: A\n- Status: To do\n")
        result = self.set_state("--to", "Implement Tasks")
        self.assertEqual(result.returncode, 1)
        self.assertIn("made by chain", result.stdout)
        self.assertEqual(self.node(), "Tasks")

    def test_the_build_starts_only_when_a_task_names_every_new_constant(self):
        self.project.state("Tasks", "Planning Session")
        self.project.write(
            ".workflow/spec.md",
            "## Design details\n| `Helper` (new) | a class |\n\n## Constants\n| Constant | Value |\n|---|---|\n"
            "| `OLD_SPEED` | 1 |\n| `RETURN_SPEED` (new) | 420 |\n\n## Build order\n",
        )
        task = "### task-01-a-b: A\n- Spec section: [A](spec.md#a)%s\n- Status: To do\n"
        self.project.write(".workflow/tasks.md", task % "; constants: BOW_RETURN_SPEED")
        code = "import sys, state; print(state.check(sys.argv[1], 'constants-in-tasks', '', ''))"

        def reason():
            command = [sys.executable, "-c", code, self.project.root]
            scripts = os.path.join(REPO_ROOT, "scripts")
            return subprocess.run(command, check=False, cwd=scripts, capture_output=True, text=True).stdout.strip()

        self.assertEqual(reason(), "no task names the spec's new constants RETURN_SPEED")
        self.project.write(".workflow/tasks.md", task % "; constants: RETURN_SPEED (new)")
        self.assertEqual(reason(), "")

    def test_the_chain_makes_its_own_move_and_lists_the_tasks(self):
        self.project.state("Tasks", "Planning Session")
        self.project.write(".workflow/spec.md", "spec")
        self.project.write(".workflow/tasks.md", "### task-01-a-b: A\n- Status: To do\n")
        code = "import sys, state; state.move(sys.argv[1], 'Implement Tasks', by='chain')"
        result = subprocess.run(
            [sys.executable, "-c", code, self.project.root],
            cwd=os.path.join(REPO_ROOT, "scripts"),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.node(), "Implement Tasks")
        with open(os.path.join(self.project.root, ".workflow/state.md"), encoding="utf-8") as handle:
            self.assertIn("  - task-01-a-b: To do", handle.read())

    def test_the_script_uses_the_folder_it_runs_in(self):
        self.project.state("Implementation Done")
        result = subprocess.run(
            [sys.executable, SET_STATE, "--to", "Implement Tasks"],
            cwd=self.project.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("STATE_RESULT: refused", result.stdout)
        self.assertIn("no move from 'Implementation Done'", result.stdout)

    def git(self, *args):
        subprocess.run(
            ["git", "-C", self.project.root, "-c", "user.name=t", "-c", "user.email=t@t", *args],
            check=True,
            capture_output=True,
        )

    def released_repo(self, version, tag):
        """A repo whose main holds the milestone branch and the version file at the version."""
        self.git("checkout", "-q", "-b", "main")
        self.project.write("version.txt", "version=%s\n" % version)
        self.project.write(
            "workflow.json",
            json.dumps(
                {
                    "name": "T",
                    "adapter": "command",
                    "conventions": "c.md",
                    "version": VERSION,
                    "command": {"test": ["true"]},
                }
            ),
        )
        self.git("add", "version.txt", "workflow.json")
        self.git("commit", "-q", "-m", "release")
        self.git("branch", "milestone-01-y")
        if tag:
            self.git("tag", "-a", "v%s" % version, "-m", "v%s" % version)
        self.project.state("Implementation Done", "Close Feature")

    def test_the_release_move_checks_the_released_milestone_then_resets(self):
        self.released_repo("0.1.0", tag=True)
        result = self.set_state("--to", "Milestone")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.node(), "Milestone")
        with open(os.path.join(self.project.root, ".workflow/state.md"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("Feature: not yet picked", text)
        self.assertIn("Milestone: not yet picked", text)

    def test_the_release_move_is_refused_without_its_tag(self):
        self.released_repo("0.1.0", tag=False)
        result = self.set_state("--to", "Milestone")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the tag v0.1.0 does not exist", result.stdout)
        self.assertEqual(self.node(), "Implementation Done")

    def test_a_manual_move_keeps_last_completed(self):
        self.project.state("Implementation Done", "Close Feature")
        result = self.set_state("--to", "Feature", "--manual")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.node(), "Feature")
        self.assertEqual(HOOK.read_state(self.project.root)["last_completed"], "Close Feature")

    def test_a_manual_move_to_an_unlisted_node_is_refused(self):
        self.project.state("Implementation Done")
        result = self.set_state("--to", "Nowhere", "--manual")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.node(), "Implementation Done")


if __name__ == "__main__":
    unittest.main()
