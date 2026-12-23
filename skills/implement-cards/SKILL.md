---
name: implement-cards
model: sonnet
description: "Runs the kanban implementation loop — one fresh Sonnet run per card, TDD, tests green, lint and format clean, Documentation updated; the loop checks each card itself and commits it on the scope branch. Checks the preconditions, launches the loop script in the background (it keeps the computer awake and retries interrupted runs itself), waits for it to exit, then hands off to User Review or reports the failed card and unblocks it once the user gives a fix direction. Use when the user says implement the cards, or invokes /implement-cards, after the kanban is created, or to resume after a shutdown. Not for writing a PRD, creating kanban, reviewing feedback, or verifying Documentation."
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
  - Bash(python scripts/run_agentic_loop.py*)
  - Bash(python scripts/run_chain.py*)
  - Bash(python scripts/check_lock.py*)
---

# implement-cards

## Trigger

The user invokes `/implement-cards`. It takes no argument. Only the user invokes this skill.

This skill launches the loop script in the background and waits for it to exit. It never runs the script in the foreground: a foreground Bash call is killed after at most 10 minutes, and the loop runs far longer. The loop keeps the computer awake while it runs, and releases it when it exits; there is no separate keep-awake step. The session must stay open until the loop exits; Claude Code notifies the session when the background script exits, with its exit code and output, and the skill then reads the outcome and hands off in the same session.

## Objective

Get every card in `current/kanban.md` implemented, one at a time, in Build order, by the loop script: failing test first, minimal code, refactor, all tests green, lint and format clean, Documentation updated; the loop checks each card itself and commits it on the scope branch. Check the preconditions, launch the loop in the background, and wait for it to exit. Then, if all cards are done, hand off to User Review. If a card failed, report it and wait for the user: show its handoff note, get the user's fix direction, unblock the card, and launch the loop again. Nothing else.

The loop and its runner (`scripts/run_claude.py`) already handle what needs no person: a usage limit is waited out, a run cut off without reporting is relaunched at most 2 times, a stale lock of a provably dead loop is cleared, and a card left In progress by a shutdown goes back to To do with its partial work kept. Every card that reaches this skill Blocked needs the user.

## Context

This skill runs in the user's session. The loop clears context between cards: each card is implemented by one fresh headless run (Sonnet), and that run's context is gone when the card is done. Derive everything from disk. Read these files, in this order:

1. `.state.md` — the current node, scope, and milestone.
2. `current/kanban.md` — the cards, their status, and their dependencies.
3. `current/prd.md` — the approved PRD. A card run reads only its own card's PRD section, never the whole PRD.
4. `scripts/run_agentic_loop.py` — the loop script this skill launches in the background.
5. `current/handoff-note.md` — only if it exists. A note on disk means a previous card run failed and that card has not succeeded since; it names the failed card and why. The loop script deletes the note when that card succeeds.

This skill reads only the files above. In the user's session it dispatches only `update-state` (at hand-off). The card runs dispatch `run-tests` and `write-documentation`, each only when its step says so; they never commit, because the loop makes the commits. It never dispatches another workflow skill.

## Process

### 1. State guard — run first, before any work

