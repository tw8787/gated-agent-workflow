---
name: implement-tasks
model: sonnet
description: "Runs the task list implementation loop — one fresh Sonnet run per task, TDD, tests green, lint and format clean, Documentation updated; the loop checks each task itself and commits it on the feature branch. Checks the preconditions, launches the loop script in the background (it keeps the computer awake and retries interrupted runs itself), waits for it to exit, then hands off to User Review or reports the failed task and unblocks it once the user gives a fix direction. Use when the user says implement the tasks, or invokes /implement-tasks, after the task list is created, or to resume after a shutdown. Not for writing a spec, creating task list, reviewing feedback, or verifying Documentation."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Edit
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(python scripts/run_task_loop.py*)
  - Bash(python scripts/run_chain.py*)
  - Bash(python scripts/check_lock.py*)
---

# implement-tasks

## Trigger

The user invokes `/implement-tasks`. It takes no argument. Only the user invokes this skill.

This skill launches the loop script in the background and waits for it to exit. It never runs the script in the foreground: a foreground Bash call is killed after at most 10 minutes, and the loop runs far longer. The loop keeps the computer awake while it runs, and releases it when it exits; there is no separate keep-awake step. The session must stay open until the loop exits; Claude Code notifies the session when the background script exits, with its exit code and output, and the skill then reads the outcome and hands off in the same session.

## Objective

Get every task in `.workflow/tasks.md` implemented, one at a time, in Build order, by the loop script: failing test first, minimal code, refactor, all tests green, lint and format clean, Documentation updated; the loop checks each task itself and commits it on the feature branch. Check the preconditions, launch the loop in the background, and wait for it to exit. Then, if all tasks are done, hand off to User Review. If a task failed, report it and wait for the user: show its handoff note, get the user's fix direction, unblock the task, and launch the loop again. Nothing else.

The loop and its runner (`scripts/run_claude.py`) already handle what needs no person: a usage limit is waited out, a run cut off without reporting is relaunched at most 2 times, a stale lock of a provably dead loop is cleared, and a task left In progress by a shutdown goes back to To do with its partial work kept. Every task that reaches this skill Blocked needs the user.

## Context

This skill runs in the user's session. The loop clears context between tasks: each task is implemented by one fresh headless run (Sonnet), and that run's context is gone when the task is done. Derive everything from disk. Read these files, in this order:

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `.workflow/tasks.md` — the tasks, their status, and their dependencies.
3. `.workflow/spec.md` — the approved spec. A task run reads only its own task's spec section, never the whole spec.
4. `scripts/run_task_loop.py` — the loop script this skill launches in the background.
5. `.workflow/handoff-note.md` — only if it exists. A note on disk means a previous task run failed and that task has not succeeded since; it names the failed task and why. The loop script deletes the note when that task succeeds.

This skill reads only the files above. In the user's session it dispatches only `update-state` (at hand-off). The task runs dispatch `run-tests` and `write-documentation`, each only when its step says so; they never commit, because the loop makes the commits. It never dispatches another workflow skill.

## Process

### 1. State guard — run first, before any work

