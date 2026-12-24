"""What the loops must do, as data: a repository, scripted Claude answers, and one command.

Each scenario is run by tests/harness.py. tests/golden/ holds what the original
PowerShell scripts did with every one of them; the tests hold the code to that.
"""

import json

GAME = "extends Node\n"
TESTS = (
    "extends GutTest\n\n\nfunc _make():\n\treturn 1\n\n\n"
    "func test_old():\n\tassert_eq(_make(), 1)\n\n\nfunc test_other():\n\tpass\n"
)
NEW_TEST = TESTS + "\n\nfunc test_new():\n\tpass\n"


def task(number, status="To do", tests="test_new", depends="none", extra=""):
    return (
        f"### task-{number:02d}-thing: Build thing {number}\n"
        f"- spec section: Thing\n- Acceptance:\n  - it works\n- Tests: {tests}\n"
        f"- Documentation to update: docs/documentation/thing.md\n- Code files: src/new_{number}.gd\n"
        f"- Depends on: {depends}\n{extra}- Status: {status}\n\n"
    )


def task_file(*tasks):
    return "# Task list\n\n" + "".join(tasks)


def plan(*commits):
    return json.dumps({"commits": [{"message": m, "files": f} for m, f in commits]})


def write(path, text):
    return {"write": path, "text": text}


def build(number, commits=None, files=None, result=None):
    """A task run that writes one script and plans one commit for it."""
    path = f"src/new_{number}.gd"
    files = files if files is not None else [write(path, GAME)]
    commits = commits if commits is not None else [(f"feat(thing): Add thing {number}", [path])]
    return {
        "match": f"Task: task-{number:02d}-thing",
        "do": files + [write(".workflow/commit-plan.json", plan(*commits))],
        "result": result or f"Built it.\nTASK_DONE task-{number:02d}-thing",
    }


ONE = {".workflow/tasks.md": task_file(task(1))}
NODE_DONE = "All written.\nNODE_DONE"
CRITIC = "CRITIC_DONE"


def critic(loop, round_number, number, do=None):
    path = f".workflow/critic/{loop}/round-{round_number}-critic-{number}.md"
    return {
        "match": f"write the findings to {path}",
        "do": [write(path, "No findings.\n")] + (do or []),
        "result": CRITIC,
    }


def triage(loop, round_number, accepted=0, do=None):
    path = f".workflow/critic/{loop}/triage-{round_number}.md"
    return {
        "match": f"Write the triage to {path}",
        "do": [write(path, "Triage.\n")] + (do or []),
        "result": f"TRIAGE_DONE accepted_blocking={accepted}",
    }


def clean_round(loop, round_number=1):
    critics = [critic(loop, round_number, number) for number in ((1, 2) if round_number == 1 else (1,))]
    return [*critics, triage(loop, round_number)]


