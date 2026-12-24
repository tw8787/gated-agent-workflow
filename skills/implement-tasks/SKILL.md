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
- The Tests line is what the loop protects tests with, so only the user widens it. When the loop's check stopped the task over an unlisted test, first read the diff of the test or helper it names. Tell the user whether the test itself changed, only a helper it uses, or neither. Neither means the check is wrong: say so, and do not list tests to get past it. Suggest adding a test only when the change to it is right, and name each one.
- When the fix direction says the task may change an existing test, add that test to the task's Tests line. Then search that test's file for every helper the change touches, and add every other test that calls one of them: the loop blocks a task that changes a helper an unlisted test calls.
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

## The task run

The loop starts one fresh run per task, with the task's own fields in the prompt, and tells it to follow `TASK-RUN.md`, in this folder. That file is for the run; this session does not read it.