Read `.workflow/state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.workflow/state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. The rules allow it at `Implement Tasks`, and at `User Review` or `Verify Documentation` only while a task is Blocked: there it only resumes that Blocked critic fix task (step 3).
- The current git branch is not the feature branch. Derive the expected branch from Feature: the feature branch is named after the feature file.
- `.workflow/tasks.md` is missing. There is no loop without a task list. Tell the user to run create-tasks first.
- `.workflow/spec.md` is missing. Tell the user to run the Planning Session first.
- The feature file or the milestone file is missing. Files on disk win.
- `scripts/run_task_loop.py` is missing. The loop cannot run without its script. Tell the user the script is missing from `scripts/`.

### 2. Read the outcome on disk and pick the behavior

At `Implement Tasks`, read Last completed AFTER the guard passes. It must be `Tasks` (a first pass) or `User Review` (a feedback pass, after user-review returned tasks to To do). Any other value: stop and report the inconsistency. At `User Review` or `Verify Documentation` (a Blocked critic fix task), Last completed is not checked.

Check the loop lock before anything else. Tasks never run in parallel: the loop script takes `.workflow/loop.lock` (holding its process ID) for its whole run and refuses to start while another loop holds it, or while a task run from a dead loop is still alive.

- `.workflow/loop.lock` exists and is held by a running loop (`python scripts/check_lock.py` prints `running`). Stop. Do not launch, do not unblock, do not edit the task list. Report the PID and the lock's start time.
- `check_lock.py` prints `stale`: a stale lock — a loop died without cleaning up (a shutdown, an update restart, a closed session). Do not delete it by hand. Launch the loop (step 4): it clears the lock on its own when it can prove the old loop and every run it started are dead, and refuses, with the reason, when it cannot.
- No lock: no loop is running.

Then pick the behavior from the task list, in this order. The first match wins:

| Tasks | Meaning | Go to |
|---|---|---|
| Every task is Done | The loop finished | Step 5 |
| A task is Blocked | The loop stopped on a task that needs the user | Step 3 |
| A task is In progress | A loop stopped mid-task (a shutdown, a closed session); the loop recovers it on launch | Step 4 |
| An unblocked To do task exists | A first pass, or a feedback pass for the tasks user-review returned to To do | Step 4 |

A failed task is handled whatever Last completed is (`Tasks` or `User Review`). None of these paths changes the state, except the hand-off in step 5. Current node stays `Implement Tasks` and Last completed stays as it is while the loop runs, fails, and is retried.

### 3. Unblock the failed task

The failed task is the one task that is Blocked (failure-blocked). There is at most one: the loop stops at the first failure, and this skill does not launch while a task is Blocked. If more than one task is Blocked, stop and report them all — the task list is inconsistent.

- Show the user `.workflow/handoff-note.md`. It always names the task and the reason: the run writes it when it stops on its own terms, and the loop writes or extends it when the run could not (it reached the turn cap, stayed interrupted after the runner's retries, ran out of usage-limit waits, or failed the loop's own check). If the reason is `usage limit, retry as is`, nothing in the task failed: say so, and suggest the direction "retry as is" once the limit has reset.
- Ask the user for the fix direction, and wait for the answer. Do not unblock a task without one. If the user wants to stop instead, stop; the task stays as it is.
- Append the fix direction to the handoff note, under a `## Fix direction from the user` heading. If no note names the task (an interrupted run), write a short one from the template below, naming the task and the direction. The loop pastes the note into the task run's prompt, so the note is how the direction reaches the run.
- When the fix direction lets the task change an existing test, add that test to the task's Tests line. Then search that test's file for every helper the change touches, and add every other test that calls one of them: the loop blocks a task that changes a helper an unlisted test calls.
- Set the task's Status line in `.workflow/tasks.md` to `To do`. Apart from the Tests line above, change nothing else in the task list.
- Do not clear the handoff note. The loop deletes it when the task succeeds.
- Go to step 4. The loop picks this task first: every task before it in Build order is already Done, because the loop stopped at it.

### 4. Launch the loop in the background

1. Launch the chain with the Bash tool's background option (`run_in_background: true`), from the repo root:

   ```
   python scripts/run_chain.py
   ```

   At Implement Tasks the chain runs the task loop (`scripts/run_task_loop.py`); when every task is Done it moves the state to User Review itself, runs the Implementation critic loop with its fix tasks, and stops at the User Review gate. A Blocked task stops it with `CHAIN_RESULT: intervention`.

2. Tell the user the loop is running in the background, that this session must stay open until it exits, and that the session will report when it does. Tell them a status window opens by itself and closes when it ends, and that a notification appears when it needs them or finishes. Then end the turn.

