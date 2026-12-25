"""The commit checks of this repository."""

import os
import shutil
import subprocess
import sys
import unittest

import harness
from support import ProjectTest

PYTHON, KIT = sys.executable.replace("\\", "/"), harness.KIT.replace("\\", "/")


class CommitHookTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git_project()
        hooks = os.path.join(self.base, "hooks")
        shutil.copytree(os.path.join(harness.KIT, ".githooks"), hooks)
        harness.write(hooks, "commit-msg", f'#!/bin/sh\nexec "{PYTHON}" "{KIT}/workflow" check-message "$1"\n')
        os.chmod(os.path.join(hooks, "commit-msg"), 0o755)
        self.git("config", "core.hooksPath", hooks)
        self.git("checkout", "-q", "-b", "topic")

    def commit(self, subject):
        command = ["git", "-C", self.root, "commit", "-q", "--allow-empty", "-m", subject]
        return subprocess.run(command, capture_output=True, encoding="utf-8", check=False).returncode == 0

    def test_the_rules_of_the_workflow_apply(self):
        for subject in ("feat(setup): Detect Rust projects", "refactor(core)!: Rename a field"):
            self.assertTrue(self.commit(subject), subject)
        for subject in (
            "Detect Rust projects",
            "ci(repository): Test on Linux",
            "fix: Keep the state",
            "fix(task-01): Keep",
        ):
            self.assertFalse(self.commit(subject), subject)

    def test_documentation_is_committed_apart_from_code(self):
        for path in ("docs/a.md", "a.py", "README.md"):
            self.write(path, "x\n")
        self.git("add", "docs/a.md", "a.py")
        self.assertFalse(self.commit("feat(a): Add A"))
        self.git("reset", "-q", "a.py")
        self.git("add", "README.md")
        self.assertTrue(self.commit("docs(a): Describe A"))

    def test_nothing_is_committed_on_main(self):
        self.git("checkout", "-q", "main")
        self.assertFalse(self.commit("fix(setup): Keep the state"))


if __name__ == "__main__":
    unittest.main()
