"""Any project whose tests write a JUnit report: the commands come from workflow.json.

    "command": {
      "test": ["pytest", "--junitxml={junit}"],
      "lint": [["ruff", "check", "{files}"], ["ruff", "format", "--check", "{files}"]],
      "lint_files": "\\\\.py$",
      "test_files": "^tests/.+\\\\.py$",
      "test_function": "def\\\\s+(\\\\w+)\\\\s*\\\\("
    }

test_function finds a top-level function's first line, for languages that
indent a body. Without it a test file is protected whole: a card may change an
existing one only when its Tests line names the file.
"""

import os
import re
import shutil

from adapters.base import BaseAdapter, split_functions
from files import git


class Adapter(BaseAdapter):
    """See the module text."""

    def missing(self):
        if "test" not in self.config:
            return 'workflow.json has no "test" command.'
        for command in [self.config["test"], *self.config.get("lint", [])]:
            if not shutil.which(command[0]):
                return f"{command[0]} is not on PATH."
        return ""

    def suite_command(self, path, junit):
        first, *rest = self.config["test"]
        return [shutil.which(first) or first, *(part.replace("{junit}", junit) for part in rest)]

    def _linted(self, paths):
        return [path for path in paths if re.search(self.config.get("lint_files", "."), path)]

    def lint(self, paths):
        files = [path for path in self._linted(paths) if os.path.isfile(os.path.join(self.root, path))]
        if not files:
            return ""
        problems = []
        for command in self.config.get("lint", []):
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

    def source_files(self):
        return self._linted(git(self.root, "ls-files").splitlines())

    def describe(self, command):
        return "Running tests" if self.config["test"][0] in command else ""
