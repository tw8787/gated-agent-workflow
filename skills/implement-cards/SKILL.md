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
  - Bash(powershell -ExecutionPolicy Bypass -File scripts/run-agentic-loop.ps1*)
  - Bash(powershell -ExecutionPolicy Bypass -File scripts/run-chain.ps1*)
  - Bash(powershell -NoProfile -Command Get-Process *)
---

# implement-cards

## Trigger

The user invokes `/implement-cards`. It takes no argument. Only the user invokes this skill.

This skill launches the loop script in the background and waits for it to exit. It never runs the script in the foreground: a foreground Bash call is killed after at most 10 minutes, and the loop runs far longer. The loop keeps the computer awake while it runs, and Windows releases that when it exits; there is no separate keep-awake step. The session must stay open until the loop exits; Claude Code notifies the session when the background script exits, with its exit code and output, and the skill then reads the outcome and hands off in the same session.

## Objective

Get every card in `current/kanban.md` implemented, one at a time, in Build order, by the loop script: failing test first, minimal code, refactor, all tests green, lint and format clean, Documentation updated; the loop checks each card itself and commits it on the scope branch. Check the preconditions, launch the loop in the background, and wait for it to exit. Then, if all cards are done, hand off to User Review. If a card failed, report it and wait for the user: show its handoff note, get the user's fix direction, unblock the card, and launch the loop again. Nothing else.

The loop and its runner (`scripts/run-claude.ps1`) already handle what needs no person: a usage limit is waited out, a run cut off without reporting is relaunched at most 2 times, a stale lock of a provably dead loop is cleared, and a card left In progress by a shutdown goes back to To do with its partial work kept. Every card that reaches this skill Blocked needs the user.

## Context

This skill runs in the user's session. The loop clears context between cards: each card is implemented by one fresh headless run (Sonnet), and that run's context is gone when the card is done. Derive everything from disk. Read these files, in this order:

1. `.state.md` — the current node, scope, and milestone.
2. `current/kanban.md` — the cards, their status, and their dependencies.
3. `current/prd.md` — the approved PRD. A card run reads only its own card's PRD section, never the whole PRD.
4. `scripts/run-agentic-loop.ps1` — the loop script this skill launches in the background.
5. `current/handoff-note.md` — only if it exists. A note on disk means a previous card run failed and that card has not succeeded since; it names the failed card and why. The loop script deletes the note when that card succeeds.

This skill reads only the files above. In the user's session it dispatches only `update-state` (at hand-off). The card runs dispatch `test-godot` and `write-documentation`, each only when its step says so; they never commit, because the loop makes the commits. It never dispatches another workflow skill.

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
- `scripts/run-agentic-loop.ps1` is missing. The loop cannot run without its script. Tell the user the script is missing from `scripts/`.

### 2. Read the outcome on disk and pick the behavior

At `Implement Cards`, read Last completed AFTER the guard passes. It must be `Kanban` (a first pass) or `User Review` (a feedback pass, after user-review returned cards to To do). Any other value: stop and report the inconsistency. At `User Review` or `Verify Documentation` (a Blocked critic fix card), Last completed is not checked.

Check the loop lock before anything else. Cards never run in parallel: the loop script takes `current/loop.lock` (holding its process ID) for its whole run and refuses to start while another loop holds it, or while a card run from a dead loop is still alive.