Never run the script in the foreground. Do not poll the script's output while it runs; the exit notification wakes the session. Do not run tasks by hand. Do not start a second loop while one is running.

When the exit notification arrives, read the chain's last line (`CHAIN_RESULT: …`). `gate review` means every task is built and the critic loop is done: report it (step 5) and stop. Otherwise re-read `.workflow/tasks.md` and apply step 2's table again: every task Done goes to step 5; a Blocked task goes to step 3 (show the note, ask for the fix direction). Exit 0 with tasks not all Done, or exit 1 with no Blocked task, is an inconsistency: report the exit code, the script's last lines, and the task statuses, and stop.

If the session closed or the computer shut down before the loop exited, invoking this skill again resumes the work: step 2 sends an In progress task or a stale lock to step 4, and the loop recovers both from disk. A run a dead loop started may still be alive (killing a loop does not kill its `claude -p` child); the loop then refuses to start and names it. Report that and wait; do not retry until it has finished.

### 5. Hand off to User Review

Every task is Done. Before handing off, verify:

- No task is In progress or Blocked.
- `.workflow/handoff-note.md` does not exist. If it does, a note was left behind: report it and stop.
- `git status` shows no uncommitted changes outside ignored files. If it does, a task run left work uncommitted: report the files and stop.

When the chain ran the loop, it already moved the state to User Review and ran the Implementation critic loop; do not invoke `update-state` again. Only if the state still reads Implement Tasks (the loop was run without the chain), invoke the `update-state` skill with the argument `User Review`. Then stop and report. The report lists every `- Found:` line in the task list, with its task, so the user can bring each one to User Review. The user starts a fresh session (or runs `/clear`).

## Per-task process (followed by each fresh task run)

Each task is implemented by one fresh headless run (Sonnet). The run reads this skill and follows these steps for its one task, in order. The run's context is cleared when the task is done; the only things that survive are the files on disk (code, tests, Documentation, task list, state, git log). The run never writes `.workflow/state.md`, never writes a Status line in the task list, and never commits: the loop does all three, after it has checked the task itself. The run dispatches the utility skills (`run-tests`, `write-documentation`) with the Skill tool, which the loop script allows. The run is unattended: a hook blocks any change to `.local-docs/`, `.workflow/state.md`, `scripts/`, `.claude/`, or `CLAUDE.md`, and `--no-verify`.

### 1. Pick up the task

The task is named in the run's prompt (task ID, spec section, Acceptance, Tests, Documentation to update, Code files). Read `.workflow/tasks.md` and confirm the task is In progress (the loop set it) and its Depends on tasks are Done. If not, stop and print NEEDS_INTERVENTION with the reason — do not implement it.

If a handoff note names this task (`.workflow/handoff-note.md`), read it first. It says what a previous run tried and why it failed, and the user's fix direction. Follow the fix direction. Do not redo what it says was already tried.

If the prompt or the note says an earlier run of this task was cut off (a usage limit, a shutdown, a closed session), it may have left uncommitted work. Do not assume a clean working tree. Read `git status` and `git diff`. Keep what is correct and matches the task, and finish or rewrite the rest. Never discard it with `git checkout`, `git restore`, `git reset`, or `git stash`. TDD still holds for the leftover code: a test that passes because the earlier run already wrote the code goes through the break check (step 3).

If the task has `- Feedback` lines in the task list (added by user-review), this is a feedback pass, and the Feedback items are work. The prompt lists them under "Feedback for this round". A green suite does not mean the task is done. Do not assume the task's Acceptance is still met either: a Major update can change a task's Acceptance and Tests after its Feedback lines were written. Check every Acceptance criterion against the code, and check that every test named in the task's Tests field exists. Build any criterion that is not met, and any missing test, test-first as on a first pass. The task is done only when every Acceptance criterion is met with its tests, and each Feedback item is applied or is marked `task list only` (that item needs no code, test, or Documentation change). An item applied in an earlier round (the code already matches it) needs no change; check the code before deciding that, and say so in the commit body of the round's other work.

