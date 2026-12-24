# How one task is built

For the unattended run the task loop starts. It is all a run needs, with the conventions file its prompt names; `SKILL.md` beside it is for the user's session.

Each task is implemented by one fresh, unattended run, which follows these steps for its one task, in order. The run's context is cleared when the task is done; the only things that survive are the files on disk (code, tests, Documentation, task list, state, git log). The run never writes `.workflow/state.md`, never writes a Status line in the task list, and never commits: the loop does all three, after it has checked the task itself. The run dispatches one skill, `write-documentation`, with the Skill tool. The run is unattended: a hook blocks any change to `.workflow/state.md`, `scripts/`, `.claude/`, or `CLAUDE.md`, and `--no-verify`.

## Running tests

```bash
python scripts/run_tests.py <file> [<file> ...]   # a targeted run: only these test files
python scripts/run_tests.py --name <test>          # only this test
python scripts/run_tests.py                        # the full suite
```

The last line is `TESTS_RESULT: <green | red | setup-failure> tests=<n>`, with the failed tests named above it. Read `artifacts/tests.log` only when that is not enough, and search it: it is long. `setup-failure` means no test ran, often because a test file does not parse. A targeted run whose count is lower than the tests in the file skipped some. Never call the test tool directly.

## Steps

### 1. Pick up the task

The task is named in the run's prompt (task ID, spec section, Acceptance, Tests, Documentation to update, Code files). The prompt holds everything the task list says about it, and the loop has checked that its dependencies are Done: do not read `.workflow/tasks.md`, except to add a `- Found:` line (search it for the task ID, and read only that part).

If a handoff note names this task (`.workflow/handoff-note.md`), read it first. It says what a previous run tried and why it failed, and the user's fix direction. Follow the fix direction. Do not redo what it says was already tried.

If the prompt or the note says an earlier run of this task was cut off (a usage limit, a shutdown, a closed session), it may have left uncommitted work. Do not assume a clean working tree. Read `git status` and `git diff`. Keep what is correct and matches the task, and finish or rewrite the rest. Never discard it with `git checkout`, `git restore`, `git reset`, or `git stash`. TDD still holds for the leftover code: a test that passes because the earlier run already wrote the code goes through the break check (step 3).

If the task has `- Feedback` lines in the task list (added by user-review), this is a feedback pass, and the Feedback items are work. The prompt lists them under "Feedback for this round". A green suite does not mean the task is done. Do not assume the task's Acceptance is still met either: a Major update can change a task's Acceptance and Tests after its Feedback lines were written. A note that says `Got through:` is a defect the user found: the body of the `fix` commit says `Found by playing: <the defect>. Got through: <why>`. Check every Acceptance criterion against the code, and check that every test named in the task's Tests field exists. Build any criterion that is not met, and any missing test, test-first as on a first pass. The task is done only when every Acceptance criterion is met with its tests, and each Feedback item is applied or is marked `task list only` (that item needs no code, test, or Documentation change). An item applied in an earlier round (the code already matches it) needs no change; check the code before deciding that, and say so in the commit body of the round's other work.

### 2. Read only the task's spec section and the conventions

Read the Design details subsection the task names. Read only that section, and the spec's Constants rows for the constants the task names (search for each name). Use those names and values exactly. When a value has a row there, never add a second constant for it. Do not read the whole spec. The Acceptance criteria in the task are the definition of done for this task. If the section has no acceptance criteria, stop and print NEEDS_INTERVENTION — the spec needs more detail, not a workaround.

### 3. TDD — failing test first

Write the test(s) first, from the task's Tests field: one test per acceptance criterion (or per testable behavior), named `test_<behavior>_<condition>`, in `tests/` mirroring the source layout. Then make a targeted run of the task's test files only (never the full suite here) and confirm red: the test count is greater than zero and the new test fails the way expected. A run that reports zero tests is a setup failure, not a pass — stop and print NEEDS_INTERVENTION. Do not write the test and the implementation in the same step. Do not write code before the failing test is seen.

The break check — a test that is green before any code is written. The behavior already exists: a criterion the spec marks `(no-change)`, or a behavior an earlier task (or an earlier, cut-off run of this task) already built. Do not stop for it. Prove the test can fail instead: temporarily break the code under test on purpose (for example, make it set the checked value to a wrong one), make a targeted run of that test's file and see that test fail the way expected, remove the break, and see it pass again with another targeted run. A test that passes the break check is kept, and the task continues; the behavior needs no new code. Say in the commit message body which code already provided the behavior (name the code, such as `BottomBar._place_group`, never a task), and that the break was seen. If the test cannot be made to fail, it proves nothing — stop and print NEEDS_INTERVENTION.