- `current/loop.lock` exists and its `pid=` names a running PowerShell process (`powershell -NoProfile -Command Get-Process -Id <pid>`): a loop is running. Stop. Do not launch, do not unblock, do not edit the kanban. Report the PID and the lock's start time.
- `current/loop.lock` exists but its process is not running: a stale lock — a loop died without cleaning up (a shutdown, an update restart, a closed session). Do not delete it by hand. Launch the loop (step 4): it clears the lock on its own when it can prove the old loop and every run it started are dead, and refuses, with the reason, when it cannot.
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
   powershell -ExecutionPolicy Bypass -File scripts/run-chain.ps1
   ```

   At Implement Cards the chain runs the agentic loop (`scripts/run-agentic-loop.ps1`); when every card is Done it moves the state to User Review itself, runs the Post-Implementation critic loop with its fix cards, and stops at the User Review gate. A Blocked card stops it with `CHAIN_RESULT: intervention`.

2. Tell the user the loop is running in the background, that this session must stay open until it exits, and that the session will report when it does. Tell them a status window opens by itself and closes when it ends, and that a Windows notification appears when it needs them or finishes. Then end the turn.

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

Each card is implemented by one fresh headless run (Sonnet). The run reads this skill and follows these steps for its one card, in order. The run's context is cleared when the card is done; the only things that survive are the files on disk (code, tests, Documentation, kanban, state, git log). The run never writes `.state.md`, never writes a Status line in the kanban, and never commits: the loop does all three, after it has checked the card itself. The run dispatches the utility skills (`test-godot`, `write-documentation`) with the Skill tool, which the loop script allows. The run is unattended: a hook blocks any change to `.local-docs/`, `.state.md`, `scripts/`, `.claude/`, or `CLAUDE.md`, and `--no-verify`.

### 1. Pick up the card

The card is named in the run's prompt (card ID, PRD section, Acceptance, Tests, Documentation to update, Code files). Read `current/kanban.md` and confirm the card is In progress (the loop set it) and its Depends on cards are Done. If not, stop and print NEEDS_INTERVENTION with the reason — do not implement it.

If a handoff note names this card (`current/handoff-note.md`), read it first. It says what a previous run tried and why it failed, and the user's fix direction. Follow the fix direction. Do not redo what it says was already tried.

If the prompt or the note says an earlier run of this card was cut off (a usage limit, a shutdown, a closed session), it may have left uncommitted work. Do not assume a clean working tree. Read `git status` and `git diff`. Keep what is correct and matches the card, and finish or rewrite the rest. Never discard it with `git checkout`, `git restore`, `git reset`, or `git stash`. TDD still holds for the leftover code: a test that passes because the earlier run already wrote the code goes through the break check (step 3).

If the card has `- Feedback` lines in the kanban (added by user-review), this is a feedback pass, and the Feedback items are work. The prompt lists them under "Feedback for this round". A green suite does not mean the card is done. Do not assume the card's Acceptance is still met either: a Major update can change a card's Acceptance and Tests after its Feedback lines were written. Check every Acceptance criterion against the code, and check that every test named in the card's Tests field exists. Build any criterion that is not met, and any missing test, test-first as on a first pass. The card is done only when every Acceptance criterion is met with its tests, and each Feedback item is applied or is marked `kanban only` (that item needs no code, test, or Documentation change). An item applied in an earlier round (the code already matches it) needs no change; check the code before deciding that, and say so in the commit body of the round's other work.

Only one card is In progress at a time (WIP limit 1). If another card is also In progress, stop and print NEEDS_INTERVENTION.

### 2. Read only the card's PRD section

Read the Design details subsection the card names. Read only that section. Do not read the whole PRD. The Acceptance criteria in the card are the definition of done for this card. If the section has no acceptance criteria, stop and print NEEDS_INTERVENTION — the PRD needs more detail, not a workaround.

### 3. TDD — failing test first

Write the test(s) first, from the card's Tests field: one test per acceptance criterion (or per testable behavior), named `test_<behavior>_<condition>`, in `tests/` mirroring the source layout. Then dispatch `test-godot` for a targeted run of the card's test files only (never the full suite here) and confirm red: the test count is greater than zero and the new test fails the way expected. A run that reports zero tests is a setup failure, not a pass — stop and print NEEDS_INTERVENTION. Do not write the test and the implementation in the same step. Do not write code before the failing test is seen.

The break check — a test that is green before any code is written. The behavior already exists: a criterion the PRD marks `(no-change)`, or a behavior an earlier card (or an earlier, cut-off run of this card) already built. Do not stop for it. Prove the test can fail instead: temporarily break the code under test on purpose (for example, make it set the checked value to a wrong one), dispatch `test-godot` for a targeted run of that test's file and see that test fail the way expected, remove the break, and see it pass again with another targeted run. A test that passes the break check is kept, and the card continues; the behavior needs no new code. Say in the commit message body which code already provided the behavior (name the code, such as `BottomBar._place_group`, never a card), and that the break was seen. If the test cannot be made to fail, it proves nothing — stop and print NEEDS_INTERVENTION.

Exception — a behavior-preserving card. Only when all of the card's changes for this run are refactoring — every Feedback note item on the card for this round is marked `refactor (no behavior change)`, and nothing else on the card changed — is there no red step. If any item changes behavior (a tuning value, a fix, a changed Acceptance), the whole card follows normal TDD. The same holds when step 1's check finds an Acceptance criterion not met or a listed test missing: building it is not a refactor. For a pure refactor card: a change that keeps behavior the same cannot make a test fail first. Instead, dispatch `test-godot` to run the full suite and confirm it is green before changing anything, make the change, then continue at step 5. This is the one card shape with two full-suite runs: the existing tests are its only proof, so it needs them green before and after. The existing tests are the safety net; do not add a test that only restates them. If the change would alter any observable behavior, it is not a refactor: stop and print NEEDS_INTERVENTION.

### 4. Write minimal code, then refactor

Write the smallest code that makes the test pass, following the coding conventions below. Then dispatch `test-godot` for a targeted run of the card's test files and see green. When a test fails, find out why before changing anything: state the cause, then fix the code, not the test. A test this card wrote this round may be corrected when the cause shows the test was wrong. A test the card does not list in its Tests field is protected: never edit, delete, or weaken it, even in a file the card edits, and never change a helper method an unlisted test calls. If the cause shows a protected test is wrong, stop and print NEEDS_INTERVENTION, naming the test and the cause. The loop checks this from the diff, test function by test function. The same failure twice in a row is no progress: stop instead of trying a third time the same way. Then refactor, keeping them green (a targeted run again). Do not run the full suite here: it runs once per card, at step 7, after lint, the conventions review, and the Documentation, so that one run covers all of them. An attempt in the step 7 budget counts from the first red run after code is written, targeted or full. Search first when a change crosses files: list every use of a changed public method or signal, and change them all in the same commit.

If the card needs a system that does not exist in the PRD, or a change the PRD does not describe, stop and print NEEDS_INTERVENTION — that is invention or scope creep, not this card. Do not invent a system. Do not expand the scope. Do not add a card.

Create and change files with the Write and Edit tools, never with shell redirection (`cat > file`, `echo >>`, `sed -i`) or an inline script (`python -`, PowerShell `Set-Content`). On Windows those can save non-ASCII characters (an em dash, an arrow) in the wrong encoding; the Write and Edit tools always save UTF-8. This applies to code, tests, Documentation, the System Map, and `current/kanban.md`.

Existing code in the files the card edits. Every file the card edits leaves the card meeting the coding conventions, including code the card did not write: a missing class or public-function `##` doc comment, a bare magic number, a missing `PLACEHOLDER` marker, code order, typing. Fix these, but only when the fix does not change behavior. The existing tests stay green and are the proof. Do not touch files the card does not otherwise edit.