Only one task is In progress at a time (WIP limit 1). If another task is also In progress, stop and print NEEDS_INTERVENTION.

### 2. Read only the task's spec section and the conventions

Read the Design details subsection the task names. Read only that section. Do not read the whole spec. The Acceptance criteria in the task are the definition of done for this task. If the section has no acceptance criteria, stop and print NEEDS_INTERVENTION — the spec needs more detail, not a workaround.

### 3. TDD — failing test first

Write the test(s) first, from the task's Tests field: one test per acceptance criterion (or per testable behavior), named `test_<behavior>_<condition>`, in `tests/` mirroring the source layout. Then dispatch `run-tests` for a targeted run of the task's test files only (never the full suite here) and confirm red: the test count is greater than zero and the new test fails the way expected. A run that reports zero tests is a setup failure, not a pass — stop and print NEEDS_INTERVENTION. Do not write the test and the implementation in the same step. Do not write code before the failing test is seen.

The break check — a test that is green before any code is written. The behavior already exists: a criterion the spec marks `(no-change)`, or a behavior an earlier task (or an earlier, cut-off run of this task) already built. Do not stop for it. Prove the test can fail instead: temporarily break the code under test on purpose (for example, make it set the checked value to a wrong one), dispatch `run-tests` for a targeted run of that test's file and see that test fail the way expected, remove the break, and see it pass again with another targeted run. A test that passes the break check is kept, and the task continues; the behavior needs no new code. Say in the commit message body which code already provided the behavior (name the code, such as `BottomBar._place_group`, never a task), and that the break was seen. If the test cannot be made to fail, it proves nothing — stop and print NEEDS_INTERVENTION.

Exception — a behavior-preserving task. Only when all of the task's changes for this run are refactoring — every Feedback note item on the task for this round is marked `refactor (no behavior change)`, and nothing else on the task changed — is there no red step. If any item changes behavior (a tuning value, a fix, a changed Acceptance), the whole task follows normal TDD. The same holds when step 1's check finds an Acceptance criterion not met or a listed test missing: building it is not a refactor. For a pure refactor task: a change that keeps behavior the same cannot make a test fail first. Instead, dispatch `run-tests` to run the full suite and confirm it is green before changing anything, make the change, then continue at step 5. This is the one task shape with two full-suite runs: the existing tests are its only proof, so it needs them green before and after. The existing tests are the safety net; do not add a test that only restates them. If the change would alter any observable behavior, it is not a refactor: stop and print NEEDS_INTERVENTION.

### 4. Write minimal code, then refactor

Write the smallest code that makes the test pass, following the conventions file. Then dispatch `run-tests` for a targeted run of the task's test files and see green. When a test fails, find out why before changing anything: state the cause, then fix the code, not the test. A test this task wrote this round may be corrected when the cause shows the test was wrong. A test the task does not list in its Tests field is protected: never edit, delete, or weaken it, even in a file the task edits, and never change a helper method an unlisted test calls. If the cause shows a protected test is wrong, stop and print NEEDS_INTERVENTION, naming the test and the cause. The loop checks this from the diff, test function by test function. The same failure twice in a row is no progress: stop instead of trying a third time the same way. Then refactor, keeping them green (a targeted run again). Do not run the full suite here: it runs once per task, at step 7, after lint, the conventions review, and the Documentation, so that one run covers all of them. An attempt in the step 7 budget counts from the first red run after code is written, targeted or full. Search first when a change crosses files: list every use of a changed public method or signal, and change them all in the same commit.

If the task needs a system that does not exist in the spec, or a change the spec does not describe, stop and print NEEDS_INTERVENTION — that is invention or scope creep, not this task. Do not invent a system. Do not expand the scope. Do not add a task.