Read `.state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. The rules allow it at `Implement Cards`, and at `User Review` or `Verify Documentation` only while a card is Blocked: there it only resumes that Blocked critic fix card (step 3).
- The current git branch is not the scope branch. Derive the expected branch from Scope: the scope branch is named after the scope file.
- `current/kanban.md` is missing. There is no loop without a kanban. Tell the user to run create-kanban first.
- `current/prd.md` is missing. Tell the user to run the Planning Session first.
- The scope file or the milestone file is missing. Files on disk win.
- `scripts/run_agentic_loop.py` is missing. The loop cannot run without its script. Tell the user the script is missing from `scripts/`.

### 2. Read the outcome on disk and pick the behavior

At `Implement Cards`, read Last completed AFTER the guard passes. It must be `Kanban` (a first pass) or `User Review` (a feedback pass, after user-review returned cards to To do). Any other value: stop and report the inconsistency. At `User Review` or `Verify Documentation` (a Blocked critic fix card), Last completed is not checked.

Check the loop lock before anything else. Cards never run in parallel: the loop script takes `current/loop.lock` (holding its process ID) for its whole run and refuses to start while another loop holds it, or while a card run from a dead loop is still alive.

- `current/loop.lock` exists and is held by a running loop (`python scripts/check_lock.py` prints `running`). Stop. Do not launch, do not unblock, do not edit the kanban. Report the PID and the lock's start time.
- `check_lock.py` prints `stale`: a stale lock — a loop died without cleaning up (a shutdown, an update restart, a closed session). Do not delete it by hand. Launch the loop (step 4): it clears the lock on its own when it can prove the old loop and every run it started are dead, and refuses, with the reason, when it cannot.
- No lock: no loop is running.

Then pick the behavior from the kanban, in this order. The first match wins:

| Kanban | Meaning | Go to |
|---|---|---|
| Every card is Done | The loop finished | Step 5 |
| A card is Blocked | The loop stopped on a card that needs the user | Step 3 |
| A card is In progress | A loop stopped mid-card (a shutdown, a closed session); the loop recovers it on launch | Step 4 |
| An unblocked To do card exists | A first pass, or a feedback pass for the cards user-review returned to To do | Step 4 |

A failed card is handled whatever Last completed is (`Kanban` or `User Review`). None of these paths changes the state, except the hand-off in step 5. Current node stays `Implement Cards` and Last completed stays as it is while the loop runs, fails, and is retried.

### 3. Unblock the failed card

The failed card is the one card that is Blocked (failure-blocked). There is at most one: the loop stops at the first failure, and this skill does not launch while a card is Blocked. If more than one card is Blocked, stop and report them all — the kanban is inconsistent.

- Show the user `current/handoff-note.md`. It always names the card and the reason: the run writes it when it stops on its own terms, and the loop writes or extends it when the run could not (it reached the turn cap, stayed interrupted after the runner's retries, ran out of usage-limit waits, or failed the loop's own check). If the reason is `usage limit, retry as is`, nothing in the card failed: say so, and suggest the direction "retry as is" once the limit has reset.
- Ask the user for the fix direction, and wait for the answer. Do not unblock a card without one. If the user wants to stop instead, stop; the card stays as it is.
- Append the fix direction to the handoff note, under a `## Fix direction from the user` heading. If no note names the card (an interrupted run), write a short one from the template below, naming the card and the direction. The loop pastes the note into the card run's prompt, so the note is how the direction reaches the run.
- When the fix direction lets the card change an existing test, add that test to the card's Tests line. Then search that test's file for every helper the change touches, and add every other test that calls one of them: the loop blocks a card that changes a helper an unlisted test calls.
- Set the card's Status line in `current/kanban.md` to `To do`. Apart from the Tests line above, change nothing else in the kanban.
- Do not clear the handoff note. The loop deletes it when the card succeeds.
- Go to step 4. The loop picks this card first: every card before it in Build order is already Done, because the loop stopped at it.

### 4. Launch the loop in the background

1. Launch the chain with the Bash tool's background option (`run_in_background: true`), from the repo root:

   ```
   python scripts/run_chain.py
   ```

   At Implement Cards the chain runs the agentic loop (`scripts/run_agentic_loop.py`); when every card is Done it moves the state to User Review itself, runs the Post-Implementation critic loop with its fix cards, and stops at the User Review gate. A Blocked card stops it with `CHAIN_RESULT: intervention`.

2. Tell the user the loop is running in the background, that this session must stay open until it exits, and that the session will report when it does. Tell them a status window opens by itself and closes when it ends, and that a notification appears when it needs them or finishes. Then end the turn.