A behavior problem in existing code (a bug, a missing guard, an edge case nobody decided) is not this card's to fix: fixing it changes behavior the PRD does not describe. Do not fix it and do not document it as intended. Record it on the card in `current/kanban.md` as a `- Found:` line (one line: the file, the function, what goes wrong, and an example), and continue the card. User Review decides what to do with it.

### 5. Lint, format, and conventions review — no test run

Run `gdformat --check` and `gdlint` on the files the card changed. Fix every finding, then re-run until both are clean. Lint and format failures are fixed inside the 3-attempt budget of step 7: a fix cycle that chases a lint finding counts as an attempt. A commit is made only when the full suite is green, lint and format are clean, and the conventions review below passes.

Then review the full content of every file the card changed, not only the diff, against the conventions review checklist below (the checks lint cannot do). Fix every miss. Do not run the tests here: step 7's full run checks these fixes. Do not skip an item because the code was there before the card: step 4's rule on existing code applies.

Conventions review checklist:

- [ ] Every class has a `##` doc comment: summary line, blank `##` line, then what it is for, how other code uses it, and where it fits (its system, what it depends on, what depends on it).
- [ ] Every public function has a `##` doc comment that says more than its name.
- [ ] No magic numbers in logic or in default arguments, except 0, 1, and -1 where their meaning is obvious. A provisional value is a named constant marked `# PLACEHOLDER:` with what decides the final value.
- [ ] Code order: class_name, extends, doc comment, signals, enums, constants, exports, variables, onready variables, `_init`, virtual methods, public methods, private methods. Public before private.
- [ ] Every member variable, parameter, and return value is typed.
- [ ] Names use the canonical vocabulary (projectile, ability, hp, character, role, monster) and the naming table; private members have one `_` prefix.
- [ ] `#` comments explain why, not what. No commented-out code. No comment contradicts the code. `TODO` uses the `# TODO(scope-nn):` form when the work belongs to a scope.
- [ ] Guard clauses keep the main path at the top level; nesting is three levels or fewer; functions over about 40 lines were considered for splitting.
- [ ] `assert` only for internal invariants. No debug `print()`. Failures use `push_error` / `push_warning` or a return value.
- [ ] Setters and getters only where setting or getting needs extra work.
- [ ] No method, signal, or property is called that does not exist in the codebase or the engine.
- [ ] Tests: named `test_<behavior>_<condition>`, one behavior per test, arrange / act / assert, independent of each other, through the public API. Expected values that come from a placeholder constant use the constant, not the bare number.

