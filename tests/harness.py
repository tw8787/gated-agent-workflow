"""Runs one scenario in a throwaway repository and returns what happened, as plain data."""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import scenarios

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(TESTS_DIR)
FAKES = os.path.join(TESTS_DIR, "fakes")
WORKFLOW = os.path.join(KIT, "workflow")
sys.path.insert(0, KIT)
REPORTS = ("run.", "tests.", "work.", "action.")  # what runs, not what the work comes to


def write(root, relative, text):
    path = os.path.join(root, relative)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def read(root, relative):
    path = os.path.join(root, relative)
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def git(root, *args):
    result = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if result.returncode:
        raise RuntimeError(f"git {args}: {result.stderr}")
    return result.stdout


def fake_command(folder, name, script):
    """Puts a fake on PATH that works from cmd, PowerShell and a POSIX shell."""
    if os.name == "nt":
        with open(os.path.join(folder, name + ".cmd"), "w", encoding="ascii") as handle:
            handle.write(f'@"{sys.executable}" "{os.path.join(FAKES, script)}" %*\n')
    else:
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(f'#!/bin/sh\nexec "{sys.executable}" "{os.path.join(FAKES, script)}" "$@"\n')
        os.chmod(path, 0o755)


def rmtree(path):
    """Deletes a throwaway folder. Git marks its files read-only, and one may go by itself meanwhile."""

    def writable(function, name, _):
        with contextlib.suppress(FileNotFoundError):
            os.chmod(name, 0o700)
            function(name)

    shutil.rmtree(path, onerror=writable)


