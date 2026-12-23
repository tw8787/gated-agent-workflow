"""Godot projects: GDScript, tests with GUT, gdformat and gdlint.

workflow.json, all optional:

    "godot": {
      "executable": "tools/godot/Godot_console.exe",   default: godot on PATH
      "source_folders": ["characters", "ui"]           for the release check
    }
"""

import os
import re
import shutil
import subprocess

from adapters.base import BaseAdapter, SuiteVariant, split_functions
from files import git

SIDECARS = (".uid", ".import")
FUNCTION = r"(?:static )?func\s+(\w+)\s*\("


class Adapter(BaseAdapter):
    """See the module text."""

    def executable(self) -> list[str]:
        """The Godot command. A list in the config is a command with arguments."""
        configured = self.config.get("executable", "godot")
        parts = [configured] if isinstance(configured, str) else list(configured)
        local = os.path.join(self.root, parts[0])
        return [local if os.path.isfile(local) else shutil.which(parts[0]) or parts[0], *parts[1:]]

    def missing(self) -> str:
        if not shutil.which(self.executable()[0]):
            return f"Godot is missing: {self.config.get('executable', 'godot')}. Tests cannot run without it."
        for tool in ("gdformat", "gdlint"):
            if not shutil.which(tool):
                return f"{tool} is not on PATH."
        return ""

    def suite_command(self, path, junit, fps=60):
        # -gconfig= : without it GUT also loads .gutconfig.json's own folders.
        return [
            *self.executable(), "--headless", "--fixed-fps", str(fps), "--path", path,
            "-s", "addons/gut/gut_cmdln.gd", "-gconfig=", "-gdir=res://tests", "-ginclude_subdirs",
            f"-gjunit_xml_file={junit}", "-gexit",
        ]  # fmt: skip

    def lint(self, paths):
        scripts = [p for p in paths if p.endswith(".gd") and os.path.isfile(os.path.join(self.root, p))]
        if not scripts:
            return ""
        problems = [self.tool(["gdformat", "--check", *scripts]), self.tool(["gdlint", *scripts])]
        return "\n".join(problem for problem in problems if problem)

    def is_test_file(self, path):
        return re.fullmatch(r"tests/.+\.gd", path) is not None

    def functions(self, text):
        return split_functions(text, FUNCTION)

    def sidecar_source(self, path):
        stem, extension = os.path.splitext(path)
        return stem if extension in SIDECARS else ""

    def prepare(self, path):
        # A checkout Godot has never opened has no class cache, and no test loads.
        result = subprocess.run(
            [*self.executable(), "--headless", "--import", "--path", path],
            stdin=subprocess.DEVNULL, capture_output=True, check=False,
        )  # fmt: skip
        return f"Godot could not import {path} (exit code {result.returncode})" if result.returncode else ""

    def variants(self):
        # The game must not depend on the frame rate.
        rates = (60, 30, 144)
        return [SuiteVariant(f"fps{rate}", f"{rate} frames per second", {"fps": rate}) for rate in rates]

    def source_files(self):
        files = git(self.root, "ls-files", "*.gd").splitlines()
        return [path for path in files if not path.startswith("addons/")]

    def leftovers(self):
        folders = self.config.get("source_folders", [])
        problems = []
        tracked = set(git(self.root, "ls-files").splitlines())
        contents = {}
        for path in tracked:
            if path.endswith((".gd", ".tscn", ".tres", "project.godot")):
                with open(os.path.join(self.root, path), encoding="utf-8", errors="replace") as handle:
                    contents[path] = handle.read()
        for path, text in sorted(contents.items()):
            if not path.endswith(".gd") or not path.startswith(tuple(f"{f}/" for f in [*folders, "tests"])):
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if re.search(r"(^|[^A-Za-z0-9_.])print\(|TODO\(scope-", line):
                    problems.append(f"debug print or finished TODO: {path}:{number}")
        for path in sorted(tracked):
            if path.startswith("addons/"):
                continue
            if path.endswith(".uid") and path.removesuffix(".uid") not in tracked:
                problems.append(f"uid file with no source: {path}")
            if path.endswith((".tres", ".tscn")) and path.startswith(tuple(f"{f}/" for f in folders)):
                name = os.path.basename(path)
                if not any(name in text for other, text in contents.items() if other != path):
                    problems.append(f"resource nothing uses: {path}")
        return problems

    def describe(self, command):
        if "gut_cmdln" in command:
            targeted = "-gtest=" in command or "-gunit_test_name=" in command
            return "Running the card's tests" if targeted else "Running the full suite"
        return "Checking lint and format" if "gdlint" in command or "gdformat" in command else ""