### 6. Documentation — no test run

If the card changed behaviour, dispatch `write-documentation` for the card's Documentation to update field (once per file named). If the card changed no behaviour, no Documentation churn. The Documentation is written before the full run so that the run's docs-sync test (`tests/test_docs_sync.gd`) checks it.

### 7. Run the full suite once — at most 3 fix attempts — then the commit plan

Dispatch `test-godot` to run the full suite. This is the card's one full run: it checks the code, the conventions fixes, and the Documentation together. If it is green, write the commit plan (below).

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

`.uid` files. Godot gives every script and shader a `.uid` sidecar file (`foo.gd` → `foo.gd.uid`), and other files refer to it, so it is committed with its file. The test run does not always create it (it missed a `.gdshader` and a script loaded only by a `.tscn`). Before writing the plan: if the card created any `.gd` or `.gdshader` file, run `tools/godot/Godot_console.exe --headless --import` to make Godot scan the project, then run `git status --short` and check that every file the card created has its `.uid` next to it. Put each `.uid` in the same commit as its file. If a `.uid` is still missing after the scan, record it on the card as a `- Found:` line and continue. Never write a `.uid` file by hand. If the scan creates a `.uid` for a file the card did not create, delete that new `.uid` file (the card did not make it) and record it as a `- Found:` line.

Then print exactly one marker, on its own line: `CARD_DONE <card-id>`. Then stop. The loop checks the card, makes the commits (a commit hook may refuse one; it is never bypassed), marks the card Done, deletes `current/handoff-note.md` if it names this card, and starts the next card. A card that fails the loop's check is Blocked, with the reason in the handoff note.

Print `CARD_DONE` only when the working tree holds the card's work. On a resumed card (a handoff note names it) or a feedback pass, an earlier card or round may already have done all of it: every Feedback item is `kanban only` or already applied, every Acceptance criterion is met, and every test on the Tests line exists and passes in a targeted run. Then there is nothing to commit: leave the working tree clean, write no commit plan, say in the final message which commits or code already provide each item, and print exactly one marker, on its own line: `CARD_ALREADY_DONE <card-id>`. The loop checks that claim (clean tree, no plan, full suite green) and closes the card Done with no commit. On a first pass with nothing to build, or when unsure whether the existing work meets the card, do not print it: write the handoff note (step 8) and print `NEEDS_INTERVENTION`.

### 8. Failure — handoff note, wait

When a card run stops for a failure (3 failed fix attempts, the same failure twice, invention, scope creep, docs drift, a protected test it believes is wrong, a setup failure), it does two things before exiting:

1. Write `current/handoff-note.md` from the template below. The note must say WHY the card failed, not just that it failed: what was attempted each time, what failed each time (test names and the error output), what was already tried (so the next run does not redo it), what the run suspects the cause is, and what is needed from the user. A note that only says the card failed is not a handoff note.
2. Print exactly one marker, on its own line: `NEEDS_INTERVENTION`. Then stop. Do not change the card's Status line: the loop marks it Blocked. Leave the changed files uncommitted in the working tree, and name them in the note, so the next run can see them.

## Coding conventions (inlined)

These are the project's coding conventions, inlined here so a fresh card run can follow them without any other document. They are the only copy of these rules in a skill.

### Formatting