Never run the script in the foreground. Do not poll the script's output while it runs; the exit notification wakes the session. Do not run cards by hand. Do not start a second loop while one is running.

When the exit notification arrives, read the chain's last line (`CHAIN_RESULT: …`). `gate review` means every card is built and the critic loop is done: report it (step 5) and stop. Otherwise re-read `current/kanban.md` and apply step 2's table again: every card Done goes to step 5; a Blocked card goes to step 3 (show the note, ask for the fix direction). Exit 0 with cards not all Done, or exit 1 with no Blocked card, is an inconsistency: report the exit code, the script's last lines, and the card statuses, and stop.

If the session closed or the computer shut down before the loop exited, invoking this skill again resumes the work: step 2 sends an In progress card or a stale lock to step 4, and the loop recovers both from disk. A run a dead loop started may still be alive (killing a loop does not kill its `claude -p` child); the loop then refuses to start and names it. Report that and wait; do not retry until it has finished.

### 5. Hand off to User Review

Every card is Done. Before handing off, verify:

- No card is In progress or Blocked.
- `current/handoff-note.md` does not exist. If it does, a note was left behind: report it and stop.
- `git status` shows no uncommitted changes outside ignored files. If it does, a card run left work uncommitted: report the files and stop.

When the chain ran the loop, it already moved the state to User Review and ran the Post-Implementation critic loop; do not invoke `update-state` again. Only if the state still reads Implement Cards (the loop was run without the chain), invoke the `update-state` skill with the argument `User Review`. Then stop and report. The report lists every `- Found:` line in the kanban, with its card, so the user can bring each one to User Review. The user starts a fresh session (or runs `/clear`).

## Per-card process (followed by each fresh card run)

Each card is implemented by one fresh headless run (Sonnet). The run reads this skill and follows these steps for its one card, in order. The run's context is cleared when the card is done; the only things that survive are the files on disk (code, tests, Documentation, kanban, state, git log). The run never writes `.state.md`, never writes a Status line in the kanban, and never commits: the loop does all three, after it has checked the card itself. The run dispatches the utility skills (`run-tests`, `write-documentation`) with the Skill tool, which the loop script allows. The run is unattended: a hook blocks any change to `.local-docs/`, `.state.md`, `scripts/`, `.claude/`, or `CLAUDE.md`, and `--no-verify`.

### 1. Pick up the card

The card is named in the run's prompt (card ID, PRD section, Acceptance, Tests, Documentation to update, Code files). Read `current/kanban.md` and confirm the card is In progress (the loop set it) and its Depends on cards are Done. If not, stop and print NEEDS_INTERVENTION with the reason — do not implement it.

If a handoff note names this card (`current/handoff-note.md`), read it first. It says what a previous run tried and why it failed, and the user's fix direction. Follow the fix direction. Do not redo what it says was already tried.

If the prompt or the note says an earlier run of this card was cut off (a usage limit, a shutdown, a closed session), it may have left uncommitted work. Do not assume a clean working tree. Read `git status` and `git diff`. Keep what is correct and matches the card, and finish or rewrite the rest. Never discard it with `git checkout`, `git restore`, `git reset`, or `git stash`. TDD still holds for the leftover code: a test that passes because the earlier run already wrote the code goes through the break check (step 3).

If the card has `- Feedback` lines in the kanban (added by user-review), this is a feedback pass, and the Feedback items are work. The prompt lists them under "Feedback for this round". A green suite does not mean the card is done. Do not assume the card's Acceptance is still met either: a Major update can change a card's Acceptance and Tests after its Feedback lines were written. Check every Acceptance criterion against the code, and check that every test named in the card's Tests field exists. Build any criterion that is not met, and any missing test, test-first as on a first pass. The card is done only when every Acceptance criterion is met with its tests, and each Feedback item is applied or is marked `kanban only` (that item needs no code, test, or Documentation change). An item applied in an earlier round (the code already matches it) needs no change; check the code before deciding that, and say so in the commit body of the round's other work.

