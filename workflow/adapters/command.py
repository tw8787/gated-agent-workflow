"""Any project whose tests write a JUnit report: the commands come from workflow.json.

    "command": {
      "test": ["pytest", "--junitxml={junit}"],
      "test_name": ["-k", "{name}"],
      "prepare": [["npm", "ci"]],
      "lint": [["ruff", "check", "{files}"], ["ruff", "format", "--check", "{files}"]],
      "lint_files": "\\\\.py$",
      "test_files": "^tests/.+\\\\.py$",
      "test_function": "def\\\\s+(\\\\w+)\\\\s*\\\\(",
      "test_prefix": "test"
    }

Test files to run are added to the end of test; test_name is added to run one
test. prepare holds the commands that make a new checkout ready, such as installing
packages. test_function finds a top-level function's first line, for languages that
indent a body. Without it a test file is protected whole: a task may change an
existing one only when its Tests line names the file. test_prefix tells its tests
from its helpers.
"""

import os
import re
import shutil
import subprocess

from workflow.adapters.base import BaseAdapter, split_functions
from workflow.core.files import git


class Adapter(BaseAdapter):
    """See the module text."""

    def missing(self):
        if not self.config.get("test"):
            return 'workflow.json has no test command. Give it under "command", as "test".'
        for command in [self.config["test"], *self._linters(), *(self.config.get("prepare") or [])]:
            if not shutil.which(command[0]):
                return f"{command[0]} is not on PATH."
        return ""

    def suite_command(self, path, junit, files=(), name=""):
        first, *rest = self.config["test"]
        one = [part.replace("{name}", name) for part in self.config.get("test_name", [])] if name else []
        return [shutil.which(first) or first, *(part.replace("{junit}", junit) for part in rest), *one, *files]

    def prepare(self, path):
        if os.path.realpath(path) == os.path.realpath(self.root):
            return ""  # the project itself is ready, or its own tests would not run
        for command in self.config.get("prepare") or []:
            first, *rest = command
            result = subprocess.run(
                [shutil.which(first) or first, *rest], cwd=path, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, encoding="utf-8", errors="replace", check=False,
            )  # fmt: skip
            if result.returncode:
                last = "\n".join((result.stdout + result.stderr).strip().splitlines()[-5:])
                return f"{' '.join(command)} failed (exit code {result.returncode}). {last}"
        return ""

    def _linters(self):
        return [command for command in self.config.get("lint") or [] if command]

    def has_lint(self):
        return bool(self._linters())

    def _linted(self, paths):
        return [path for path in paths if re.search(self.config.get("lint_files", "."), path)]

    def lint(self, paths):
        files = [path for path in self._linted(paths) if os.path.isfile(os.path.join(self.root, path))]
        if not files:
            return ""
        problems = []
        for command in self._linters():
            expanded = []
            for part in command:
                expanded += files if part == "{files}" else [part]
            problems.append(self.tool(expanded))
        return "\n".join(problem for problem in problems if problem)

    def is_test_file(self, path):
        return re.search(self.config.get("test_files", r"^tests/"), path) is not None

    def functions(self, text):
        pattern = self.config.get("test_function")
        return split_functions(text, pattern) if pattern else None

    def is_test(self, name):
        return name.lower().startswith(self.config.get("test_prefix", "test").lower())

    def source_files(self):
        return self._linted(git(self.root, "ls-files").splitlines())