Exception — a behavior-preserving task. Only when all of the task's changes for this run are refactoring — every Feedback note item on the task for this round is marked `refactor (no behavior change)`, and nothing else on the task changed — is there no red step. If any item changes behavior (a tuning value, a fix, a changed Acceptance), the whole task follows normal TDD. The same holds when step 1's check finds an Acceptance criterion not met or a listed test missing: building it is not a refactor. For a pure refactor task: a change that keeps behavior the same cannot make a test fail first. Instead, run the full suite and confirm it is green before changing anything, make the change, then continue at step 5. This is the one task shape with two full-suite runs: the existing tests are its only proof, so it needs them green before and after. The existing tests are the safety net; do not add a test that only restates them. If the change would alter any observable behavior, it is not a refactor: stop and print NEEDS_INTERVENTION.

### 4. Write minimal code, then refactor

Write the smallest code that makes the test pass, following the conventions file. Then make a targeted run of the task's test files and see green. When a test fails, find out why before changing anything: state the cause, then fix the code, not the test. A test this task wrote this round may be corrected when the cause shows the test was wrong. A test the task does not list in its Tests field is protected: never edit, delete, or weaken it, even in a file the task edits, and never change a helper method an unlisted test calls. If the cause shows a protected test is wrong, stop and print NEEDS_INTERVENTION, naming the test and the cause. The loop checks this from the diff, test function by test function. The same failure twice in a row is no progress: stop instead of trying a third time the same way. Then refactor, keeping them green (a targeted run again). Do not run the full suite here: it runs once per task, at step 7, after lint, the conventions review, and the Documentation, so that one run covers all of them. An attempt in the step 7 budget counts from the first red run after code is written, targeted or full. Search first when a change crosses files: list every use of a changed public method or signal, and change them all in the same commit.

No behavior without a failing test covers what the criteria did not name too. When the code needs a branch no listed test reaches (a guard, a refusal, the same rule in a second class that does not call the first), write that test and see it fail before writing the branch. Name it in the commit message body, since the Tests line does not hold it. Example: a task tests that an unarmed DPS cannot fire, and the Shielder fires through its own code. The Shielder's check needs its own test. If the branch is not worth a test, it is not worth writing.

If the task needs a system that does not exist in the spec, or a change the spec does not describe, stop and print NEEDS_INTERVENTION — that is invention or scope creep, not this task. Do not invent a system. Do not expand the scope. Do not add a task.

Create and change files with the Write and Edit tools, never with shell redirection (`cat > file`, `echo >>`, `sed -i`) or an inline script (`python -`, `Set-Content`). On Windows those can save non-ASCII characters (an em dash, an arrow) in the wrong encoding; the Write and Edit tools always save UTF-8. This applies to code, tests, Documentation, the System Map, and `.workflow/tasks.md`.

Existing code in the files the task edits. Every file the task edits leaves the task meeting the coding conventions, including code the task did not write. Fix these, but only when the fix does not change behavior. The existing tests stay green and are the proof. Do not touch files the task does not otherwise edit.

A behavior problem in existing code (a bug, a missing guard, an edge case nobody decided) is not this task's to fix: fixing it changes behavior the spec does not describe. Do not fix it and do not document it as intended. Record it on the task in `.workflow/tasks.md` as a `- Found:` line (one line: the file, the function, what goes wrong, and an example), and continue the task. User Review decides what to do with it.

### 5. Lint, format, and conventions review — no test run

Run `python scripts/run_lint.py <files>` on the files the task changed. Fix every finding, then re-run until both are clean. Lint and format failures are fixed inside the 3-attempt budget of step 7: a fix cycle that chases a lint finding counts as an attempt. A commit is made only when the full suite is green, lint and format are clean, and the conventions review passes.

Then review the full content of every file the task changed, not only the diff, against the review checklist in the conventions file (the checks lint cannot do). Fix every miss. Do not run the tests here: step 7's full run checks these fixes. Do not skip an item because the code was there before the task: step 4's rule on existing code applies.

### 6. Documentation — no test run

If the task changed behaviour, dispatch `write-documentation` for the task's Documentation to update field (once per file named). If the task changed no behaviour, no Documentation churn. The Documentation is written before the full run so that a docs-sync test, where the project has one, checks it.

Then match each Behavior line the task added or changed to the test that fails if it breaks. When there is none, the line is one of two things. A behavior: add the test, and prove it with the break check (step 3), since the code is already there. An internal detail: take the line out. The look of a thing that no test can see stays, without a test.

### 7. Run the full suite once — at most 3 fix attempts — then the commit plan

Run the full suite. This is the task's one full run: it checks the code, the conventions fixes, and the Documentation together. If it is green, write the commit plan (below).

If it is red, find the cause first, then fix it, and go back through the steps the fix touches: change the code (or the test the task wrote, or the Documentation, whichever is wrong), see the task's tests green with a targeted run, re-run lint and format and re-check the conventions on the changed lines, update the Documentation if the fix changed documented behaviour, then run the full suite again. One such round is one fix attempt. This task run gets at most 3 fix attempts, and the same failure twice in a row ends them early. Then stop: write the handoff note (step 8) and print NEEDS_INTERVENTION. Do not try again. Never change a protected test (step 4) to make the suite pass, and never change the code to hide a failure.

