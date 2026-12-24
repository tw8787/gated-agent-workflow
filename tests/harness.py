"""Runs one scenario in a throwaway repository and returns what happened, as plain data."""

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
SKILLS = sorted(os.listdir(os.path.join(KIT, "skills")))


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


def link_folder(target, link):
    """Links a folder the way link.py does."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", link, target], check=True, capture_output=True)
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_folder(link):
    """Removes a link, never what it points to."""
    if os.path.lexists(link):
        os.rmdir(link) if os.name == "nt" else os.remove(link)


def command_for(box):
    """The command that runs a scenario."""
    run = box.scenario["run"]
    if run == "critic":
        arguments = ["run_critic_loop.py", "--loop", box.scenario["loop"]]
    else:
        arguments = [{"loop": "run_task_loop.py", "chain": "run_chain.py"}[run]]
    return [sys.executable, os.path.join(box.root, "scripts", arguments[0]), *arguments[1:]]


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
        fake_command(self.bin, "gdformat", "fake_lint.py")
        fake_command(self.bin, "gdlint", "fake_lint.py")
        self.repository()

    def repository(self):
        root = self.root
        write(root, ".gitignore", "/.workflow/\n/artifacts/\n/tools/\n/.claude/\n/scripts\n")
        write(root, "docs/features/feature-01-x.md", "# Feature\n")
        write(root, "docs/milestones/milestone-01-y.md", "# Milestone\n")
        write(root, "docs/decisions.md", "# Decisions\n")
        write(root, "docs/conventions.md", "# Conventions\n")
        write(root, "src/a.gd", scenarios.GAME)
        write(root, "workflow.json", json.dumps(self.config(), indent=2) + "\n")
        write(root, "tests/test_a.gd", scenarios.TESTS)
        git(root, "init", "-q", "-b", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            git(root, "config", key, value)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "chore(repo): Start")
        git(root, "branch", "milestone-01-y")
        git(root, "checkout", "-q", "-b", "feature-01-x")
        self.start = git(root, "rev-parse", "HEAD").strip()
        for name in SKILLS:
            write(root, f".claude/skills/{name}/SKILL.md", "stub\n")
        write(root, ".claude/skills/implement-tasks/TASK-RUN.md", "stub\n")
        write(root, ".claude/workflow/state-rules.json", read(KIT, "workflow/state-rules.json"))
        link_folder(os.path.join(KIT, "scripts"), os.path.join(root, "scripts"))
        node = self.scenario.get("node", "Implement Tasks")
        write(
            root,
            ".workflow/state.md",
            f"# State\n\nCurrent node: {node}\nFeature: feature-01-x.md\nMilestone: milestone-01-y.md\n\n"
            "Spec: exists\nTasks: exists\n\nLast completed: Task list\n  - done\n",
        )
        write(root, ".workflow/spec.md", "# Spec\n")
        for path, text in self.scenario["files"].items():
            write(root, path, text)
        if "branch" in self.scenario:
            git(root, "checkout", "-q", self.scenario["branch"])

    def config(self):
        if "config" in self.scenario:
            return self.scenario["config"]
        godot = {"executable": [sys.executable, os.path.join(FAKES, "fake_godot.py")], "source_folders": ["src"]}
        return {
            "name": "Test",
            "adapter": "godot",
            "conventions": "docs/conventions.md",
            "version": {"file": "project.godot", "pattern": '^config/version="([^"]+)"'},
            "godot": godot,
            "protected": self.scenario.get("protected", []),
        }

    def environment(self):
        plan = os.path.join(self.base, "plan.json")
        with open(plan, "w", encoding="utf-8") as handle:
            json.dump(self.scenario["claude"], handle)
        env = dict(os.environ, FAKE_CLAUDE_PLAN=plan, WORKFLOW_QUIET="1", PYTHONDONTWRITEBYTECODE="1")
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
        reasons = re.findall(r"^## (.+)$", handoff, re.MULTILINE)
        found = re.search(r"own check found: (.+)", handoff)
        used = [name for name in os.listdir(self.base) if ".used-" in name]
        results = re.findall(r"^(?:CHAIN|CRITIC)_RESULT: .*$", process.stdout, re.MULTILINE)
        outcomes = [row.split(",")[4].strip('"') for row in read(self.root, ".workflow/logs/runs.csv").splitlines()[1:]]
        return {
            "exit": process.returncode,
            "result": results,
            "node": re.search(r"^Current node: (.+)$", read(self.root, ".workflow/state.md"), re.MULTILINE).group(1),
            "tasks": dict(re.findall(r"^### (task-\S+):.*?^- Status: ([^\n]+)", tasks, re.MULTILINE | re.DOTALL)),
            "commits": commits,
            "uncommitted": git(self.root, "status", "--porcelain").splitlines(),
            "handoff": reasons,
            "check": found.group(1).strip() if found else "",
            "claude_runs": len(used),
            "unused_answers": len(self.scenario["claude"]) - len(used),
            "outcomes": sorted(re.sub(r"\d+", "N", o) for o in outcomes),
            "lock_left": os.path.exists(os.path.join(self.root, ".workflow/loop.lock")),
        }

    def close(self):
        def writable(function, path, _):
            os.chmod(path, 0o700)
            function(path)

        unlink_folder(os.path.join(self.root, "scripts"))
        shutil.rmtree(self.base, onerror=writable)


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