Create and change files with the Write and Edit tools, never with shell redirection (`cat > file`, `echo >>`, `sed -i`) or an inline script (`python -`, `Set-Content`). On Windows those can save non-ASCII characters (an em dash, an arrow) in the wrong encoding; the Write and Edit tools always save UTF-8. This applies to code, tests, Documentation, the System Map, and `.workflow/tasks.md`.

Existing code in the files the task edits. Every file the task edits leaves the task meeting the coding conventions, including code the task did not write. Fix these, but only when the fix does not change behavior. The existing tests stay green and are the proof. Do not touch files the task does not otherwise edit.

A behavior problem in existing code (a bug, a missing guard, an edge case nobody decided) is not this task's to fix: fixing it changes behavior the spec does not describe. Do not fix it and do not document it as intended. Record it on the task in `.workflow/tasks.md` as a `- Found:` line (one line: the file, the function, what goes wrong, and an example), and continue the task. User Review decides what to do with it.

### 5. Lint, format, and conventions review — no test run

Run `python scripts/run_lint.py <files>` on the files the task changed. Fix every finding, then re-run until both are clean. Lint and format failures are fixed inside the 3-attempt budget of step 7: a fix cycle that chases a lint finding counts as an attempt. A commit is made only when the full suite is green, lint and format are clean, and the conventions review passes.

Then review the full content of every file the task changed, not only the diff, against the review checklist in the conventions file (the checks lint cannot do). Fix every miss. Do not run the tests here: step 7's full run checks these fixes. Do not skip an item because the code was there before the task: step 4's rule on existing code applies.

### 6. Documentation — no test run

If the task changed behaviour, dispatch `write-documentation` for the task's Documentation to update field (once per file named). If the task changed no behaviour, no Documentation churn. The Documentation is written before the full run so that a docs-sync test, where the project has one, checks it.

### 7. Run the full suite once — at most 3 fix attempts — then the commit plan

Dispatch `run-tests` to run the full suite. This is the task's one full run: it checks the code, the conventions fixes, and the Documentation together. If it is green, write the commit plan (below).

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

## Rules

- One task at a time, in Build order. WIP limit 1. Only one task is In progress at a time. Never two loops: the script's `.workflow/loop.lock` and its orphaned-run check enforce it. This skill never deletes a lock; the loop clears a stale one itself, only when its loop is provably dead.
- One fresh Sonnet session per task. Context clears between tasks. The loop script runs the sessions; the user does not start a fresh session per task manually.
- This skill launches the loop script in the background (`run_in_background`) and never in the foreground — a foreground Bash call is killed after at most 10 minutes. The loop keeps the computer awake while it runs. The session stays open until the loop exits; the exit notification is the hand-back.
- A failed task unblocks only when the user gives a fix direction. This skill then records it in the handoff note and sets the task to To do; the loop never picks a Blocked task.
- Interrupted runs and usage limits are the runner's (`scripts/run_claude.py`): it waits out a usage limit and relaunches a run that ended without reporting, at most 2 times in a row. A run that reaches the 100-turn cap is stuck and is never relaunched. When the runner's retries are spent, the task is Blocked like any failure.
- TDD is a hard rule. No test, no commit — except the test-setup commit itself, which is already done, and a behavior-preserving `refactor (no behavior change)` task, which proves green before and after instead.
- At most 3 fix attempts per task run, and the same failure twice in a row ends them early. Then stop, write the handoff note, print NEEDS_INTERVENTION, and wait for the user. The loop marks the task Blocked.
- A failure is understood before it is fixed. A test the task does not list is protected: never edited to make code pass.
- A failure is reported with its reason. A handoff note that only says the task failed is not a handoff note.
- The loop, not the run, makes the commits, from the run's commit plan, after its own check. A commit a hook refuses is a user intervention, never retried. Never use `--no-verify`.
- Never push, merge, or commit to main from this skill. Code commits go on the feature branch. Pushing and merging need explicit approval in the session.
- Never invent a system, expand the scope, or add a task. A task with no spec section is scope expansion.
- The task list and spec are uncommitted working files. The state file is gitignored. A task commit includes code, tests, and Documentation — nothing else. A generated file goes in the same commit as its source.
- The playtest checklist for a task is verified by the user at User Review, not by the loop. The loop cannot play the game. A task is Done when its tests are green, lint and format are clean, its Documentation is updated, and its work is committed. If the user's playtest finds a problem, it returns as feedback through user-review.
- This skill is self-contained. It inlines the rules it needs and references only committed files: `.workflow/tasks.md`, `.workflow/spec.md`, `scripts/run_task_loop.py`, `scripts/run_claude.py`, `.workflow/state.md`, and the `run-tests`, `write-documentation`, and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