SCENARIOS = {
    # --- The task loop ---
    "loop-builds-tasks-in-dependency-order": {
        "run": "loop",
        "files": {".workflow/tasks.md": task_file(task(1, depends="task-02-thing"), task(2))},
        "claude": [build(2), build(1)],
    },
    "loop-commits-code-and-docs-apart-and-attaches-sidecars": {
        "run": "loop",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[
                    write("src/new_1.gd", GAME),
                    write("src/new_1.gd.uid", "uid://x\n"),
                    write("tests/test_a.gd", NEW_TEST),
                    write("docs/documentation/thing.md", "# Thing\n"),
                ],
                commits=[
                    ("test(thing): Pin the thing", ["tests/test_a.gd"]),
                    ("feat(thing): Add the thing", ["src/new_1.gd"]),
                    ("docs(thing): Document the thing", ["docs/documentation/thing.md"]),
                ],
            )
        ],
    },
    "loop-commits-a-deletion-the-run-staged": {
        "run": "loop",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[write("src/new_1.gd", GAME), {"git": ["rm", "-q", "src/a.gd"]}],
                commits=[
                    ("feat(thing): Add the thing", ["src/new_1.gd"]),
                    ("refactor(thing): Drop the old one", ["src/a.gd"]),
                ],
            )
        ],
    },
    "loop-blocks-a-protected-path": {
        "run": "loop",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[write("src/new_1.gd", GAME), write("CLAUDE.md", "weaker rules\n")],
                commits=[("feat(thing): Add", ["src/new_1.gd", "CLAUDE.md"])],
            )
        ],
    },
    "loop-blocks-a-change-to-an-unlisted-test": {
        "run": "loop",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[write("tests/test_a.gd", TESTS.replace("assert_eq(_make(), 1)", "pass"))],
                commits=[("test(thing): Weaken", ["tests/test_a.gd"])],
            )
        ],
    },
    "loop-blocks-a-change-to-a-helper-of-an-unlisted-test": {
        "run": "loop",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[write("tests/test_a.gd", TESTS.replace("return 1", "return 2"))],
                commits=[("test(thing): Weaken", ["tests/test_a.gd"])],
            )
        ],
    },
    "loop-blocks-a-path-the-project-protects": {
        "run": "loop",
        "files": ONE,
        "protected": ["src"],
        "claude": [build(1)],
    },
    "loop-allows-a-change-to-a-listed-test": {
        "run": "loop",
        "files": {".workflow/tasks.md": task_file(task(1, tests="test_other, test_new"))},
        "claude": [
            build(
                1,
                files=[
                    write("tests/test_a.gd", NEW_TEST.replace("test_other():\n\tpass", "test_other():\n\tprint(1)"))
                ],
                commits=[("test(thing): Extend", ["tests/test_a.gd"])],
            )
        ],
    },
    "loop-blocks-lint": {
        "run": "loop",
        "files": ONE,
        "claude": [build(1, files=[write("src/new_1.gd", "# LINTBAD\n")])],
    },
    "loop-blocks-a-red-suite": {
        "run": "loop",
        "files": ONE,
        "claude": [build(1, files=[write("src/new_1.gd", "# SUITEBAD\n")])],
    },
    "loop-blocks-a-plan-that-leaves-a-file-out": {
        "run": "loop",
        "files": ONE,
        "claude": [build(1, files=[write("src/new_1.gd", GAME), write("src/extra.gd", GAME)])],
    },
    "loop-blocks-a-plan-that-names-an-unchanged-file": {
        "run": "loop",
        "files": ONE,
        "claude": [build(1, commits=[("feat(thing): Add", ["src/new_1.gd", "src/a.gd"])])],
    },
    "loop-blocks-a-bad-commit-subject": {
        "run": "loop",
        "files": ONE,
        "claude": [build(1, commits=[("added a thing", ["src/new_1.gd"])])],
    },
    "loop-blocks-docs-in-a-code-commit": {
        "run": "loop",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[write("src/new_1.gd", GAME), write("docs/documentation/thing.md", "# T\n")],
                commits=[("feat(thing): Add", ["src/new_1.gd", "docs/documentation/thing.md"])],
            )
        ],
    },
    "loop-blocks-done-with-no-change": {
        "run": "loop",
        "files": ONE,
        "claude": [build(1, files=[])],
    },
    "loop-blocks-the-wrong-task-marker": {
        "run": "loop",
        "files": ONE,
        "claude": [build(1, result="TASK_DONE task-09-other")],
    },
    "loop-blocks-the-turn-cap": {
        "run": "loop",
        "files": ONE,
        "claude": [{"match": "task-01", "result": "still going", "terminal_reason": "max_turns"}],
    },
    "loop-stops-on-an-intervention-with-a-note": {
        "run": "loop",
        "files": ONE,
        "claude": [
            {
                "match": "task-01",
                "do": [write(".workflow/handoff-note.md", "# Handoff note - task-01-thing\n\nStuck.\n")],
                "result": "NEEDS_INTERVENTION",
            }
        ],
    },
    "loop-blocks-an-intervention-without-a-note": {
        "run": "loop",
        "files": ONE,
        "claude": [{"match": "task-01", "result": "NEEDS_INTERVENTION"}],
    },
    "loop-blocks-already-done-on-a-first-pass": {
        "run": "loop",
        "files": ONE,
        "claude": [{"match": "task-01", "result": "TASK_ALREADY_DONE task-01-thing"}],
    },
    "loop-closes-already-done-on-a-feedback-pass": {
        "run": "loop",
        "files": {".workflow/tasks.md": task_file(task(1, extra="- Feedback (1): make it blue\n"))},
        "claude": [{"match": "make it blue", "result": "TASK_ALREADY_DONE task-01-thing"}],
    },
    "loop-recovers-a-task-left-in-progress": {
        "run": "loop",
        "files": {".workflow/tasks.md": task_file(task(1, status="In progress")), "src/new_1.gd": "# half\n"},
        "claude": [dict(build(1), match="Partial attempt in the working tree")],
    },
    "loop-clears-the-lock-of-a-dead-loop": {
        "run": "loop",
        "files": dict(ONE, **{".workflow/loop.lock": "pid=999999\nstarted=2026-01-01T00:00:00\n"}),
        "claude": [build(1)],
    },
    "loop-refuses-a-lock-with-no-process": {
        "run": "loop",
        "files": dict(ONE, **{".workflow/loop.lock": "garbage\n"}),
        "claude": [],
    },
    "loop-refuses-the-wrong-branch": {
        "run": "loop",
        "files": ONE,
        "branch": "milestone-01-y",
        "claude": [],
    },
    "loop-refuses-the-wrong-node": {
        "run": "loop",
        "files": ONE,
        "node": "User Review",
        "claude": [],
    },
    "loop-refuses-an-unknown-status": {
        "run": "loop",
        "files": {".workflow/tasks.md": task_file(task(1, status="Maybe"))},
        "claude": [],
    },
    "loop-stops-when-only-blocked-tasks-are-left": {
        "run": "loop",
        "files": {".workflow/tasks.md": task_file(task(1, status="Blocked (x)"), task(2, depends="task-01-thing"))},
        "claude": [],
    },
    # --- The critic loop ---
    "critic-clean": {
        "run": "critic",
        "loop": "spec",
        "node": "Planning Session",
        "files": {},
        "claude": clean_round("spec"),
    },
    "critic-changes": {
        "run": "critic",
        "loop": "spec",
        "node": "Planning Session",
        "files": {},
        "claude": [
            critic("spec", 1, 1),
            critic("spec", 1, 2),
            triage("spec", 1, 2, [write(".workflow/critic/spec/open-calls.md", "# Open calls\n\n- one?\n")]),
        ],
    },
    "critic-rechecks-with-one-critic": {
        "run": "critic",
        "loop": "implementation",
        "node": "User Review",
        "files": {**ONE, ".workflow/critic/implementation/recheck-base.txt": "abc\n"},
        "claude": [critic("implementation", 1, 1), triage("implementation", 1)],
    },
    "critic-stops-at-three-rounds": {
        "run": "critic",
        "loop": "spec",
        "node": "Planning Session",
        "files": {f".workflow/critic/spec/triage-{n}.md": "t\n" for n in (1, 2, 3)},
        "claude": [],
    },
    "critic-fails-when-a-critic-edits-the-work": {
        "run": "critic",
        "loop": "spec",
        "node": "Planning Session",
        "files": {},
        "claude": [critic("spec", 1, 1, [write(".workflow/spec.md", "# Rewritten\n")]), critic("spec", 1, 2)],
    },
    "critic-fails-without-a-findings-file": {
        "run": "critic",
        "loop": "implementation",
        "node": "User Review",
        "files": ONE,
        "claude": [critic("implementation", 1, 1), {"match": "Critic 2 of 2", "result": CRITIC}],
    },
    # --- The chain ---
    "chain-stops-at-the-spec-gate": {
        "run": "chain",
        "node": "Planning Session",
        "files": {},
        "claude": clean_round("spec"),
    },
    "chain-refuses-a-draft-spec": {
        "run": "chain",
        "node": "Planning Session",
        "files": {".workflow/spec.md": "# Spec\n\nStatus: draft\n\n## Picks\n- a: b\n"},
        "claude": [],
    },
    "chain-runs-from-the-tasks-to-user-review": {
        "run": "chain",
        "node": "Tasks",
        "files": {},
        "claude": [
            {
                "match": "create-tasks/SKILL.md",
                "do": [write(".workflow/tasks.md", task_file(task(1)))],
                "result": NODE_DONE,
            },
            build(1),
            *clean_round("implementation"),
        ],
    },
    "chain-builds-a-fix-task-then-checks-again": {
        "run": "chain",
        "node": "User Review",
        "files": {".workflow/tasks.md": task_file(task(1, status="Done"))},
        "claude": [
            critic("implementation", 1, 1),
            critic("implementation", 1, 2),
            triage(
                "implementation",
                1,
                1,
                [write(".workflow/tasks.md", task_file(task(1, status="Done"), task(2)))],
            ),
            build(2),
            *clean_round("implementation", 2),
        ],
    },
    "chain-verifies-documentation-to-the-end": {
        "run": "chain",
        "node": "Verify Documentation",
        "files": {".workflow/tasks.md": task_file(task(1, status="Done"))},
        "claude": [
            {
                "match": "verify-documentation/SKILL.md",
                "do": [write(".workflow/critic/documentation/verified", "yes\n")],
                "result": NODE_DONE,
            },
            *clean_round("documentation"),
        ],
    },
    "chain-stops-when-a-task-is-blocked": {
        "run": "chain",
        "node": "Implement Tasks",
        "files": ONE,
        "claude": [build(1, files=[write("src/new_1.gd", "# SUITEBAD\n")])],
    },
    "chain-stops-when-a-node-needs-the-user": {
        "run": "chain",
        "node": "Tasks",
        "files": {},
        "claude": [{"match": "create-tasks/SKILL.md", "result": "NEEDS_INTERVENTION"}],
    },
    "chain-has-nothing-to-run-after-the-close": {
        "run": "chain",
        "node": "Implementation Done",
        "files": {},
        "claude": [],
    },
}
