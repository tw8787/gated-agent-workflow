"""A throwaway project for the tests that need a stage, a git repository, or both."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import harness

CONFIG = {
    "name": "Test",
    "adapter": "command",
    "conventions": "docs/conventions.md",
    "version": {"file": "version.txt", "pattern": "^version=(.+)$"},
    "command": {"test": [sys.executable, os.path.join(harness.FAKES, "fake_pytest.py"), "--junitxml={junit}"]},
}


def rmtree(path):
    def writable(function, name, _):
        os.chmod(name, 0o700)
        function(name)

    shutil.rmtree(path, onerror=writable)


class ProjectTest(unittest.TestCase):
    """Gives each test self.root, an empty project. git_project() makes it a repository."""

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="gaw-"))
        self.root = os.path.join(self.base, "project")
        os.makedirs(self.root)
        self.addCleanup(rmtree, self.base)

    def write(self, path, text):
        harness.write(self.root, path, text if isinstance(text, str) else json.dumps(text))

    def read(self, path):
        return harness.read(self.root, path)

    def git(self, *arguments):
        return harness.git(self.root, *arguments)

    def git_project(self, config=None):
        self.git("init", "-q", "-b", "main")
        for name, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            self.git("config", name, value)
        self.write(".gitignore", "/.workflow/\n/artifacts/\n")
        self.write("workflow.json", {**CONFIG, **(config or {})})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore(repo): Start")

    def stage(self, stage, last="Tasks", feature="feature-01-x.md", milestone="milestone-01-y.md"):
        given = {"stage": stage, "last_completed": last, "feature": feature, "milestone": milestone}
        self.write(".workflow/state.json", {"schema": 1, **given})

    def stage_now(self):
        return json.loads(self.read(".workflow/state.json"))

    def task(self, status):
        self.write(".workflow/tasks.md", f"### task-01-a: A\n- Status: {status}\n")

    def question(self, kind):
        """Leaves an open question in a review."""
        verdict = {"title": "A", "severity": "minor", "verdict": "question", "reason": "r", "question": "Which?"}
        self.write(f".workflow/reviews/{kind}/round-1-triage.json", {"verdicts": [verdict]})

    def workflow(self, *arguments, stdin="", **environment):
        """Runs the workflow's command in the project."""
        env = {**os.environ, "WORKFLOW_QUIET": "1", **environment}
        command = [sys.executable, harness.WORKFLOW, *arguments]
        return subprocess.run(
            command, cwd=self.root, env=env, input=stdin, capture_output=True, encoding="utf-8", check=False
        )