Only one card is In progress at a time (WIP limit 1). If another card is also In progress, stop and print NEEDS_INTERVENTION.

### 2. Read only the card's PRD section and the conventions

Read the Design details subsection the card names. Read only that section. Do not read the whole PRD. The Acceptance criteria in the card are the definition of done for this card. If the section has no acceptance criteria, stop and print NEEDS_INTERVENTION — the PRD needs more detail, not a workaround.

### 3. TDD — failing test first

Write the test(s) first, from the card's Tests field: one test per acceptance criterion (or per testable behavior), named `test_<behavior>_<condition>`, in `tests/` mirroring the source layout. Then dispatch `run-tests` for a targeted run of the card's test files only (never the full suite here) and confirm red: the test count is greater than zero and the new test fails the way expected. A run that reports zero tests is a setup failure, not a pass — stop and print NEEDS_INTERVENTION. Do not write the test and the implementation in the same step. Do not write code before the failing test is seen.

The break check — a test that is green before any code is written. The behavior already exists: a criterion the PRD marks `(no-change)`, or a behavior an earlier card (or an earlier, cut-off run of this card) already built. Do not stop for it. Prove the test can fail instead: temporarily break the code under test on purpose (for example, make it set the checked value to a wrong one), dispatch `run-tests` for a targeted run of that test's file and see that test fail the way expected, remove the break, and see it pass again with another targeted run. A test that passes the break check is kept, and the card continues; the behavior needs no new code. Say in the commit message body which code already provided the behavior (name the code, such as `BottomBar._place_group`, never a card), and that the break was seen. If the test cannot be made to fail, it proves nothing — stop and print NEEDS_INTERVENTION.

Exception — a behavior-preserving card. Only when all of the card's changes for this run are refactoring — every Feedback note item on the card for this round is marked `refactor (no behavior change)`, and nothing else on the card changed — is there no red step. If any item changes behavior (a tuning value, a fix, a changed Acceptance), the whole card follows normal TDD. The same holds when step 1's check finds an Acceptance criterion not met or a listed test missing: building it is not a refactor. For a pure refactor card: a change that keeps behavior the same cannot make a test fail first. Instead, dispatch `run-tests` to run the full suite and confirm it is green before changing anything, make the change, then continue at step 5. This is the one card shape with two full-suite runs: the existing tests are its only proof, so it needs them green before and after. The existing tests are the safety net; do not add a test that only restates them. If the change would alter any observable behavior, it is not a refactor: stop and print NEEDS_INTERVENTION.

### 4. Write minimal code, then refactor

Write the smallest code that makes the test pass, following the conventions file. Then dispatch `run-tests` for a targeted run of the card's test files and see green. When a test fails, find out why before changing anything: state the cause, then fix the code, not the test. A test this card wrote this round may be corrected when the cause shows the test was wrong. A test the card does not list in its Tests field is protected: never edit, delete, or weaken it, even in a file the card edits, and never change a helper method an unlisted test calls. If the cause shows a protected test is wrong, stop and print NEEDS_INTERVENTION, naming the test and the cause. The loop checks this from the diff, test function by test function. The same failure twice in a row is no progress: stop instead of trying a third time the same way. Then refactor, keeping them green (a targeted run again). Do not run the full suite here: it runs once per card, at step 7, after lint, the conventions review, and the Documentation, so that one run covers all of them. An attempt in the step 7 budget counts from the first red run after code is written, targeted or full. Search first when a change crosses files: list every use of a changed public method or signal, and change them all in the same commit.

If the card needs a system that does not exist in the PRD, or a change the PRD does not describe, stop and print NEEDS_INTERVENTION — that is invention or scope creep, not this card. Do not invent a system. Do not expand the scope. Do not add a card.