def link_folder(target, link):
    """Links a folder the way install does."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", link, target], check=True, capture_output=True)
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_folder(link):
    """Removes a link, never what it points to."""
    if os.path.lexists(link):
        os.rmdir(link) if os.name == "nt" else os.remove(link)


def command_for(box):
    """The command that runs a scenario. The parts of the pipeline are started by drive.py."""
    run = box.scenario["run"]
    if run == "pipeline":
        return [sys.executable, WORKFLOW, "run"]
    return [sys.executable, os.path.join(TESTS_DIR, "drive.py"), run, box.scenario.get("review", "")]


class Sandbox:
    """A small project on a feature branch, with fakes for everything outside it."""

    def __init__(self, scenario):
        self.scenario = scenario
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="gaw-"))
        self.root = os.path.join(self.base, "repo")
        self.bin = os.path.join(self.base, "bin")
        os.makedirs(self.bin)
        os.makedirs(self.root)
        fake_command(self.bin, "claude", "fake_claude.py")
        self.repository()

    def repository(self):
        root = self.root
        write(root, ".gitignore", "/.workflow/\n/artifacts/\n/tools/\n/.claude/\n/reviewing.md\n")
        write(root, "docs/features/feature-01-x.md", "# Feature\n")
        write(root, "docs/milestones/milestone-01-y.md", "# Milestone\n")
        write(root, "docs/decisions.md", "# Decisions\n")
        write(root, "docs/conventions.md", "# Conventions\n")
        write(root, "src/a.py", scenarios.CODE)
        shutil.copy(os.path.join(FAKES, "own_adapter.py"), os.path.join(root, "adapter.py"))
        write(root, "workflow.json", json.dumps(self.config(), indent=2) + "\n")
        write(root, "tests/test_a.py", scenarios.TESTS)
        git(root, "init", "-q", "-b", "main")
        for key, value in (
            ("user.name", "t"),
            ("user.email", "t@example.com"),
            ("core.autocrlf", "false"),
            ("maintenance.auto", "false"),
        ):
            git(root, "config", key, value)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "chore(repo): Start")
        git(root, "branch", "milestone-01-y")
        git(root, "checkout", "-q", "-b", "feature-01-x")
        self.start = git(root, "rev-parse", "HEAD").strip()
        # Copies, not links: a scenario that writes through one must not reach this repository.
        shutil.copytree(os.path.join(KIT, "skills"), os.path.join(root, ".claude", "skills"))
        shutil.copy(os.path.join(KIT, "workflow", "reviewing.md"), root)
        state = {
            "schema": 1, "stage": self.scenario.get("stage", "Build"), "feature": "feature-01-x.md",
            "milestone": "milestone-01-y.md", "last_completed": "Tasks", "note": "",
        }  # fmt: skip
        write(root, ".workflow/state.json", json.dumps(state))
        write(root, ".workflow/spec.md", "# Spec\n")
        for path, text in self.scenario["files"].items():
            write(root, path, text)
        if "branch" in self.scenario:
            git(root, "checkout", "-q", self.scenario["branch"])

    def config(self):
        if "config" in self.scenario:
            return self.scenario["config"]
        return {
            "name": "Test",
            "adapter": "adapter.py",
            "adapter_options": {"fakes": FAKES},
            "conventions": "docs/conventions.md",
            "version": {"file": "version.txt", "pattern": "^version=(.+)$"},
            "protected": self.scenario.get("protected", []),
            "settings": self.scenario.get("settings", {}),
            **self.scenario.get("more", {}),
        }

    def environment(self):
        plan = os.path.join(self.base, "plan.json")
        with open(plan, "w", encoding="utf-8") as handle:
            json.dump(self.scenario["claude"], handle)
        env = dict(
            os.environ,
            FAKE_CLAUDE_PLAN=plan,
            WORKFLOW_QUIET="1",
            WORKFLOW_RETRY_SECONDS="0",
            PYTHONDONTWRITEBYTECODE="1",
        )
        env["PATH"] = self.bin + os.pathsep + env["PATH"]
        env.pop("CLAUDE_UNATTENDED", None)
        return env

    def result(self, process):
        """Everything a person or the next script would look at, without times and paths."""
        tasks = read(self.root, ".workflow/tasks.md")
        commits = []
        for sha in git(self.root, "rev-list", "--reverse", f"{self.start}..HEAD").split():
            subject, *files = git(self.root, "show", "--format=%s", "--name-status", sha).strip().split("\n")
            commits.append([subject, sorted(f for f in files if f)])
        handoff = read(self.root, ".workflow/handoff-note.md")
        found = re.search(r"the check found: (.+)", handoff)
        used = [name for name in os.listdir(self.base) if ".used-" in name]
        events = [json.loads(line) for line in read(self.root, ".workflow/logs/events.jsonl").splitlines()]
        from workflow.core import schema  # noqa: PLC0415 - after the path is set

        wrong = [f"{event['type']}: {one}" for event in events for one in schema.event_problems(event)]
        if wrong:
            raise AssertionError(f"events that do not fit the schema: {wrong}")
        runs = [event["data"] for event in events if event["type"] == "run.finished"]
        request = json.loads(read(self.root, ".workflow/request.json") or "{}")
        reviews = {}
        for kind in ("spec", "build", "documentation"):
            text = read(self.root, f".workflow/reviews/{kind}/result.json")
            if text:
                reviews[kind] = json.loads(text)["result"]
        return {
            "exit": process.returncode,
            "request": request.get("kind", ""),
            "stage": json.loads(read(self.root, ".workflow/state.json"))["stage"],
            "reviews": reviews,
            "events": [event["type"] for event in events if not event["type"].startswith(REPORTS)],
            "tasks": dict(re.findall(r"^### (task-\S+):.*?^- Status: ([^\n]+)", tasks, re.MULTILINE | re.DOTALL)),
            "commits": commits,
            "uncommitted": git(self.root, "status", "--porcelain").splitlines(),
            "handoff": re.findall(r"^## (.+)$", handoff, re.MULTILINE),
            "check": found.group(1).strip() if found else "",
            "claude_runs": len(used),
            "unused_answers": len(self.scenario["claude"]) - len(used),
            "outcomes": sorted(run["outcome"] + (f" ({run['reason']})" if run["reason"] else "") for run in runs),
            "lock_left": os.path.exists(os.path.join(self.root, ".workflow/pipeline.lock")),
        }

    def close(self):
        rmtree(self.base)


def run(name):
    """Runs a scenario. Returns what happened and what was printed."""
    box = Sandbox(scenarios.SCENARIOS[name])
    try:
        process = subprocess.run(
            command_for(box),
            cwd=box.root,
            env=box.environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=170,
            stdin=subprocess.DEVNULL,
        )
        outcome = box.result(process)
        return outcome, process.stdout + process.stderr
    finally:
        box.close()