- Tabs for indentation, never spaces. LF line endings, UTF-8 without a byte order mark. One line feed at the end of every file.
- Lines under 100 characters, aiming for under 80. 100 is the hard limit.
- Two blank lines around functions and class definitions. One blank line inside a function, between logical sections.
- One statement per line, except the ternary operator. No semicolons.
- Two indent levels for continuation lines. Arrays, dictionaries, and enums are the exception: one indent level for their continuation lines.
- Trailing comma on the last line in multi-line arrays, dictionaries, and enums. No trailing comma in single-line lists.
- Double quotes for strings; single quotes only to avoid escapes. Format strings with `%`, never by concatenating pieces with `+`.

### Naming

| Item | Convention | Example |
| File names | snake_case | `yaml_parser.gd` |
| Class names | PascalCase | `class_name YAMLParser` |
| Node names | PascalCase | `Camera3D`, `Player` |
| Functions, variables | snake_case | `func load_level():`, `var particle_effect` |
| Signals | past-tense snake_case | `signal door_opened` |
| Constants | CONSTANT_CASE | `const MAX_SPEED = 200` |
| Enum names | PascalCase, singular | `enum Element` |
| Enum members | CONSTANT_CASE, one per line | `EARTH,` |

- One underscore prefix (`_`) marks private functions, variables, and virtual methods to override. Never a double underscore.
- Single-character names only for counters or iterators (`i`, `j`, `k` in a loop). Everywhere else, names are descriptive; do not abbreviate by deleting letters (`calculate_damage`, not `calc_dmg`).
- An unused function parameter is prefixed with `_` (`_body`).

### Canonical vocabulary

| Use | Do not use |
| projectile | bullet (except the genre name bullet-hell) |
| ability | skill |
| hp | health |
| character | unit (a character is a player playable character only; an enemy is a monster or a boss) |
| role | job |
| monster | trash, minion |
| party | squad, team (for the four active characters) |
| run | dungeon run (use `run` for a single attempt) |

A name that uses the wrong word is a wrong name, even if the code works. Rename it in the same commit as the code that introduces it, not in a later cleanup.

### Code order

Every script, in this order: `@tool`, `@icon`, `@static_unload`; `class_name`; `extends`; `##` doc comment; signals; enums; constants; static variables; `@export` variables; remaining regular variables; `@onready` variables; `_static_init()`; remaining static methods; overridden built-in virtual methods (`_init()`, `_enter_tree()`, `_ready()`, `_process()`, `_physics_process()`, then remaining virtual methods); overridden custom methods; remaining methods; inner classes. Within methods and variables, public first, then private. `preload()` calls are constants: they sit in the constants section, with `res://` paths.

### Static typing

- Type every member variable, every function parameter, and every function return value. Use `-> void` for functions that return nothing.
- Locals: prefer `:=` when the type is written on the same line (`var direction := Vector3(1, 2, 3)`); write the type explicitly when it is ambiguous (`var hp: int = 0`, not `var hp := 0`). Do not write a redundant type hint (`var direction: Vector3 = Vector3(1, 2, 3)`).
- A `get_node()` result gets an explicit type (`@onready var hp_bar: ProgressBar = get_node("UI/LifeBar")`).
- When a value can be `null`, the type must say so, and the doc comment says what the `null` case means.

### Warnings and checks

- Treat script warnings as errors. A file that produces a warning is not ready to commit.
- Do not suppress a warning with `@warning_ignore` unless the warning is wrong for that specific line, and then only with a comment on the same line explaining why.

### Signals

- Declare signals at the top of the file, after the doc comment and before enums. Name them in the past tense, snake_case. Type signal parameters.
- Connect signals in code, in `_ready()`, not in the editor. Name handlers `_on_<signal_name>`. Emit with `.emit()`. Do not call another object's method when a signal is the right tool.

### Comments and documentation

- A `##` doc comment for every class (summary line, then a blank `##` line, then what it is for, how it works, how other code uses it, and where it fits: which system it belongs to, what it depends on, what depends on it) and for every public function (one summary line, then parameters and return value if either needs explaining). A private function gets a doc comment when its purpose is not obvious from its name. Do not write a doc comment that restates the function name.
- `#` comments explain the why, not the what. Reference the locked decision or the scope where a constraint comes from.
- `TODO` comments: `# TODO(scope-nn):` when the work belongs to a scope, otherwise `# TODO:`, with a specific date or event for future-dated items.
- `PLACEHOLDER` marks a provisional number, shape, or colour, with what would decide the final value. It carries no scope number.
- Delete commented-out code. Do not write a comment that contradicts the code. Do not put placeholder text in a comment that describes behavior the code does not have.

