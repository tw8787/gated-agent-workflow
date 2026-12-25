"""Where every skill may run, and every move between stages.

The tables are written out by hand, apart from rules.json, on purpose: a change
to where a skill may run changes this file too, so it is never made by accident.
"""

import json
import os
import unittest
from unittest import mock

import harness
from support import ProjectTest

from workflow.core import rules, state
from workflow.core.files import write_text

STAGES = [
    "Milestone", "Feature", "Planning", "Tasks", "Build", "User Review", "Documentation", "Close", "Feature Closed",
]  # fmt: skip
WORK = {"Build", "User Review", "Documentation"}
# Where each skill may run when no condition holds.
INVOKED = {
    "add-milestone": {"Milestone"},
    "add-feature": {"Feature", "Feature Closed"},
    "plan-feature": {"Planning"},
    "write-spec": {"Planning", "User Review"},
    "record-decision": {"Planning", "User Review"},
    "review-spec": set(),
    "create-tasks": {"Tasks"},
    "build-tasks": {"Build"},
    "review-build": set(),
    "user-review": {"User Review"},
    "verify-documentation": set(),
    "review-documentation": set(),
    "write-documentation": set(),
    "close-feature": {"Close"},
    "release-check": {"Feature Closed"},
    "release-milestone": {"Feature Closed"},
}
UNATTENDED = {
    **dict.fromkeys(INVOKED, set()),
    "review-spec": {"Planning"},
    "create-tasks": {"Tasks"},
    "build-tasks": WORK | {"Feature Closed"},
    "review-build": {"User Review"},
    "verify-documentation": {"Documentation"},
    "review-documentation": {"Documentation"},
    "write-documentation": WORK | {"Feature Closed"},
    "release-check": {"Feature Closed"},
}


class FileTest(unittest.TestCase):
    def setUp(self):
        self.rules = rules.load()

    def test_the_stages(self):
        self.assertEqual(self.rules["stages"], STAGES)

    def test_every_skill_has_an_entry_and_every_entry_a_skill(self):
        folders = sorted(os.listdir(os.path.join(harness.KIT, "skills")))
        self.assertEqual(sorted(self.rules["skills"]), folders)
        self.assertEqual(sorted(INVOKED), folders)

    def test_moves_join_known_stages(self):
        for move in self.rules["moves"]:
            self.assertTrue({move["from"], move["to"]} <= set(STAGES), move)
            self.assertTrue(set(move["by"]) <= {"pipeline", "skill"}, move)
            self.assertTrue(move["note"])

    def test_the_pipeline_makes_three_moves(self):
        moves = {(move["from"], move["to"]) for move in self.rules["moves"] if "pipeline" in move["by"]}
        self.assertEqual(moves, {("Tasks", "Build"), ("Build", "User Review"), ("Documentation", "Close")})

    def test_a_command_runs_only_where_its_skill_may_be_read(self):
        self.assertEqual(rules.command_stages("build"), ["Build"])
        self.assertTrue(set(rules.command_stages("build-fixes")) <= UNATTENDED["build-tasks"])
        self.assertTrue(set(rules.command_stages("release-check")) <= UNATTENDED["release-check"])


class SkillTest(ProjectTest):
    def allowed(self, skill, stage, unattended=False, last="Tasks"):
        return not rules.refusal(self.root, skill, state.State(stage, last_completed=last), unattended)

    def test_each_skill_runs_exactly_at_its_stages(self):
        for unattended, table in ((False, INVOKED), (True, UNATTENDED)):
            for skill, stages in table.items():
                for stage in STAGES:
                    with self.subTest(skill=skill, stage=stage, unattended=unattended):
                        self.assertEqual(self.allowed(skill, stage, unattended), stage in stages)

    def test_a_blocked_fix_task_is_resumed_where_it_was(self):
        self.task("Blocked - x")
        self.assertTrue(self.allowed("build-tasks", "User Review"))
        self.assertTrue(self.allowed("build-tasks", "Documentation"))
        self.assertFalse(self.allowed("build-tasks", "Tasks"))
        self.task("To do")
        self.assertFalse(self.allowed("build-tasks", "User Review"))

    def test_the_user_answers_open_questions_where_they_came_up(self):
        self.question("spec")
        self.assertTrue(self.allowed("user-review", "Tasks"))
        self.assertFalse(self.allowed("user-review", "Documentation"))
        self.write(".workflow/reviews/spec/answers.json", {"r1-1": "The first."})
        self.assertFalse(self.allowed("user-review", "Tasks"))

    def test_the_spec_is_reviewed_at_tasks_only_in_a_recheck(self):
        self.write(".workflow/reviews/spec/recheck.md", "spec")
        self.assertTrue(self.allowed("review-spec", "Tasks", unattended=True))
        self.write(".workflow/reviews/spec/result.json", {"result": "clean"})
        self.assertFalse(self.allowed("review-spec", "Tasks", unattended=True))

    def test_what_cannot_be_read_is_refused(self):
        self.assertTrue(rules.refusal(self.root, "plan-feature", None, False))
        self.assertTrue(rules.refusal(self.root, "plan-feature", state.State("Somewhere"), False))
        self.assertTrue(rules.refusal(self.root, "a-new-skill", state.State("Planning"), False))
        broken = rules.load()
        broken["skills"]["plan-feature"]["invoke"] = [{"stages": ["*"], "when": "made-up"}]
        with mock.patch.object(rules, "load", return_value=broken):
            self.assertIn("made-up", rules.refusal(self.root, "plan-feature", state.State("Planning"), False))
        with mock.patch.object(rules, "read_text", return_value="{"):
            self.assertIn("not valid JSON", rules.refusal(self.root, "plan-feature", state.State("Planning"), False))


