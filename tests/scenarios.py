"""What the pipeline must do, as data: a repository, scripted Claude answers, and one piece of work.

Each scenario is run by tests/harness.py, and tests/expected/ holds how it must end.
"""

import json

CODE = "X = 1\n"
TESTS = "def _make():\n    return 1\n\n\ndef test_old():\n    assert _make() == 1\n\n\ndef test_other():\n    pass\n"
NEW_TEST = TESTS + "\n\ndef test_new():\n    pass\n"


def task(number, status="To do", tests="test_new", depends="none", extra=""):
    return (
        f"### task-{number:02d}-thing: Build thing {number}\n"
        f"- spec section: Thing\n- Acceptance:\n  - it works\n- Tests: {tests}\n"
        f"- Documentation to update: docs/documentation/thing.md\n- Code files: src/new_{number}.py\n"
        f"- Depends on: {depends}\n{extra}- Status: {status}\n\n"
    )


def task_file(*tasks):
    return "# Task list\n\n" + "".join(tasks)


def write(path, text):
    return {"write": path, "text": text}


def said(outcome="succeeded", summary="Did it.", needs="", tried="", **more):
    """What every run reports, and what this kind of run adds."""
    return {"outcome": outcome, "summary": summary, "needs": needs, "tried": tried, **more}


def built(*commits, already_done=False, found=()):
    named = [{"message": message, "files": files} for message, files in commits]
    return said(already_done=already_done, commits=named, found=list(found), limitations=[])


def stuck(needs, outcome="blocked"):
    return said(
        outcome, "It could not be done.", needs, "One thing.", already_done=False, commits=[], found=[], limitations=[]
    )


def build(number, commits=None, files=None, result=None):
    """A task run that writes one script and names one commit for it."""
    path = f"src/new_{number}.py"
    files = files if files is not None else [write(path, CODE)]
    commits = commits if commits is not None else [(f"feat(thing): Add thing {number}", [path])]
    return {"match": f"Task: task-{number:02d}-thing", "do": files, "result": result or built(*commits)}


def refused(*args, **kwargs):
    """A run whose work the check refuses, and the two that report the same work again."""
    return [build(*args, **kwargs)] * 3


# Code that needs a file git ignores: it works here, and in no other copy of the project.
HIDDEN = [write("needs.txt", "tools/data.txt\n"), write("tools/data.txt", "x\n")]
ONE = {".workflow/tasks.md": task_file(task(1))}
NOT_GREEN = "# SUITEBAD\n"


FINDING = {
    "title": "A",
    "severity": "blocking",
    "category": "1",
    "where": "a",
    "evidence": "seen",
    "effect": "bad",
    "new_evidence": "",
}


def reviewer(kind, number, round_number, do=None, findings=()):
    return {
        "match": rf"reviewer {number} of \d+ in round {round_number} of the review of the {kind}\.",
        "do": do or [],
        "result": said(checked=[{"item": "all of it", "passed": not findings}], findings=list(findings)),
    }


def verdict(title, verdict="accepted", severity="blocking"):
    question = "Which one?" if verdict == "question" else ""
    given = {"title": title, "severity": severity, "verdict": verdict, "reason": "Seen.", "question": question}
    return {**given, "applied": "", "sources": ["reviewer 1 finding 1"]}


def triage(kind, round_number, verdicts=(), do=None):
    return {
        "match": rf"the triage of round {round_number} of the review of the {kind}\.",
        "do": do or [],
        "result": said(verdicts=list(verdicts)),
    }


def clean_round(kind, round_number=1, reviewers=None):
    """A round in which nobody finds anything, so there is no triage."""
    count = reviewers or (2 if round_number == 1 else 1)
    return [reviewer(kind, number, round_number) for number in range(1, count + 1)]


def round_with(kind, verdicts, do=None):
    """A first round with a finding, and what the triage makes of it."""
    return [reviewer(kind, 1, 1, findings=[FINDING]), reviewer(kind, 2, 1), triage(kind, 1, verdicts, do)]


def past_rounds(kind, count, *verdicts):
    """Rounds already on disk."""
    text = json.dumps({"schema": 1, "summary": "", "verdicts": list(verdicts)})
    return {f".workflow/reviews/{kind}/round-{number}-triage.json": text for number in range(1, count + 1)}