### Functions

- Small and focused. A function over about 40 lines is considered for splitting. One function, one responsibility; name it with a verb phrase (`take_damage`, `switch_character`, `spawn_projectile`).
- Return early for invalid or edge cases (guard clauses). Keep the main path at the top level.
- At most four parameters; beyond that, group them in a Dictionary, an Array, or a small data class.
- Do not mutate a parameter that has a default value. Do not use a parameter only to pass it straight through to another function.
- A function returns a value or returns `void`, consistently. A function that can fail returns a `bool`, a result value, or `null`, and its doc comment says what the failure means.
- A function named `get_*`, `is_*`, `has_*`, or `calculate_*` reads game state and does not modify it.
- Lambdas are for short callbacks (a signal connection, a sort comparison, a one-line transformation). A lambda longer than a few lines is a named function.
- Do not call a method, signal, or property that does not exist in the codebase or the engine. Check first. If it cannot be found, say so instead of inventing a plausible name.

### Control flow and expressions

- `match` when dispatching on a single value with three or more branches. Ternary only when the whole expression fits on one line; never nest a ternary inside another.
- Do not nest more than three levels deep. A fourth level means a guard clause, an early return, or an extracted helper.
- `for` over `while` for a known collection. Name the loop variable after what it holds, not its index, unless the index is what matters.
- Use the built-in helpers: `clamp`, `min`, `max`, `lerp`, `move_toward`, `is_equal_approx`.
- Prefer `is` checks and typed values over string comparisons for dispatch. Do not compare `node.name` or a string tag to decide what something is.
- Do not compare a boolean to `true` or `false`. Check emptiness with `is_empty()`, not `size() == 0`. Check null with `== null`; do not write `if not target:` when null is meant.
- Prefer `await` and `call_deferred` over manual threads. A thread must not touch nodes directly.
- Randomness goes through a named function or a seeded `RandomNumberGenerator` owned by the object. Never a bare `randf()` / `randi()` in gameplay logic a test must reproduce.

### Errors, asserts, and failure handling

- `assert` is for internal invariants only. Never use it to validate a public function's arguments.
- `push_error` for a condition that should never happen in a shipped game and that the game can survive; `push_warning` for a condition that is suspicious but recoverable. Never `print()` for errors. Remove debug `print()` calls before committing.
- A public function that can fail returns a `bool`, a result value, or `null`, and its doc comment says what the failure means. The caller checks the return. Do not silently do nothing on a failure path.
- Do not ignore a return value that reports an error without a comment saying why.
- Guard runtime lookups: `get_node()` with a path built at runtime, or `load()` with a path determined at runtime — check the result for null immediately, `push_error`, and take the fallback path or return early. `preload()` with a bad path fails at parse time, so there is nothing to guard there.
- Never swallow a failure to make a test pass. If a test fails because the code reports an error, the code or the test is wrong; hiding the error is not a fix.

### Scenes, nodes, and resources

- One script per node type. The script file name matches the class in snake_case; the scene file name matches the root node in snake_case.
- File layout (pinned):

```
res://
  characters/     # playable characters: scene + script + assets together
  monsters/       # monsters and bosses
  projectiles/
  rooms/          # dungeon rooms, hub, vault
  ui/
  systems/        # shared systems, autoloads, the one constants file
  gear/           # weapons, sets, fragments, stash, drop tables
  tests/          # GUT tests, mirroring the source layout
  addons/         # third-party (GUT)
  docs/           # repo docs, with a .gdignore so Godot does not import them
```

