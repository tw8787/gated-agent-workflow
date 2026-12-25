"""The adapter the sandbox project brings: it has a generated file beside each source file, as some tools make."""

import os
import re
import sys

from workflow.adapters.base import BaseAdapter, split_functions


class Adapter(BaseAdapter):
    def missing(self):
        return ""

    def suite_command(self, path, junit, files=(), name=""):
        return [sys.executable, os.path.join(self.config["fakes"], "fake_suite.py"), path, junit]

    def lint(self, paths):
        scripts = [path for path in paths if path.endswith(".py") and os.path.isfile(os.path.join(self.root, path))]
        return self.tool([sys.executable, os.path.join(self.config["fakes"], "fake_lint.py"), *scripts])

    def is_test_file(self, path):
        return re.fullmatch(r"tests/.+\.py", path) is not None

    def functions(self, text):
        return split_functions(text, r"def\s+(\w+)\s*\(")

    def sidecar_source(self, path):
        return path.removesuffix(".meta") if path.endswith(".meta") else ""
