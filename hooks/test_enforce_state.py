"""Tests for the state rules: .claude/workflow/state-rules.json, enforced by
.claude/hooks/enforce-state.py and scripts/set-state.ps1.

Run from the repository root:
    python -m unittest discover -s .claude/hooks -p "test_*.py"

The expected tables below are written out by hand, apart from the rules file,
on purpose: a change to where a skill may run changes this file too, so it is
never made by accident.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HOOKS_DIR))
RULES_FILE = os.path.join(REPO_ROOT, ".claude", "workflow", "state-rules.json")
HOOK_FILE = os.path.join(HOOKS_DIR, "enforce-state.py")
SET_STATE = os.path.join(REPO_ROOT, "scripts", "set-state.ps1")

NODES = [
    "Milestone",
    "Scope",
    "Planning Session",
    "Kanban",
    "Implement Cards",
    "User Review",
    "Verify Documentation",
    "Delete PRD + Kanban",
    "Implementation Done",
]
ALL = set(NODES)
CARDS = {"Implement Cards", "User Review", "Verify Documentation"}

# Where each skill may run when no condition holds (an empty current/).
EXPECTED_INVOKE = {
    "add-milestone": {"Milestone"},
    "add-scope": {"Scope", "Implementation Done"},
    "planning-session": {"Planning Session"},
    "write-prd": {"Planning Session", "User Review"},
    "update-decisions": {"Planning Session", "User Review"},
    "post-prd-critic": set(),
    "create-kanban": {"Kanban"},
    "implement-cards": {"Implement Cards"},
    "post-implementation-critic": set(),
    "user-review": {"User Review"},
    "verify-documentation": set(),
    "documentation-critic": set(),
    "write-documentation": set(),
    "test-godot": {"Delete PRD + Kanban", "Implementation Done"},
    "finish-scope": {"Delete PRD + Kanban"},
    "release-check": {"Implementation Done"},
    "release-milestone": {"Implementation Done"},
    "commit": ALL,
    "update-state": ALL,
}
EXPECTED_UNATTENDED = {
    "add-milestone": set(),
    "add-scope": set(),
    "planning-session": set(),
    "write-prd": set(),
    "update-decisions": set(),
    "post-prd-critic": {"Planning Session"},
    "create-kanban": {"Kanban"},
    "implement-cards": CARDS | {"Implementation Done"},
    "post-implementation-critic": {"User Review"},
    "user-review": set(),
    "verify-documentation": {"Verify Documentation"},
    "documentation-critic": {"Verify Documentation"},
    "write-documentation": CARDS | {"Implementation Done"},
    "test-godot": CARDS,
    "finish-scope": set(),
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

    def state(self, node, last="Kanban"):
        self.write(
            ".state.md",
            "# State\n\nCurrent node: %s\nScope: scope-01-x.md\nMilestone: milestone-01-y.md\n\n"
            "PRD: not yet written\nKanban: not yet created\n\nLast completed: %s\n  - done\n"
            % (node, last),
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
            ["python", HOOK_FILE],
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
            for name in os.listdir(os.path.join(REPO_ROOT, ".claude", "skills"))
            if os.path.isdir(os.path.join(REPO_ROOT, ".claude", "skills", name))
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
                    ("Kanban", "Implement Cards"),
                    ("Implement Cards", "User Review"),
                    ("Verify Documentation", "Delete PRD + Kanban"),
                ]
            ),
        )

    def test_loops_run_only_where_their_skill_may_be_read(self):
        def unattended_nodes(skill):
            nodes = set()
            for rule in self.rules["skills"][skill]["unattended"]:
                nodes |= set(rule["nodes"])
            return nodes

        self.assertEqual(self.rules["loops"]["agentic"], ["Implement Cards"])
        self.assertTrue(
            set(self.rules["loops"]["agentic-fix-cards"]) <= unattended_nodes("implement-cards")
        )
        self.assertTrue(
            set(self.rules["loops"]["release-check"]) <= unattended_nodes("release-check")
        )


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

    def allowed(self, skill, node, mode="invoke", last="Kanban"):
        self.project.state(node, last)
        return HOOK.check_skill(self.project.root, skill, mode) is None

    def test_implement_cards_resumes_a_blocked_fix_card(self):
        self.project.write("current/kanban.md", "### card-01-a: A\n- Status: Blocked (x)\n")
        self.assertTrue(self.allowed("implement-cards", "User Review"))
        self.assertTrue(self.allowed("implement-cards", "Verify Documentation"))
        self.assertFalse(self.allowed("implement-cards", "Kanban"))

    def test_implement_cards_refused_after_implement_cards_without_a_blocked_card(self):
        self.project.write("current/kanban.md", "### card-01-a: A\n- Status: To do\n")
        self.assertFalse(self.allowed("implement-cards", "User Review"))
        self.assertFalse(self.allowed("implement-cards", "Verify Documentation"))

    def test_user_review_answers_a_loops_open_calls_at_its_node(self):
        self.project.write("current/critic/prd/open-calls.md", "# Open calls\n\n- F1: x\n")
        self.assertTrue(self.allowed("user-review", "Kanban"))
        self.assertFalse(self.allowed("user-review", "Verify Documentation"))
        self.project.write("current/critic/documentation/open-calls.md", "# Open calls\n- F2\n")
        self.assertTrue(self.allowed("user-review", "Verify Documentation"))

    def test_open_calls_heading_alone_is_not_a_call(self):
        self.project.write("current/critic/prd/open-calls.md", "# Open calls - prd\n")
        self.assertFalse(self.allowed("user-review", "Kanban"))

    def test_post_prd_critic_reads_at_kanban_only_during_a_recheck(self):
        self.project.write("current/critic/prd/recheck-base.md", "base")
        self.assertTrue(self.allowed("post-prd-critic", "Kanban", "unattended"))
        self.project.write("current/critic/prd/done", "clean")
        self.assertFalse(self.allowed("post-prd-critic", "Kanban", "unattended"))

    def test_create_kanban_stop_report_after_user_review_only(self):
        self.assertTrue(self.allowed("create-kanban", "Implement Cards", last="User Review"))
        self.assertFalse(self.allowed("create-kanban", "Implement Cards", last="Kanban"))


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
            {"hook_event_name": "PreToolUse", "tool_name": "Skill", "tool_input": {"skill": "x:finish-scope"}}
        )
        self.assertEqual(result.returncode, 0)

    def test_unreadable_rules_refuse_every_project_skill(self):
        self.project.write(".claude/workflow/state-rules.json", "{ not json")
        self.assertIsNotNone(HOOK.check_skill(self.project.root, "commit", "invoke"))

    def test_unknown_condition_is_refused(self):
        with open(RULES_FILE, encoding="utf-8") as handle:
            rules = json.load(handle)
        rules["skills"]["finish-scope"]["invoke"] = [{"nodes": ["*"], "when": "made-up"}]
        self.project.write(".claude/workflow/state-rules.json", json.dumps(rules))
        self.assertIsNotNone(HOOK.check_skill(self.project.root, "finish-scope", "invoke"))

    def test_missing_state_allows_only_update_state(self):
        self.project.remove(".state.md")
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
        result = self.tool("Skill", {"skill": "finish-scope"})
        self.assertEqual(result.returncode, 2)
        self.assertIn("finish-scope cannot run at 'Implementation Done'", result.stderr)

    def test_skill_tool_at_the_right_node_passes(self):
        self.assertEqual(self.tool("Skill", {"skill": "release-check"}).returncode, 0)

    def test_typed_command_at_the_wrong_node_is_blocked(self):
        result = self.project.run_hook(
            {"hook_event_name": "UserPromptExpansion", "command_name": "implement-cards"}
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["decision"], "block")

    def test_typed_command_at_the_right_node_passes(self):
        result = self.project.run_hook(
            {"hook_event_name": "UserPromptExpansion", "command_name": "release-check"}
        )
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
        path = os.path.join(self.project.root, ".state.md")
        self.assertEqual(self.tool("Write", {"file_path": path}).returncode, 2)
        self.assertEqual(self.tool("Edit", {"file_path": path}, unattended=True).returncode, 2)

    def test_shell_write_to_state_is_denied(self):
        for command in (
            "echo x > .state.md",
            "python -c \"open('.state.md','w').write('x')\"",
            "Set-Content .state.md x",
            "sed -i s/a/b/ .state.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.tool("Bash", {"command": command}).returncode, 2)

    def test_shell_read_of_state_passes(self):
        self.assertEqual(self.tool("Bash", {"command": "head -5 .state.md"}).returncode, 0)

    def test_set_state_script_is_denied_to_unattended_runs_only(self):
        command = "powershell -ExecutionPolicy Bypass -File scripts/set-state.ps1 -To Milestone"
        self.assertEqual(self.tool("Bash", {"command": command}, unattended=True).returncode, 2)
        self.assertEqual(self.tool("Bash", {"command": command}).returncode, 0)


@unittest.skipUnless(shutil.which("powershell"), "needs Windows PowerShell")
class SetStateScriptTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        subprocess.run(["git", "init", "-q", self.project.root], check=True)

    def tearDown(self):
        self.project.cleanup()

    def set_state(self, *args):
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SET_STATE,
             "-RepoRoot", self.project.root, *args],
            capture_output=True,
            text=True,
            check=False,
        )
        return result

    def node(self):
        state = HOOK.read_state(self.project.root)
        return state["node"] if state else None

    def test_a_listed_skill_move_with_its_checks_moves_the_state(self):
        self.project.state("User Review", "Implement Cards")
        self.project.write("current/kanban.md", "### card-01-a-b: A\n- Status: To do\n")
        result = self.set_state("-To", "Implement Cards")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.node(), "Implement Cards")
        self.assertEqual(HOOK.read_state(self.project.root)["last_completed"], "User Review")

    def test_a_move_whose_check_fails_writes_nothing(self):
        self.project.state("User Review", "Implement Cards")
        self.project.write("current/kanban.md", "### card-01-a-b: A\n- Status: To do\n")
        result = self.set_state("-To", "Verify Documentation")
        self.assertEqual(result.returncode, 1)
        self.assertIn("all-cards-done", result.stdout)
        self.assertEqual(self.node(), "User Review")

    def test_an_unlisted_move_is_refused(self):
        self.project.state("Implementation Done")
        result = self.set_state("-To", "Implement Cards")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no move from 'Implementation Done' to 'Implement Cards'", result.stdout)
        self.assertEqual(self.node(), "Implementation Done")

    def test_a_chain_move_is_refused_to_a_skill(self):
        self.project.state("Kanban")
        self.project.write("current/prd.md", "prd")
        self.project.write("current/kanban.md", "### card-01-a-b: A\n- Status: To do\n")
        result = self.set_state("-To", "Implement Cards")
        self.assertEqual(result.returncode, 1)
        self.assertIn("made by chain", result.stdout)
        self.assertEqual(self.node(), "Kanban")

    def test_the_chain_makes_its_own_move_and_lists_the_cards(self):
        self.project.state("Kanban", "Planning Session")
        self.project.write("current/prd.md", "prd")
        self.project.write("current/kanban.md", "### card-01-a-b: A\n- Status: To do\n")
        module = os.path.join(REPO_ROOT, "scripts", "LoopSupport.psm1")
        script = (
            f"Import-Module '{module}' -Force; "
            f"Set-WorkflowState -RepoRoot '{self.project.root}' -Destination 'Implement Cards' "
            "-By chain | Out-Null"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.node(), "Implement Cards")
        with open(os.path.join(self.project.root, ".state.md"), encoding="utf-8") as handle:
            self.assertIn("  - card-01-a-b: To do", handle.read())

    def test_the_script_finds_its_repository_without_repo_root(self):
        scripts = os.path.join(self.project.root, "scripts")
        os.makedirs(scripts)
        for name in ("set-state.ps1", "LoopSupport.psm1"):
            shutil.copy(os.path.join(REPO_ROOT, "scripts", name), scripts)
        self.project.state("Implementation Done")
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
             os.path.join(scripts, "set-state.ps1"), "-To", "Implement Cards"],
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
        """A repo whose main holds the milestone branch and project.godot at the version."""
        self.git("checkout", "-q", "-b", "main")
        self.project.write("project.godot", 'config/version="%s"\n' % version)
        self.git("add", "project.godot")
        self.git("commit", "-q", "-m", "release")
        self.git("branch", "milestone-01-y")
        if tag:
            self.git("tag", "-a", "v%s" % version, "-m", "v%s" % version)
        self.project.state("Implementation Done", "Delete PRD + Kanban")

    def test_the_release_move_checks_the_released_milestone_then_resets(self):
        self.released_repo("0.1.0", tag=True)
        result = self.set_state("-To", "Milestone")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.node(), "Milestone")
        with open(os.path.join(self.project.root, ".state.md"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("Scope: not yet picked", text)
        self.assertIn("Milestone: not yet picked", text)

    def test_the_release_move_is_refused_without_its_tag(self):
        self.released_repo("0.1.0", tag=False)
        result = self.set_state("-To", "Milestone")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the tag v0.1.0 does not exist", result.stdout)
        self.assertEqual(self.node(), "Implementation Done")

    def test_a_manual_move_keeps_last_completed(self):
        self.project.state("Implementation Done", "Delete PRD + Kanban")
        result = self.set_state("-To", "Scope", "-Manual")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.node(), "Scope")
        self.assertEqual(HOOK.read_state(self.project.root)["last_completed"], "Delete PRD + Kanban")

    def test_a_manual_move_to_an_unlisted_node_is_refused(self):
        self.project.state("Implementation Done")
        result = self.set_state("-To", "Nowhere", "-Manual")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.node(), "Implementation Done")


if __name__ == "__main__":
    unittest.main()