Create and change files with the Write and Edit tools, never with shell redirection (`cat > file`, `echo >>`, `sed -i`) or an inline script (`python -`, `Set-Content`). On Windows those can save non-ASCII characters (an em dash, an arrow) in the wrong encoding; the Write and Edit tools always save UTF-8. This applies to code, tests, Documentation, the System Map, and `current/kanban.md`.

Existing code in the files the card edits. Every file the card edits leaves the card meeting the coding conventions, including code the card did not write. Fix these, but only when the fix does not change behavior. The existing tests stay green and are the proof. Do not touch files the card does not otherwise edit.

A behavior problem in existing code (a bug, a missing guard, an edge case nobody decided) is not this card's to fix: fixing it changes behavior the PRD does not describe. Do not fix it and do not document it as intended. Record it on the card in `current/kanban.md` as a `- Found:` line (one line: the file, the function, what goes wrong, and an example), and continue the card. User Review decides what to do with it.

### 5. Lint, format, and conventions review — no test run

Run `python scripts/run_lint.py <files>` on the files the card changed. Fix every finding, then re-run until both are clean. Lint and format failures are fixed inside the 3-attempt budget of step 7: a fix cycle that chases a lint finding counts as an attempt. A commit is made only when the full suite is green, lint and format are clean, and the conventions review passes.

Then review the full content of every file the card changed, not only the diff, against the review checklist in the conventions file (the checks lint cannot do). Fix every miss. Do not run the tests here: step 7's full run checks these fixes. Do not skip an item because the code was there before the card: step 4's rule on existing code applies.

### 6. Documentation — no test run

If the card changed behaviour, dispatch `write-documentation` for the card's Documentation to update field (once per file named). If the card changed no behaviour, no Documentation churn. The Documentation is written before the full run so that a docs-sync test, where the project has one, checks it.

### 7. Run the full suite once — at most 3 fix attempts — then the commit plan

Dispatch `run-tests` to run the full suite. This is the card's one full run: it checks the code, the conventions fixes, and the Documentation together. If it is green, write the commit plan (below).

If it is red, find the cause first, then fix it, and go back through the steps the fix touches: change the code (or the test the card wrote, or the Documentation, whichever is wrong), see the card's tests green with a targeted run, re-run lint and format and re-check the conventions on the changed lines, update the Documentation if the fix changed documented behaviour, then run the full suite again. One such round is one fix attempt. This card run gets at most 3 fix attempts, and the same failure twice in a row ends them early. Then stop: write the handoff note (step 8) and print NEEDS_INTERVENTION. Do not try again. Never change a protected test (step 4) to make the suite pass, and never change the code to hide a failure.