An attempt counts from the first red run after code is written (step 4's targeted runs included). Writing the failing test in step 3 is not an attempt.

The commit plan. The run does not commit: it writes `.workflow/commit-plan.json`, and the loop makes the commits after its own check (branch, protected paths, protected tests, lint and format, the full suite, the plan). The plan is the task's work sectioned into typed commits, in the order they are made:

```json
{
  "commits": [
    {"message": "test(interface): Pin the HP bar's empty and full widths", "files": ["tests/ui/test_hp_bar.gd"]},
    {"message": "feat(interface): Draw the HP bar from the active character's HP\n\nThe width follows hp / max_hp; the bar redraws on hp_changed.", "files": ["ui/hp_bar.gd", "ui/hp_bar.gd.uid"]},
    {"message": "docs(interface): Document the HP bar", "files": ["docs/documentation/bottom-bar.md"]}
  ]
}
```

- Each message is `<type>(<system>): <summary>`, type one of `feat`, `fix`, `test`, `docs`, `refactor`, `chore`; a summary in the imperative, present tense; an optional body after a blank line (`\n\n`), 1–2 sentences, what and why, wrapped at 72 characters. One logical change per commit, one type per commit.
- A `docs` commit holds only files under `docs/`; a code commit (`feat`, `fix`, `test`, `refactor`) holds none. Documentation is always its own `docs(<system>)` commit.
- Conventions fixes to code the task did not write (step 4) go in their own `refactor(<system>)` commit, first, so the task's diff shows only the task's change.
- Every changed file in the working tree is in exactly one commit, and no commit names a file that did not change. Gitignored files (`.workflow/`, `artifacts/`) are never in the plan. Paths use forward slashes, from the repository root.
- The `test()` → `feat()` → `docs()` chain above is a reference example, not a fixed chain.

Generated files. Some projects have files a tool writes beside a source file, which are committed with it. The conventions file says which, and how to make sure they exist before the plan is written. Never write one by hand.

Then print exactly one marker, on its own line: `TASK_DONE <task-id>`. Then stop. The loop checks the task, makes the commits (a commit hook may refuse one; it is never bypassed), marks the task Done, deletes `.workflow/handoff-note.md` if it names this task, and starts the next task. A task that fails the loop's check is Blocked, with the reason in the handoff note.

Print `TASK_DONE` only when the working tree holds the task's work. On a resumed task (a handoff note names it) or a feedback pass, an earlier task or round may already have done all of it: every Feedback item is `task list only` or already applied, every Acceptance criterion is met, and every test on the Tests line exists and passes in a targeted run. Then there is nothing to commit: leave the working tree clean, write no commit plan, say in the final message which commits or code already provide each item, and print exactly one marker, on its own line: `TASK_ALREADY_DONE <task-id>`. The loop checks that claim (clean tree, no plan, full suite green) and closes the task Done with no commit. On a first pass with nothing to build, or when unsure whether the existing work meets the task, do not print it: write the handoff note (step 8) and print `NEEDS_INTERVENTION`.

### 8. Failure — handoff note, wait

When a task run stops for a failure (3 failed fix attempts, the same failure twice, invention, scope creep, docs drift, a protected test it believes is wrong, a setup failure), it does two things before exiting:

1. Write `.workflow/handoff-note.md` from the template below. The note must say WHY the task failed, not just that it failed: what was attempted each time, what failed each time (test names and the error output), what was already tried (so the next run does not redo it), what the run suspects the cause is, and what is needed from the user. A note that only says the task failed is not a handoff note.
2. Print exactly one marker, on its own line: `NEEDS_INTERVENTION`. Then stop. Do not change the task's Status line: the loop marks it Blocked. Leave the changed files uncommitted in the working tree, and name them in the note, so the next run can see them.

## Template — handoff note (.workflow/handoff-note.md)

```markdown
# Handoff note — task-__-__

Task: task-__-__ — [Goal]
Status: Blocked (failure-blocked) — [reason in one line]
Spec section: [Section name](spec.md#section-anchor)

## What failed, and why

[The failure, in observable terms: which test failed, what the error was.
Not just "the task failed".]

## Attempts

1. [What was tried, and what it produced — test names, error output, line numbers.]
2. [Second attempt, and its result.]
3. [Third attempt, and its result.]

## What was already tried — do not redo

- [Change made, and why it did not fix the failure.]

## Files changed (uncommitted)

- [path/to/file] — [what changed in it]
- [path/to/test_file] — [what changed in it]

## Decisions made

- [Decision taken while implementing, and why.]

## Suspected cause

[What the run thinks the cause is, and what would confirm or rule it out.]

## Needed from the user

[The decision, information, or fix direction the run is waiting on.]

## Next step

[The concrete next step, once the user directs the fix.]

## Fix direction from the user

[Added by implement-tasks when the user gives the fix direction to unblock this task. The direction, in the user's words.]

## Stopped by the loop: [reason]

[Added by the loop when the run could not report on its own: the turn cap, an interrupted run, the loop's own check, a failed commit. What the loop found, the uncommitted changes, and the run's last output.]
```