- Node names in scenes use PascalCase. A node a script reaches by path is a named child, not an anonymous one.
- Prefer `@onready` variables to cache child node references. Do not call `get_node()` with the same path in several functions. Do not hardcode a node path as a string in more than one place.
- Use `$NodePath` only for a direct child with a short, stable path. Use `get_node()` with an explicit type when the path is longer or built at runtime.
- Values the designer tunes in the editor go in `@export` variables (`@export_range` for numeric values with a meaningful minimum and maximum, `@export_group` / `@export_category` to group them). Values tuned in code go in constants; tunable numbers for a scope go in that scope's tunable constants file. Never the same value in both an export and a constant.
- No magic numbers in logic. A number that means something gets a named constant, an `@export`, or a place in the tunable constants file. Only 0, 1, and -1 may appear bare, and only where their meaning is obvious.
- Autoloads are limited to cross-cutting services: an event bus, save and load, audio, input mapping. Game state lives in the scene or node that owns it. Never hold mutable game state in an autoload.
- Read input through Input Map actions, never hardcoded key codes. Actions, snake_case: `switch_1`, `switch_2`, `switch_3`, `switch_4`, `ability`, `ult`, `pickup`, `recall`.
- Do not reach into another node's private (`_`-prefixed) members. If another node needs the value, the owner exposes it as a public variable, a public function, or a signal.
- Logic lives in scripts. A scene is the tree of nodes and their configured properties.
- Prefer `preload()` over `load()`. Use `load()` only when the path is determined at runtime. Do not call `load()` for the same resource in several places or in a loop: load it once, cache it, reuse it.

### Structure (AI readability)

- One responsibility per class. A class whose name needs `and` in it is two classes.
- Files under 500 lines; aim for 300–500 for a substantial class. To split, extract the subsystem that has its own state and its own tests into its own file with its own `class_name`.
- Keep the public interface small and stable (more than about ten public methods is a sign the class does more than one job). Private members can change freely; public members cannot.
- One class per file, grouped by feature, per the file layout above. Tests mirror the source layout.
- Contain the change: one change, one place. If the same edit is needed in two files, extract the shared part.
- When a change crosses files, search first: list every use of a changed public method or signal, then change them all in the same commit.
- Similar problems use the same pattern. If a second way of doing something is introduced, migrate the old one; if that cannot happen yet, say so in a comment that names the old pattern and why this one differs.
- A system talks to another system through its public interface or through signals, not by reaching into the other system's internals. The dependency direction is one way.

## Testing conventions (inlined)

These are the project's testing conventions, inlined here so a fresh card run can follow them without any other document.

- GUT 9.7.1 with Godot 4.7.2. The Godot executable is at `tools/godot/Godot_console.exe` (repo-relative, from the project root). The test directory is `res://tests/` — GUT's default is `res://test/`, singular, so it must be configured explicitly. Configuration lives in `.gutconfig.json` at the project root and in the GUT panel settings; the two must agree.
- Test files are named `test_<script_under_test>.gd` and extend `GutTest`. One test file per script under test. The test layout mirrors the source layout: a script at `characters/player.gd` has its test at `tests/characters/test_player.gd`.
- Test functions are named `test_<behavior>_<condition>`, snake_case, one behavior per test. Multiple asserts on the same behavior are fine.
- Structure each test as arrange, act, assert, separated by blank lines. A test that needs a long setup has a `_before_each()` that builds the shared objects.
- Tests cover deterministic logic only. Visual feel, projectile readability, and whether the game is fun are judged by playing (the manual playtest checklist), not by a test. Godot engine internals are not tested. Do not test the engine's behavior.
- Test via public APIs. Prefer real objects over test doubles (real > fake > stub > mock). A test does not depend on another test having run, and does not depend on the order tests run in. Each test builds its own objects.
- No logic in tests; DAMP over DRY — a little duplication in tests is fine if it keeps each test readable on its own.
- Determinism: randomness in code under test goes through a seeded `RandomNumberGenerator`, so a test can seed it and reproduce the result. A flaky test is a broken test: fix it, do not re-run it until it passes.
- A test must fail before the code exists and pass after it. Run the test and confirm it fails in the test runner output before writing any implementation. Do not write the test and the implementation in the same step. A test for a criterion marked `(no-change)` in the card's Acceptance is the one exception: it is seen failing against a deliberate, temporary break of the code instead, and the break is removed.
- Do not use a test to lock in a bug. If a test fails and the code is wrong, fix the code. If the test is wrong, fix the test and say so in the commit. Never change the code to hide a failure.
- Test files follow the same formatting, naming, and typing rules as game code.
- Run tests headless, always with `-gexit`. The JUnit XML (`artifacts/gut-junit.xml`) is the source of truth for pass/fail, not the exit code alone — a Godot crash mid-run can give exit 0. If `artifacts/` does not exist, create it before the run, or the JUnit export fails.
  - Full suite: `tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gdir=res://tests -gexit`
  - Test files (one, or several comma-separated): `tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gconfig= -gtest=res://tests/<path>/test_<script>.gd -gjunit_xml_file=artifacts/gut-junit.xml -gexit`
  - One test: `tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gconfig= -gdir=res://tests -ginclude_subdirs -gunit_test_name=test_<behavior>_<condition> -gjunit_xml_file=artifacts/gut-junit.xml -gexit`
  - A targeted run needs `-gconfig=`: without it GUT also loads the `dirs` in `.gutconfig.json` and runs the full suite. Check the test count matches the targeted tests.
  - Per card: targeted runs for red and green (steps 3–4), and one full-suite run (step 7), plus one more per fix attempt.
  - Option values use `option=value` (no spaces around `=`).