class StageTest(ProjectTest):
    """The stage command, on a real repository."""

    def setUp(self):
        super().setUp()
        self.git_project()

    def move(self, *arguments):
        return self.workflow("stage", "--to", *arguments)

    def assert_refused(self, result, reason, stage):
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(reason, result.stdout)
        self.assertEqual(self.stage_now()["stage"], stage)

    def test_a_move_whose_checks_hold(self):
        self.stage("User Review")
        self.task("To do")
        self.assertEqual(self.move("Build").returncode, 0)
        now = self.stage_now()
        self.assertEqual((now["stage"], now["last_completed"]), ("Build", "User Review"))

    def test_a_move_whose_check_fails_writes_nothing(self):
        self.stage("User Review")
        self.task("To do")
        self.assert_refused(self.move("Documentation"), "1 task(s) are not Done", "User Review")

    def test_a_gate_waits_for_its_review(self):
        for stage, destination, kind in (("Planning", "Tasks", "spec"), ("User Review", "Documentation", "build")):
            with self.subTest(stage):
                self.stage(stage)
                self.write(".workflow/spec.md", "spec")
                self.task("Done")
                self.assert_refused(self.move(destination), f"the review of the {kind} is not finished", stage)
                self.write(f".workflow/reviews/{kind}/result.json", {"result": "clean"})
                self.assertEqual(self.move(destination).returncode, 0)

    def test_planning_ends_only_when_the_documents_are_committed(self):
        self.stage("Planning")
        self.write(".workflow/spec.md", "spec")
        self.write(".workflow/reviews/spec/result.json", {"result": "clean"})
        self.write("docs/decisions.md", "new\n")
        self.assert_refused(self.move("Tasks"), "these documents are not committed: docs/decisions.md", "Planning")

    def test_the_build_starts_only_when_a_task_names_every_new_constant(self):
        spec = "## Constants\n| `OLD` | 1 |\n| `RETURN_SPEED` (new) | 420 |\n\n## Build order\n"
        self.write(".workflow/spec.md", spec)
        self.write(".workflow/tasks.md", "- Spec section: [A](#a); constants: BOW_RETURN_SPEED\n")
        reason = state.check(self.root, "constants-in-tasks", "", "")
        self.assertEqual(reason, "no task names the spec's new constants RETURN_SPEED")
        self.write(".workflow/tasks.md", "- Spec section: [A](#a); constants: RETURN_SPEED (new)\n")
        self.assertEqual(state.check(self.root, "constants-in-tasks", "", ""), "")

    def test_a_move_the_rules_do_not_have(self):
        self.stage("Feature Closed")
        self.assert_refused(self.move("Build"), "There is no move from 'Feature Closed' to 'Build'", "Feature Closed")

    def test_the_pipelines_moves_are_not_a_skills(self):
        self.stage("Tasks")
        self.write(".workflow/spec.md", "spec")
        self.task("To do")
        self.assert_refused(self.move("Build"), "made by the pipeline", "Tasks")
        self.assertEqual(state.move(self.root, "Build", by="pipeline").stage, "Build")

    def release(self, tag):
        self.write("version.txt", "version=0.1.0\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore(repo): Release")
        self.git("branch", "milestone-01-y")
        if tag:
            self.git("tag", "-a", "v0.1.0", "-m", "v0.1.0")
        self.stage("Feature Closed", "Close")

    def test_a_release_is_checked_and_then_forgotten(self):
        self.release(tag=True)
        result = self.move("Milestone")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual((self.stage_now()["feature"], self.stage_now()["milestone"]), ("", ""))

    def test_a_release_without_its_tag(self):
        self.release(tag=False)
        self.assert_refused(self.move("Milestone"), "the tag v0.1.0 does not exist", "Feature Closed")

    def test_the_user_may_direct_any_move_to_a_known_stage(self):
        self.stage("Feature Closed", "Close")
        self.assertEqual(self.move("Feature", "--manual").returncode, 0)
        self.assertEqual(self.stage_now()["last_completed"], "Close")
        self.assert_refused(self.move("Nowhere", "--manual"), "is not a stage", "Feature")
        self.assertEqual(self.move("Build", "--feature", "x").returncode, 2)

    def test_a_missing_state_is_made_again_by_hand(self):
        self.assertEqual(self.move("Planning", "--manual", "--feature", "feature-01-x.md").returncode, 0)
        self.assertEqual(self.stage_now()["feature"], "feature-01-x.md")

    def test_clearing_a_feature_waits_for_its_merge(self):
        self.write(".workflow/spec.md", "spec")
        self.stage("Build")
        self.assertEqual(self.workflow("clear-feature").returncode, 2)
        self.stage("Close")
        self.git("branch", "milestone-01-y")
        self.git("checkout", "-q", "-b", "feature-01-x")
        self.git("commit", "-q", "--allow-empty", "-m", "feat(x): Work")
        self.assertIn("not merged", self.workflow("clear-feature").stdout)
        self.assertTrue(self.read(".workflow/spec.md"))
        self.git("branch", "-f", "milestone-01-y", "feature-01-x")
        write_text(os.path.join(self.root, ".workflow/reviews/spec/result.json"), json.dumps({}))
        self.assertEqual(self.workflow("clear-feature").returncode, 0)
        self.assertEqual((self.read(".workflow/spec.md"), self.read(".workflow/reviews/spec/result.json")), ("", ""))


if __name__ == "__main__":
    unittest.main()