When the loop is launched (step 4), report exactly this:

```
Preconditions: passed
Tasks: <done> done, <to do> to do
Unblocked: <task-id, set to To do | none>
Loop: running in the background
Next: keep this session open; I report when the loop exits.
```

At hand-off (step 5), report exactly this:

```
Tasks: <count> done
Loop: exited 0
State: User Review, last completed Implement Tasks
Next: the user starts a fresh session (or runs `/clear`) for User Review.
```

When the loop stopped for user intervention, report instead: the loop's exit code, the task, the handoff note's contents (what failed and why, what was tried, what is needed), and ask for the fix direction (step 3). Report only. The report itself does no work.

If the skill stopped at the guard, report instead: what the current state is, which check failed, and what to invoke instead.

## Edges

| Scenario | Action |
|---|---|
| `.workflow/state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the feature branch | Stop. Tasks are implemented on the feature branch |
| `.workflow/tasks.md` missing | Stop, tell the user to run create-tasks first |
| `.workflow/spec.md` missing | Stop, tell the user to run the Planning Session first |
| `scripts/run_task_loop.py` missing | Stop, tell the user the loop script is missing from `scripts/` |
| Loop exits, all tasks Done | Verify no handoff note and no uncommitted changes, then update-state to User Review |
| Loop exits, a task Blocked (`usage limit, retry as is`) | The runner's usage-limit waits are spent. Nothing in the task failed: show the note, suggest "retry as is" once the limit has reset (step 3) |
| Loop exits, a task Blocked (`reached the turn cap`, `ended without reporting`, `failed the loop's check`, `a commit failed`) | The loop wrote the reason in the handoff note. Show it and ask for the fix direction (step 3) |
| Loop exits, a task Blocked by its own NEEDS_INTERVENTION and handoff note | A real failure. Report the exit code, show the handoff note, ask for the fix direction |
| Task run starts with uncommitted work from a cut-off run | Review and keep or finish it. Never discard it. A test already green goes through the break check |
| Loop exit code and task list disagree | Report the exit code, the script's last lines, and the task statuses, and stop |
| Invoked, all tasks already Done (the loop finished in a session that closed) | Same as loop exits, all tasks Done |
| Invoked, a task Blocked | Show the handoff note, ask for the fix direction |
| Fix direction given | Append it to the handoff note; if it lets the task change a test, list that test and every test sharing a helper it touches; set the task To do, launch the loop |
| User gives no fix direction, or wants to stop | Stop. The task stays Blocked |
| More than one task Blocked or In progress | Stop, report them all — the task list is inconsistent |
| Invoked, `.workflow/loop.lock` held by a running process | A loop is running. Stop — do not launch, unblock, or edit the task list |
| Invoked, `.workflow/loop.lock` stale (its process is gone) | Launch the loop: it clears the lock when the old loop is provably dead, and refuses with the reason when not |
| Invoked, a task In progress, no live loop | A loop stopped mid-task (a shutdown, a closed session). Launch the loop: it sets the task back to To do and names the partial work in the handoff note |
| Launch refused: a task run is still running | An orphaned task run from a dead loop. Report it and wait for it to finish; never start a second loop beside it |
| Asked to run the loop in the foreground | Do not. A foreground call is killed after 10 minutes — background only |
| Task run prints no marker | The runner relaunches it, at most 2 times in a row; then the loop blocks the task (`ended without reporting`) |
| Task run reaches the turn cap | Stuck, not interrupted: never relaunched; the loop blocks the task (`reached the turn cap`) |
| Task run prints `TASK_DONE` but the loop's check fails | The loop blocks the task (`failed the loop's check`) and writes what it found in the handoff note |
| Feedback pass, suite green | Not done. Check every Acceptance criterion and every listed test (a Major update may have changed them) and build what is missing, test-first; the task is done when the Acceptance is met and each Feedback item is applied or `task list only` |
| Resumed or feedback task, all its work already done by an earlier task or round | Clean tree, no plan, `TASK_ALREADY_DONE <task-id>`; the loop checks the full suite and closes it Done with no commit |
| First pass with nothing to build | Handoff note, `NEEDS_INTERVENTION`: the task may not belong in the task list |
| 3rd fix attempt fails, or the same failure twice | Handoff note, NEEDS_INTERVENTION, wait for the user; the loop marks the task Blocked |
| A protected test seems wrong | Never edit it. Handoff note naming the test and the cause, NEEDS_INTERVENTION |
| A commit from the plan fails (a hook refused it) | The loop blocks the task (`a commit failed`); never retried, never `--no-verify` |
| All of the task's changes are `refactor (no behavior change)` items | No red step: full suite green before and after the change |
| A task mixes a refactor item with any behavior change | Normal TDD for the whole task |
| Task needs a system not in the spec | NEEDS_INTERVENTION — invention, not this task |
| Task's spec section has no acceptance criteria | NEEDS_INTERVENTION — the spec needs more detail |
| Test is green before the code | The behavior already exists (`(no-change)`, or an earlier task built it). Break check: break the code on purpose, see it fail, remove the break, see it pass; keep the test, say so in the commit message body, continue |
| A test cannot be made to fail by the break check | NEEDS_INTERVENTION — the test proves nothing |
| Zero tests ran | NEEDS_INTERVENTION — setup failure, not a pass |
| Another task is In progress | NEEDS_INTERVENTION — WIP limit 1 |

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

## Template — task-run prompt (built by the loop script)

The loop script builds one prompt per task run. The prompt names the task and tells the run to read this skill and follow its Per-task process for that task, then print exactly one marker. The prompt is:

```
Read .claude/skills/implement-tasks/SKILL.md and follow its Per-task process for one task.