An attempt counts from the first red run after code is written (step 4's targeted runs included). Writing the failing test in step 3 is not an attempt.

The commit plan. The run does not commit: it writes `current/commit-plan.json`, and the loop makes the commits after its own check (branch, protected paths, protected tests, lint and format, the full suite, the plan). The plan is the card's work sectioned into typed commits, in the order they are made:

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
- Conventions fixes to code the card did not write (step 4) go in their own `refactor(<system>)` commit, first, so the card's diff shows only the card's change.
- Every changed file in the working tree is in exactly one commit, and no commit names a file that did not change. Gitignored files (`current/`, `artifacts/`) are never in the plan. Paths use forward slashes, from the repository root.
- The `test()` → `feat()` → `docs()` chain above is a reference example, not a fixed chain.

Generated files. Some projects have files a tool writes beside a source file, which are committed with it. The conventions file says which, and how to make sure they exist before the plan is written. Never write one by hand.

Then print exactly one marker, on its own line: `CARD_DONE <card-id>`. Then stop. The loop checks the card, makes the commits (a commit hook may refuse one; it is never bypassed), marks the card Done, deletes `current/handoff-note.md` if it names this card, and starts the next card. A card that fails the loop's check is Blocked, with the reason in the handoff note.

Print `CARD_DONE` only when the working tree holds the card's work. On a resumed card (a handoff note names it) or a feedback pass, an earlier card or round may already have done all of it: every Feedback item is `kanban only` or already applied, every Acceptance criterion is met, and every test on the Tests line exists and passes in a targeted run. Then there is nothing to commit: leave the working tree clean, write no commit plan, say in the final message which commits or code already provide each item, and print exactly one marker, on its own line: `CARD_ALREADY_DONE <card-id>`. The loop checks that claim (clean tree, no plan, full suite green) and closes the card Done with no commit. On a first pass with nothing to build, or when unsure whether the existing work meets the card, do not print it: write the handoff note (step 8) and print `NEEDS_INTERVENTION`.

### 8. Failure — handoff note, wait

When a card run stops for a failure (3 failed fix attempts, the same failure twice, invention, scope creep, docs drift, a protected test it believes is wrong, a setup failure), it does two things before exiting:

1. Write `current/handoff-note.md` from the template below. The note must say WHY the card failed, not just that it failed: what was attempted each time, what failed each time (test names and the error output), what was already tried (so the next run does not redo it), what the run suspects the cause is, and what is needed from the user. A note that only says the card failed is not a handoff note.
2. Print exactly one marker, on its own line: `NEEDS_INTERVENTION`. Then stop. Do not change the card's Status line: the loop marks it Blocked. Leave the changed files uncommitted in the working tree, and name them in the note, so the next run can see them.

## Rules

- One card at a time, in Build order. WIP limit 1. Only one card is In progress at a time. Never two loops: the script's `current/loop.lock` and its orphaned-run check enforce it. This skill never deletes a lock; the loop clears a stale one itself, only when its loop is provably dead.
- One fresh Sonnet session per card. Context clears between cards. The loop script runs the sessions; the user does not start a fresh session per card manually.
- This skill launches the loop script in the background (`run_in_background`) and never in the foreground — a foreground Bash call is killed after at most 10 minutes. The loop keeps the computer awake while it runs. The session stays open until the loop exits; the exit notification is the hand-back.
- A failed card unblocks only when the user gives a fix direction. This skill then records it in the handoff note and sets the card to To do; the loop never picks a Blocked card.
- Interrupted runs and usage limits are the runner's (`scripts/run_claude.py`): it waits out a usage limit and relaunches a run that ended without reporting, at most 2 times in a row. A run that reaches the 100-turn cap is stuck and is never relaunched. When the runner's retries are spent, the card is Blocked like any failure.
- TDD is a hard rule. No test, no commit — except the test-setup commit itself, which is already done, and a behavior-preserving `refactor (no behavior change)` card, which proves green before and after instead.
- At most 3 fix attempts per card run, and the same failure twice in a row ends them early. Then stop, write the handoff note, print NEEDS_INTERVENTION, and wait for the user. The loop marks the card Blocked.
- A failure is understood before it is fixed. A test the card does not list is protected: never edited to make code pass.
- A failure is reported with its reason. A handoff note that only says the card failed is not a handoff note.
- The loop, not the run, makes the commits, from the run's commit plan, after its own check. A commit a hook refuses is a user intervention, never retried. Never use `--no-verify`.
- Never push, merge, or commit to main from this skill. Code commits go on the scope branch. Pushing and merging need explicit approval in the session.
- Never invent a system, expand the scope, or add a card. A card with no PRD section is scope expansion.
- The kanban and PRD are uncommitted working files. The state file is gitignored. A card commit includes code, tests, and Documentation — nothing else. A generated file goes in the same commit as its source.
- The playtest checklist for a card is verified by the user at User Review, not by the loop. The loop cannot play the game. A card is Done when its tests are green, lint and format are clean, its Documentation is updated, and its work is committed. If the user's playtest finds a problem, it returns as feedback through user-review.
- This skill is self-contained. It inlines the rules it needs and references only committed files: `current/kanban.md`, `current/prd.md`, `scripts/run_agentic_loop.py`, `scripts/run_claude.py`, `.state.md`, and the `run-tests`, `write-documentation`, and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

When the loop is launched (step 4), report exactly this:

```
Preconditions: passed
Cards: <done> done, <to do> to do
Unblocked: <card-id, set to To do | none>
Loop: running in the background
Next: keep this session open; I report when the loop exits.
```

At hand-off (step 5), report exactly this:

```
Cards: <count> done
Loop: exited 0
State: User Review, last completed Implement Cards
Next: the user starts a fresh session (or runs `/clear`) for User Review.
```

When the loop stopped for user intervention, report instead: the loop's exit code, the card, the handoff note's contents (what failed and why, what was tried, what is needed), and ask for the fix direction (step 3). Report only. The report itself does no work.

If the skill stopped at the guard, report instead: what the current state is, which check failed, and what to invoke instead.

## Edges

| Scenario | Action |
|---|---|
| `.state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the scope branch | Stop. Cards are implemented on the scope branch |
| `current/kanban.md` missing | Stop, tell the user to run create-kanban first |
| `current/prd.md` missing | Stop, tell the user to run the Planning Session first |
| `scripts/run_agentic_loop.py` missing | Stop, tell the user the loop script is missing from `scripts/` |
| Loop exits, all cards Done | Verify no handoff note and no uncommitted changes, then update-state to User Review |
| Loop exits, a card Blocked (`usage limit, retry as is`) | The runner's usage-limit waits are spent. Nothing in the card failed: show the note, suggest "retry as is" once the limit has reset (step 3) |
| Loop exits, a card Blocked (`reached the turn cap`, `ended without reporting`, `failed the loop's check`, `a commit failed`) | The loop wrote the reason in the handoff note. Show it and ask for the fix direction (step 3) |
| Loop exits, a card Blocked by its own NEEDS_INTERVENTION and handoff note | A real failure. Report the exit code, show the handoff note, ask for the fix direction |
| Card run starts with uncommitted work from a cut-off run | Review and keep or finish it. Never discard it. A test already green goes through the break check |
| Loop exit code and kanban disagree | Report the exit code, the script's last lines, and the card statuses, and stop |
| Invoked, all cards already Done (the loop finished in a session that closed) | Same as loop exits, all cards Done |
| Invoked, a card Blocked | Show the handoff note, ask for the fix direction |
| Fix direction given | Append it to the handoff note; if it lets the card change a test, list that test and every test sharing a helper it touches; set the card To do, launch the loop |
| User gives no fix direction, or wants to stop | Stop. The card stays Blocked |
| More than one card Blocked or In progress | Stop, report them all — the kanban is inconsistent |
| Invoked, `current/loop.lock` held by a running process | A loop is running. Stop — do not launch, unblock, or edit the kanban |
| Invoked, `current/loop.lock` stale (its process is gone) | Launch the loop: it clears the lock when the old loop is provably dead, and refuses with the reason when not |
| Invoked, a card In progress, no live loop | A loop stopped mid-card (a shutdown, a closed session). Launch the loop: it sets the card back to To do and names the partial work in the handoff note |
| Launch refused: a card run is still running | An orphaned card run from a dead loop. Report it and wait for it to finish; never start a second loop beside it |
| Asked to run the loop in the foreground | Do not. A foreground call is killed after 10 minutes — background only |
| Card run prints no marker | The runner relaunches it, at most 2 times in a row; then the loop blocks the card (`ended without reporting`) |
| Card run reaches the turn cap | Stuck, not interrupted: never relaunched; the loop blocks the card (`reached the turn cap`) |
| Card run prints `CARD_DONE` but the loop's check fails | The loop blocks the card (`failed the loop's check`) and writes what it found in the handoff note |
| Feedback pass, suite green | Not done. Check every Acceptance criterion and every listed test (a Major update may have changed them) and build what is missing, test-first; the card is done when the Acceptance is met and each Feedback item is applied or `kanban only` |
| Resumed or feedback card, all its work already done by an earlier card or round | Clean tree, no plan, `CARD_ALREADY_DONE <card-id>`; the loop checks the full suite and closes it Done with no commit |
| First pass with nothing to build | Handoff note, `NEEDS_INTERVENTION`: the card may not belong in the kanban |
| 3rd fix attempt fails, or the same failure twice | Handoff note, NEEDS_INTERVENTION, wait for the user; the loop marks the card Blocked |
| A protected test seems wrong | Never edit it. Handoff note naming the test and the cause, NEEDS_INTERVENTION |
| A commit from the plan fails (a hook refused it) | The loop blocks the card (`a commit failed`); never retried, never `--no-verify` |
| All of the card's changes are `refactor (no behavior change)` items | No red step: full suite green before and after the change |
| A card mixes a refactor item with any behavior change | Normal TDD for the whole card |
| Card needs a system not in the PRD | NEEDS_INTERVENTION — invention, not this card |
| Card's PRD section has no acceptance criteria | NEEDS_INTERVENTION — the PRD needs more detail |
| Test is green before the code | The behavior already exists (`(no-change)`, or an earlier card built it). Break check: break the code on purpose, see it fail, remove the break, see it pass; keep the test, say so in the commit message body, continue |
| A test cannot be made to fail by the break check | NEEDS_INTERVENTION — the test proves nothing |
| Zero tests ran | NEEDS_INTERVENTION — setup failure, not a pass |
| Another card is In progress | NEEDS_INTERVENTION — WIP limit 1 |

## Template — handoff note (current/handoff-note.md)

```markdown
# Handoff note — card-__-__

Card: card-__-__ — [Goal]
Status: Blocked (failure-blocked) — [reason in one line]
PRD section: [Section name](prd.md#section-anchor)

## What failed, and why

[The failure, in observable terms: which test failed, what the error was.
Not just "the card failed".]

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

[Added by implement-cards when the user gives the fix direction to unblock this card. The direction, in the user's words.]

## Stopped by the loop: [reason]

[Added by the loop when the run could not report on its own: the turn cap, an interrupted run, the loop's own check, a failed commit. What the loop found, the uncommitted changes, and the run's last output.]
```

## Template — card-run prompt (built by the loop script)

The loop script builds one prompt per card run. The prompt names the card and tells the run to read this skill and follow its Per-card process for that card, then print exactly one marker. The prompt is:

```
Read .claude/skills/implement-cards/SKILL.md and follow its Per-card process for one card.

Card: <card-id> — <Goal>
PRD section: <Section name> (current/prd.md#section-anchor)
Acceptance: <acceptance criteria for this card>
Tests: <test names>
Documentation to update: <docs/documentation/[system].md, or new file>
Code files: <expected files>
Conventions: <the conventions file workflow.json names>

[Only when the card has - Feedback lines:]
Feedback for this round (this is work; do not assume the Acceptance above is met — a Major update may have changed it, so check each criterion and each listed test against the code and build what is missing, test-first):
- Feedback (<n>): <item>
- Feedback (<n>): <item>

[Handoff note for this card, if current/handoff-note.md names it — paste the note.]

Work the card. Do not commit and do not change any Status line: write current/commit-plan.json as the skill describes, and the loop checks the card and makes the commits.
When the card is done, print exactly one marker on its own line: CARD_DONE <card-id>.
If an earlier card or round already did all of this card's work, so there is nothing to commit, print exactly one marker on its own line: CARD_ALREADY_DONE <card-id>.
If it cannot be done, write current/handoff-note.md as the skill describes and print exactly one marker on its own line: NEEDS_INTERVENTION.
```

The script fills the placeholders from `current/kanban.md` and `current/prd.md`. The prompt loads only this card's PRD section, never the whole PRD. The Feedback block copies every `- Feedback` line of the card, as written; the script leaves the block out when the card has none.