SCENARIOS = {
    # --- Building tasks ---
    "build-builds-tasks-in-dependency-order": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1, depends="task-02-thing"), task(2))},
        "claude": [build(2), build(1)],
    },
    "build-commits-code-and-docs-apart-and-attaches-sidecars": {
        "run": "build",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[
                    write("src/new_1.py", CODE),
                    write("src/new_1.py.meta", "x\n"),
                    write("tests/test_a.py", NEW_TEST),
                    write("docs/documentation/thing.md", "# Thing\n"),
                ],
                commits=[
                    ("test(thing): Pin the thing", ["tests/test_a.py"]),
                    ("feat(thing): Add the thing", ["src/new_1.py"]),
                    ("docs(thing): Document the thing", ["docs/documentation/thing.md"]),
                ],
            )
        ],
    },
    "build-commits-a-deletion-the-run-staged": {
        "run": "build",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[write("src/new_1.py", CODE), {"git": ["rm", "-q", "src/a.py"]}],
                commits=[
                    ("feat(thing): Add the thing", ["src/new_1.py"]),
                    ("refactor(thing): Drop the old one", ["src/a.py"]),
                ],
            )
        ],
    },
    "build-blocks-a-protected-path": {
        "run": "build",
        "files": ONE,
        "claude": [
            build(
                1,
                files=[write("src/new_1.py", CODE), write("CLAUDE.md", "weaker rules\n")],
                commits=[("feat(thing): Add", ["src/new_1.py", "CLAUDE.md"])],
            )
        ],
    },
    "build-blocks-a-change-to-an-unlisted-test": {
        "run": "build",
        "files": ONE,
        "claude": refused(
            1,
            files=[write("tests/test_a.py", TESTS.replace("assert _make() == 1", "pass"))],
            commits=[("test(thing): Weaken", ["tests/test_a.py"])],
        ),
    },
    "build-blocks-a-change-to-a-helper-of-an-unlisted-test": {
        "run": "build",
        "files": ONE,
        "claude": refused(
            1,
            files=[write("tests/test_a.py", TESTS.replace("return 1", "return 2"))],
            commits=[("test(thing): Weaken", ["tests/test_a.py"])],
        ),
    },
    "build-repairs-what-the-check-refused": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1), task(2))},
        "claude": [
            dict(build(1, files=[write("tests/test_a.py", NEW_TEST.replace("return 1", "return 2"))]), match="task-01"),
            dict(
                build(1, commits=[("docs(thing): Add", ["src/new_1.py", "tests/test_a.py"])]),
                match=r"attempt 2 of 3[\s\S]+helper _make, used by unlisted test_old",
                do=[write("tests/test_a.py", NEW_TEST), write("src/new_1.py", CODE)],
            ),
            dict(
                build(1, commits=[("feat(thing): Add", ["src/new_1.py"]), ("test(thing): Pin", ["tests/test_a.py"])]),
                match=r"attempt 3 of 3[\s\S]+which is not documentation",
                do=[],
            ),
            build(2),
        ],
    },
    "build-blocks-a-path-the-project-protects": {
        "run": "build",
        "files": ONE,
        "protected": ["src"],
        "claude": [build(1)],
    },
    "build-allows-a-change-to-a-listed-test": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1, tests="test_other, test_new"))},
        "claude": [
            build(
                1,
                files=[
                    write("tests/test_a.py", NEW_TEST.replace("test_other():\n    pass", "test_other():\n    print(1)"))
                ],
                commits=[("test(thing): Extend", ["tests/test_a.py"])],
            )
        ],
    },
    "build-blocks-lint": {
        "run": "build",
        "files": ONE,
        "claude": refused(1, files=[write("src/new_1.py", "# LINTBAD\n")]),
    },
    "build-blocks-a-red-suite": {
        "run": "build",
        "files": ONE,
        "claude": refused(1, files=[write("src/new_1.py", NOT_GREEN)]),
    },
    "build-blocks-a-plan-that-leaves-a-file-out": {
        "run": "build",
        "files": ONE,
        "claude": refused(1, files=[write("src/new_1.py", CODE), write("src/extra.py", CODE)]),
    },
    "build-blocks-a-plan-that-names-an-unchanged-file": {
        "run": "build",
        "files": ONE,
        "claude": refused(1, commits=[("feat(thing): Add", ["src/new_1.py", "src/a.py"])]),
    },
    "build-blocks-a-bad-commit-subject": {
        "run": "build",
        "files": ONE,
        "claude": refused(1, commits=[("added a thing", ["src/new_1.py"])]),
    },
    "build-blocks-docs-in-a-code-commit": {
        "run": "build",
        "files": ONE,
        "claude": refused(
            1,
            files=[write("src/new_1.py", CODE), write("docs/documentation/thing.md", "# T\n")],
            commits=[("feat(thing): Add", ["src/new_1.py", "docs/documentation/thing.md"])],
        ),
    },
    "build-blocks-done-with-no-change": {
        "run": "build",
        "files": ONE,
        "claude": refused(1, files=[]),
    },
    "build-blocks-the-turn-cap": {
        "run": "build",
        "files": ONE,
        "claude": [{"match": "task-01", "terminal_reason": "max_turns"}],
    },
    "build-blocks-a-task-the-run-cannot-do": {
        "run": "build",
        "files": ONE,
        "claude": [{"match": "task-01", "result": stuck("Say which class owns it.")}],
    },
    "build-blocks-a-task-that-needs-a-decision": {
        "run": "build",
        "files": ONE,
        "claude": [{"match": "task-01", "result": stuck("Red or blue?", "needs_input")}],
    },
    "build-blocks-already-done-on-a-first-pass": {
        "run": "build",
        "files": ONE,
        "claude": [{"match": "task-01", "result": built(already_done=True)}],
    },
    "build-closes-already-done-on-a-feedback-pass": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1, extra="- Feedback (1): make it blue\n"))},
        "claude": [{"match": "make it blue", "result": built(already_done=True)}],
    },
    "build-recovers-a-task-left-in-progress": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1, status="In progress")), "src/new_1.py": "# half\n"},
        "claude": [dict(build(1), match="Partial work in the working tree")],
    },
    "build-clears-the-lock-of-a-dead-process": {
        "run": "build",
        "files": dict(ONE, **{".workflow/pipeline.lock": "999999\n"}),
        "claude": [build(1)],
    },
    "build-refuses-a-lock-with-no-process": {
        "run": "build",
        "files": dict(ONE, **{".workflow/pipeline.lock": "garbage\n"}),
        "claude": [],
    },
    "build-refuses-the-wrong-branch": {
        "run": "build",
        "files": ONE,
        "branch": "milestone-01-y",
        "claude": [],
    },
    "build-refuses-the-wrong-stage": {
        "run": "build",
        "files": ONE,
        "stage": "User Review",
        "claude": [],
    },
    "build-refuses-an-unknown-status": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1, status="Maybe"))},
        "claude": [],
    },
    "build-stops-when-only-blocked-tasks-are-left": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1, status="Blocked (x)"), task(2, depends="task-01-thing"))},
        "claude": [],
    },
    "build-records-the-faults-a-run-saw": {
        "run": "build",
        "files": ONE,
        "claude": [build(1, result=built(("feat(thing): Add", ["src/new_1.py"]), found=["src/a.py: it\nleaks"]))],
    },
    "build-stops-when-the-budget-is-used": {
        "run": "build",
        "files": {".workflow/tasks.md": task_file(task(1), task(2))},
        "settings": {"budget": {"tokens_per_feature": 100}},
        "claude": [build(1)],
    },
    # --- One round of a review ---
    "review-clean": {
        "run": "review",
        "review": "spec",
        "stage": "Planning",
        "files": {},
        "claude": clean_round("spec"),
    },
    "review-accepts-rejects-and-asks": {
        "run": "review",
        "review": "spec",
        "stage": "Planning",
        "files": {},
        "claude": round_with("spec", [verdict("A"), verdict("B", "rejected"), verdict("C", "question")]),
    },
    "review-ends-when-only-minor-findings-are-accepted": {
        "run": "review",
        "review": "spec",
        "stage": "Planning",
        "files": {},
        "claude": round_with("spec", [verdict("A", severity="minor")]),
    },
    "review-rechecks-with-one-reviewer": {
        "run": "review",
        "review": "build",
        "stage": "User Review",
        "files": {**ONE, ".workflow/reviews/build/recheck.txt": "abc\n"},
        "claude": clean_round("build", 1, reviewers=1),
    },
    "review-stops-at-the-last-round": {
        "run": "review",
        "review": "spec",
        "stage": "Planning",
        "files": past_rounds("spec", 3),
        "claude": [],
    },
    "review-turned-off-runs-nothing": {
        "run": "review",
        "review": "spec",
        "stage": "Planning",
        "files": {},
        "settings": {"reviews": {"spec": {"enabled": False}}},
        "claude": [],
    },
    "review-fails-when-a-reviewer-edits-the-work": {
        "run": "review",
        "review": "spec",
        "stage": "Planning",
        "files": {},
        "claude": [reviewer("spec", 1, 1, [write(".workflow/spec.md", "# Rewritten\n")]), reviewer("spec", 2, 1)],
    },
    "review-fails-when-a-reviewer-cannot-work": {
        "run": "review",
        "review": "build",
        "stage": "User Review",
        "files": ONE,
        "claude": [
            reviewer("build", 1, 1),
            {**reviewer("build", 2, 1), "result": said("blocked", "No spec.", "Write one.", checked=[], findings=[])},
        ],
    },
    # --- The pipeline ---
    "pipeline-stops-at-the-spec-gate": {
        "run": "pipeline",
        "stage": "Planning",
        "files": {},
        "claude": clean_round("spec"),
    },
    "pipeline-refuses-a-draft-spec": {
        "run": "pipeline",
        "stage": "Planning",
        "files": {".workflow/spec.md": "# Spec\n\nStatus: draft\n\n## Picks\n- a: b\n"},
        "claude": [],
    },
    "pipeline-runs-from-the-tasks-to-user-review": {
        "run": "pipeline",
        "stage": "Tasks",
        "files": {},
        "claude": [
            {
                "match": "create-tasks/SKILL.md",
                "do": [write(".workflow/tasks.md", task_file(task(1)))],
                "result": said(problems=[]),
            },
            build(1),
            *clean_round("build"),
        ],
    },
    "pipeline-repairs-what-fails-in-a-clean-copy": {
        "run": "pipeline",
        "stage": "Build",
        "files": ONE,
        "claude": [
            build(1, files=HIDDEN, commits=[("feat(thing): Read the data", ["needs.txt"])]),
            {
                "match": "task-02-clean-copy",
                "do": [write("needs.txt", "src/a.py\n")],
                "result": built(("fix(thing): Read a file git holds", ["needs.txt"])),
            },
            *clean_round("build"),
        ],
    },
    "pipeline-asks-when-the-clean-copy-still-fails": {
        "run": "pipeline",
        "stage": "Build",
        "files": ONE,
        "claude": [
            build(1, files=HIDDEN, commits=[("feat(thing): Read the data", ["needs.txt"])]),
            {"match": "task-02-clean-copy", "result": built(already_done=True)},
        ],
    },
    "pipeline-builds-a-fix-task-then-checks-again": {
        "run": "pipeline",
        "stage": "User Review",
        "files": {".workflow/tasks.md": task_file(task(1, status="Done"))},
        "claude": [
            *round_with(
                "build", [verdict("A")], [write(".workflow/tasks.md", task_file(task(1, status="Done"), task(2)))]
            ),
            build(2),
            *clean_round("build", 2),
        ],
    },
    "pipeline-builds-a-minor-fix-after-the-last-round": {
        "run": "pipeline",
        "stage": "Documentation",
        "files": {
            ".workflow/tasks.md": task_file(task(1, status="Done")),
            ".workflow/reviews/documentation/verified.json": "{}\n",
        },
        "claude": [
            *round_with(
                "documentation",
                [verdict("A", severity="minor")],
                [write(".workflow/tasks.md", task_file(task(1, status="Done"), task(2)))],
            ),
            build(2),
        ],
    },
    "pipeline-verifies-documentation-to-the-end": {
        "run": "pipeline",
        "stage": "Documentation",
        "files": {".workflow/tasks.md": task_file(task(1, status="Done"))},
        "claude": [
            {"match": "verify-documentation/SKILL.md", "result": said(problems=[])},
            *clean_round("documentation"),
        ],
    },
    "pipeline-asks-what-the-documentation-review-left-open": {
        "run": "pipeline",
        "stage": "Documentation",
        "files": {
            ".workflow/tasks.md": task_file(task(1, status="Done")),
            ".workflow/reviews/documentation/verified.json": "{}\n",
        },
        "claude": round_with("documentation", [verdict("A", "question")]),
    },
    "pipeline-stops-when-a-task-is-blocked": {
        "run": "pipeline",
        "stage": "Build",
        "files": ONE,
        "claude": [*refused(1, files=[write("src/new_1.py", NOT_GREEN)])],
    },
    "pipeline-stops-when-a-step-needs-the-user": {
        "run": "pipeline",
        "stage": "Tasks",
        "files": {},
        "claude": [
            {
                "match": "create-tasks/SKILL.md",
                "result": said("needs_input", "The spec is unclear.", "Split it.", problems=[]),
            }
        ],
    },
    "pipeline-has-nothing-to-run-after-the-close": {
        "run": "pipeline",
        "stage": "Feature Closed",
        "files": {},
        "claude": [],
    },
}
