"""The commit checks of this repository."""

import os
import subprocess
import unittest

import harness
from support import ProjectTest


class CommitHookTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git_project()
        self.git("config", "core.hooksPath", os.path.join(harness.KIT, ".githooks").replace("\\", "/"))
        self.git("checkout", "-q", "-b", "topic")

    def commit(self, subject):
        command = ["git", "-C", self.root, "commit", "-q", "--allow-empty", "-m", subject]
        return subprocess.run(command, capture_output=True, encoding="utf-8", check=False).returncode == 0

    def test_only_conventional_subjects_are_accepted(self):
        for subject in ("feat(setup): Detect Rust projects", "fix: Keep the state", "refactor(core)!: Rename a field"):
            self.assertTrue(self.commit(subject), subject)
        for subject in (
            "Detect Rust projects",
            "feature(setup): Detect Rust projects",
            "fix(setup): keep the state",
            "fix(setup): Keep the state.",
            "docs(readme): " + "A" * 70,
        ):
            self.assertFalse(self.commit(subject), subject)

    def test_nothing_is_committed_on_main(self):
        self.git("checkout", "-q", "main")
        self.assertFalse(self.commit("fix(setup): Keep the state"))


if __name__ == "__main__":
    unittest.main()
