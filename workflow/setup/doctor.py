"""Checks that a project has everything the workflow needs, and says how to fix what it has not."""

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass

from workflow import VERSION
from workflow.core import layout, project, rules, settings, state
from workflow.core.files import git, git_ok, read_text
from workflow.pipeline import clean_copy
from workflow.setup import install

OLDEST_PYTHON = (3, 10)


@dataclass(frozen=True)
class Check:
    """One result: ok, warning, or problem."""

    name: str
    status: str
    detail: str = ""


def _version(command: str) -> str:
    try:
        result = subprocess.run([command, "--version"], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""


def _tools() -> list[Check]:
    found = [Check("Workflow", "ok", VERSION)]
    here = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info < OLDEST_PYTHON:
        found.append(Check("Python", "problem", f"{here} is too old. Install 3.10 or later."))
    else:
        found.append(Check("Python", "ok", here))
    for name, command, fix in (
        ("git", "git", "Install git."),
        ("Claude Code", "claude", "Install Claude Code and sign in once."),
    ):
        path = shutil.which(command)
        found.append(Check(name, "ok", _version(path)) if path else Check(name, "problem", f"Not on PATH. {fix}"))
    return found


def _project(root: str) -> list[Check]:
    found = []
    try:
        changes = install.plan(root)
        if changes:
            detail = f"{len(changes)} change(s) missing, first: {changes[0].what}. Run install to see them all."
            found.append(Check("Installation", "problem", detail))
        else:
            found.append(Check("Installation", "ok", "up to date"))
    except (install.CannotInstall, ValueError) as error:
        return [Check("Installation", "problem", str(error))]
    try:
        chosen = settings.load(root)
        found.append(Check("Settings", "ok", f"preset {chosen.preset}"))
        main = chosen.get("main_branch")
        if not git_ok(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{main}"):
            found.append(
                Check("Main branch", "problem", f"There is no branch {main}. Set main_branch in the settings.")
            )
    except settings.SettingsError as error:
        found.append(Check("Settings", "problem", str(error)))
    if "origin" not in git(root, "remote").split():
        found.append(Check("Remote", "ok", "none called origin, so the work stays on this computer"))
    try:
        stage = state.read_state(root).stage
        known = stage in rules.load()["stages"]
        found.append(Check("Stage", "ok" if known else "problem", stage if known else f"'{stage}' is not a stage."))
    except (state.Refused, rules.RulesError) as error:
        found.append(Check("Stage", "problem", str(error)))
    return found


def _commands(root: str, quick: bool) -> list[Check]:
    try:
        here = project.load(root)
    except project.ConfigError as error:
        return [Check("workflow.json", "problem", str(error))]
    found = [Check("workflow.json", "ok", here.name)]
    if not os.path.isfile(os.path.join(root, here.conventions)):
        found.append(Check("Conventions", "problem", f"{here.conventions} does not exist."))
    try:
        places = layout.load(root)
        missing = [place for place in places.documents.values() if not os.path.exists(os.path.join(root, place))]
        if missing:
            found.append(
                Check("Documents", "problem", f"{', '.join(missing)} does not exist. Run install, or change documents.")
            )
    except layout.LayoutError as error:
        found.append(Check("Documents", "problem", str(error)))
    if not here.version_on(root, "HEAD"):
        detail = f"No version was found in the committed {here.version_file}. A release needs one."
        found.append(Check("Version", "warning", detail))
    missing = here.adapter.missing()
    if missing:
        return [*found, Check("Tools", "problem", f"{missing} The commands are in workflow.json.")]
    if quick:
        return found
    result = here.adapter.run_suite(root, "doctor")
    if result.problem:
        fix = "" if result.tests else " Write one test first, and check the test command in workflow.json."
        found.append(Check("Tests", "problem", f"{result.problem}{fix}"))
    else:
        found.append(Check("Tests", "ok", f"{result.tests} passed"))
        copy = clean_copy.run_suite(root, here.adapter, "doctor-clean-copy")
        if copy.problem:
            detail = (
                f"The tests do not pass in a clean copy of the last commit, which every build checks: {copy.problem} "
                'Commit what is new. When a copy needs packages first, give the commands under "command", as "prepare".'
            )
            found.append(Check("Clean copy", "warning", detail))
        else:
            found.append(Check("Clean copy", "ok", f"{copy.tests} passed"))
    if not here.adapter.has_lint():
        return [*found, Check("Lint", "ok", "no linter is configured, so style is checked only by the reviews")]
    lint = here.adapter.lint(here.adapter.source_files())
    if lint:
        first = lint.strip().splitlines()
        found.append(Check("Lint", "warning", f"{len(first)} line(s) of problems, first: {first[0]}"))
    else:
        found.append(Check("Lint", "ok", "clean"))
    return found


def _trust(root: str) -> list[Check]:
    """Claude Code ignores a project's permissions until the user has trusted the folder."""
    text = read_text(os.path.join(os.path.expanduser("~"), ".claude.json"))
    try:
        projects = json.loads(text or "{}").get("projects", {})
    except (ValueError, AttributeError):
        return []
    wanted = os.path.normcase(os.path.normpath(root))
    if any(
        os.path.normcase(os.path.normpath(path)) == wanted and entry.get("hasTrustDialogAccepted")
        for path, entry in projects.items()
        if isinstance(entry, dict)
    ):
        return [Check("Trust", "ok", "Claude Code trusts this folder")]
    detail = (
        "Claude Code has not been told to trust this folder. Open it there once and accept, or runs lack permissions."
    )
    return [Check("Trust", "warning", detail)]


def examine(root: str, quick: bool = False) -> list[Check]:
    """Every check, in the order to fix them."""
    return [*_tools(), *_project(root), *_commands(root, quick), *_trust(root)]


def run(root: str, quick: bool, as_json: bool) -> int:
    """The doctor command. Exit code 0 when nothing is a problem."""
    checks = examine(root, quick)
    if as_json:
        print(json.dumps([vars(check) for check in checks], indent=2, ensure_ascii=False))
    else:
        marks = {"ok": "ok     ", "warning": "WARNING", "problem": "PROBLEM"}
        for check in checks:
            print(f"{marks[check.status]}  {check.name}: {check.detail}")
    problems = sum(check.status == "problem" for check in checks)
    if not as_json:
        print(f"\n{problems} problem(s) to fix." if problems else "\nReady.")
    return 1 if problems else 0