- A run that reports zero tests is a setup failure, not a pass. GUT 9.7.x silently skips test files with parse errors, and silently skips a test that references a class that does not exist. Check the test COUNT, not just the pass/fail color. To see red, the code under test must at least parse: prove red with a stub class whose method exists but is not yet implemented (an assertion failure is visible red), not with a missing class.
- After tests are green, run `gdformat --check` and `gdlint` on the changed files. Fix every finding and re-run until both are clean. Commit only when tests are green and lint and format are clean. The configs are `.gdlintrc` and `gdformatrc` at the project root; line length is 100 in both.

## Rules

- One card at a time, in Build order. WIP limit 1. Only one card is In progress at a time. Never two loops: the script's `current/loop.lock` and its orphaned-run check enforce it. This skill never deletes a lock; the loop clears a stale one itself, only when its loop is provably dead.
- One fresh Sonnet session per card. Context clears between cards. The loop script runs the sessions; the user does not start a fresh session per card manually.
- This skill launches the loop script in the background (`run_in_background`) and never in the foreground — a foreground Bash call is killed after at most 10 minutes. The loop keeps the computer awake while it runs. The session stays open until the loop exits; the exit notification is the hand-back.
- A failed card unblocks only when the user gives a fix direction. This skill then records it in the handoff note and sets the card to To do; the loop never picks a Blocked card.
- Interrupted runs and usage limits are the runner's (`scripts/run-claude.ps1`): it waits out a usage limit and relaunches a run that ended without reporting, at most 2 times in a row. A run that reaches the 100-turn cap is stuck and is never relaunched. When the runner's retries are spent, the card is Blocked like any failure.
- TDD is a hard rule. No test, no commit — except the test-setup commit itself, which is already done, and a behavior-preserving `refactor (no behavior change)` card, which proves green before and after instead.
- At most 3 fix attempts per card run, and the same failure twice in a row ends them early. Then stop, write the handoff note, print NEEDS_INTERVENTION, and wait for the user. The loop marks the card Blocked.
- A failure is understood before it is fixed. A test the card does not list is protected: never edited to make code pass.
- A failure is reported with its reason. A handoff note that only says the card failed is not a handoff note.
- The loop, not the run, makes the commits, from the run's commit plan, after its own check. A commit a hook refuses is a user intervention, never retried. Never use `--no-verify`.
- Never push, merge, or commit to main from this skill. Code commits go on the scope branch. Pushing and merging need explicit approval in the session.
- Never invent a system, expand the scope, or add a card. A card with no PRD section is scope expansion.
- The kanban and PRD are uncommitted working files. The state file is gitignored. A card commit includes code, tests, and Documentation — nothing else. A new script's or shader's `.uid` file is part of its code and goes in the same commit.
- The playtest checklist for a card is verified by the user at User Review, not by the loop. The loop cannot play the game. A card is Done when its tests are green, lint and format are clean, its Documentation is updated, and its work is committed. If the user's playtest finds a problem, it returns as feedback through user-review.
- This skill is self-contained. It inlines the rules it needs and references only committed files: `current/kanban.md`, `current/prd.md`, `scripts/run-agentic-loop.ps1`, `scripts/run-claude.ps1`, `.state.md`, and the `test-godot`, `write-documentation`, and `update-state` skills.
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
| `scripts/run-agentic-loop.ps1` missing | Stop, tell the user the loop script is missing from `scripts/` |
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

- [path/to/file.gd] — [what changed in it]
- [path/to/test_file.gd] — [what changed in it]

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
