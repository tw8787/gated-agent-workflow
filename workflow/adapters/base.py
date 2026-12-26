"""What the workflow asks of a project. An adapter answers for one kind of project."""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from xml.etree import ElementTree

from workflow.core import settings
from workflow.core.files import read_text, remove


@dataclass(frozen=True)
class SuiteResult:
    """One run of the full test suite. problem is "" when it is green.

    passed and skipped name the tests that ran and the ones that did not, as "<suite> :: <test>",
    and failed the ones that did not pass.
    """

    tests: int
    problem: str
    passed: frozenset = frozenset()
    skipped: frozenset = frozenset()
    failed: tuple = ()


@dataclass(frozen=True)
class SuiteVariant:
    """One way the release check runs the full suite."""

    name: str
    label: str
    options: dict = field(default_factory=dict)


def read_junit(path: str, log: str) -> SuiteResult:
    """Reads a JUnit report: the source of truth, not the exit code. Zero tests is a failure."""
    if not os.path.isfile(path):
        return SuiteResult(0, f"The full suite wrote no JUnit file; see {log}.")
    try:
        suites = list(ElementTree.fromstring(read_text(path)).iter("testsuite"))
    except ElementTree.ParseError as error:
        return SuiteResult(0, f"The full suite's JUnit file cannot be read: {error}.")
    # Only the suites that hold cases: a parent suite repeats its children's count.
    cases = [(suite.get("name"), case) for suite in suites for case in suite.findall("testcase")]
    tests = max(len(cases), sum(int(s.get("tests", 0)) for s in suites if s.find("testsuite") is None))
    failed = [
        f"{suite} :: {case.get('name')}"
        for suite, case in cases
        if case.find("failure") is not None or case.find("error") is not None
    ]
    if tests == 0:
        return SuiteResult(0, "Zero tests ran: a setup failure, not a pass.")
    names = {id(case): f"{case.get('classname') or suite} :: {case.get('name')}" for suite, case in cases}
    skipped = frozenset(names[id(case)] for _, case in cases if case.find("skipped") is not None)
    bad = {id(case) for _, case in cases if case.find("failure") is not None or case.find("error") is not None}
    passed = frozenset(name for key, name in names.items() if key not in bad) - skipped
    if cases and not passed and not failed:
        return SuiteResult(0, "Every test was skipped, which is not a pass.", passed, skipped)
    return SuiteResult(tests, "Failing: " + "; ".join(failed) if failed else "", passed, skipped, tuple(failed))


class BaseAdapter:
    """The shared parts. A subclass says how to run, lint, and read one kind of project."""

    def __init__(self, root: str, config: dict):
        self.root = root
        self.config = config
        self.artifacts = os.path.join(root, "artifacts")

    # --- What a subclass answers ---

    def missing(self) -> str:
        """Why the project's tools cannot run here, or ""."""
        raise NotImplementedError

    def suite_command(self, path: str, junit: str, **options) -> list[str]:
        """The command that runs the suite of the project at path, writing junit.

        files or name narrow it to some test files or one test.
        """
        raise NotImplementedError

    def lint(self, paths: list[str]) -> str:
        """The lint and format problems in the given files, or ""."""
        raise NotImplementedError

    def has_lint(self) -> bool:
        """False for a project without a linter, so that nobody is told its style was checked."""
        return True

    def is_test_file(self, path: str) -> bool:
        """True when the path holds tests."""
        raise NotImplementedError

    def functions(self, text: str) -> dict[str, str] | None:
        """A test file's functions, name to body, or None when it cannot be split."""
        return None

    def definitions(self, text: str) -> dict[str, list[str]]:
        """The values a test file defines outside its functions. Empty when the file is protected whole."""
        return {} if self.functions(text) is None else split_definitions(text)

    def is_test(self, name: str) -> bool:
        """True when a function of a test file is a test, and not a helper."""
        return name.lower().startswith("test")

    def sidecar_source(self, path: str) -> str:
        """The file a generated file belongs to, or "" when the path is not generated."""
        return ""

    def prepare(self, path: str) -> str:
        """Makes a fresh checkout ready for its tests. Returns the problem, or ""."""
        return ""

    def variants(self) -> list[SuiteVariant]:
        """How the release check runs the suite. The first is the normal way."""
        return [SuiteVariant("normal", "a normal run")]

    def leftovers(self) -> list[str]:
        """What a finished milestone must not hold."""
        return []

    def source_files(self) -> list[str]:
        """Every tracked file lint applies to."""
        return []

    # --- Shared ---

    def run_suite(self, path: str, report: str, **options) -> SuiteResult:
        """Runs the suite of the project at path. Its report and log are artifacts/<report>.xml and .log."""
        os.makedirs(self.artifacts, exist_ok=True)
        junit = os.path.join(self.artifacts, f"{report}.xml")
        log = os.path.join(self.artifacts, f"{report}.log")
        remove(junit)
        timeout = settings.load(self.root).get("runs.suite_timeout_seconds")
        with open(log, "wb") as handle:
            try:
                subprocess.run(
                    self.suite_command(path, junit, **options),
                    cwd=path,
                    stdin=subprocess.DEVNULL,
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return SuiteResult(0, f"The full suite did not finish in {timeout} s; it was stopped.")
        return read_junit(junit, f"artifacts/{report}.log")

    def tool(self, command: list[str]) -> str:
        """Runs a checking tool in the root. Returns its output when it fails, else ""."""
        executable = shutil.which(command[0])
        if not executable:
            return f"{command[0]} is not on PATH."
        result = subprocess.run(
            [executable, *command[1:]],
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode == 0:
            return ""
        return (result.stdout + result.stderr).strip() or f"{command[0]} failed (exit code {result.returncode})."


def split_functions(text: str, pattern: str) -> dict[str, str]:
    """Splits indented code into its top-level functions and classes.

    pattern matches a function's first line, its name in group 1. A class is one
    part, so a stub class is never taken for the end of the function above it. A body ends
    at its last indented line: what follows (a comment, the next declaration)
    belongs to the next function, so adding one never counts as a change here. The
    lines that begin with @ right above a function are part of it: they can switch it off.
    """
    lines = text.replace("\r", "").split("\n")
    starts = [(index, re.match(pattern, line) or re.match(r"class\s+(\w+)", line)) for index, line in enumerate(lines)]
    starts = [(index, found.group(1)) for index, found in starts if found]
    first_lines = {index for index, _ in starts}

    def with_decorators(start: int) -> int:
        above, first = start - 1, start
        while above >= 0 and above not in first_lines and lines[above].strip():
            first = above if lines[above].startswith("@") else first
            above -= 1
        return first

    starts = [(with_decorators(index), name) for index, name in starts]
    bodies = {}
    for position, (start, name) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
        body = lines[start:end]
        while len(body) > 1 and not re.match(r"\s+\S", body[-1]):
            body.pop()
        bodies[name] = "\n".join(body)
    return bodies


DEFINITION = re.compile(r"(?:@?[A-Za-z]\w*[ \t]+)*([A-Za-z_]\w*)[ \t]*(?::[^=]*)?=(?!=)")


def split_definitions(text: str) -> dict[str, list[str]]:
    """The values defined at the left margin, name to each of its definitions, with the indented lines they go on in."""
    lines = text.replace("\r", "").split("\n")
    found = {}
    for index, line in enumerate(lines):
        match = DEFINITION.match(line)
        if not match:
            continue
        end = index + 1
        while end < len(lines) and re.match(r"\s|[)\]}]|$", lines[end]):
            end += 1
        found.setdefault(match.group(1), []).append("\n".join(lines[index:end]).rstrip())
    return found