Task: <task-id> — <Goal>
Spec section: <Section name> (.workflow/spec.md#section-anchor)
Acceptance: <acceptance criteria for this task>
Tests: <test names>
Documentation to update: <docs/documentation/[system].md, or new file>
Code files: <expected files>
Conventions: <the conventions file workflow.json names>

[Only when the task has - Feedback lines:]
Feedback for this round (this is work; do not assume the Acceptance above is met — a Major update may have changed it, so check each criterion and each listed test against the code and build what is missing, test-first):
- Feedback (<n>): <item>
- Feedback (<n>): <item>

[Handoff note for this task, if .workflow/handoff-note.md names it — paste the note.]

Work the task. Do not commit and do not change any Status line: write .workflow/commit-plan.json as the skill describes, and the loop checks the task and makes the commits.
When the task is done, print exactly one marker on its own line: TASK_DONE <task-id>.
If an earlier task or round already did all of this task's work, so there is nothing to commit, print exactly one marker on its own line: TASK_ALREADY_DONE <task-id>.
If it cannot be done, write .workflow/handoff-note.md as the skill describes and print exactly one marker on its own line: NEEDS_INTERVENTION.
```

The script fills the placeholders from `.workflow/tasks.md` and `.workflow/spec.md`. The prompt loads only this task's spec section, never the whole spec. The Feedback block copies every `- Feedback` line of the task, as written; the script leaves the block out when the task has none.
