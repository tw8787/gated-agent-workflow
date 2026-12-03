---
name: cleanup-milestone
description: "Cleans up a finished milestone before its release, in four passes over every system — code, then Documentation, then tests, then a sync check that code, tests, and Documentation agree — then a milestone review with a playtest, merges the cleanup branch into the milestone branch, and dispatches release-milestone. Each pass audits first, gets one approval, then fixes. The audits and fixes run unattended in a background loop script (scripts/run-cleanup-loop.ps1), one fresh claude -p run per step, that derives every step from disk, waits out usage limits, retries cut-off runs, and stops only at a user gate or a real failure. Use when the milestone's last scope is closed (Implementation Done) and the user invokes /cleanup-milestone. Not for adding features, closing a scope, or releasing the milestone."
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
  - Bash(git diff *)
  - Bash(git rev-parse *)
  - Bash(git checkout *)
  - Bash(git merge *)
  - Bash(git merge-base *)
  - Bash(git ls-remote *)
  - Bash(git clone *)
  - Bash(git rm *)
  - Bash(git pull --ff-only *)
  - Bash(git push -u origin *-cleanup)
  - Bash(git push origin *-cleanup)
  - Bash(git push origin --delete *-cleanup)
  - Bash(git push origin milestone-*)
  - Bash(gdformat *)
  - Bash(gdlint *)
  - Bash(wc *)
  - Bash(tools/godot/Godot_console.exe *)
  - Bash(mkdir -p artifacts)
  - Bash(rm -r current/cleanup)
  - Bash(powershell -ExecutionPolicy Bypass -File scripts/run-cleanup-loop.ps1*)
  - Bash(powershell -NoProfile -Command Get-Process *)
  - Bash(powershell -ExecutionPolicy Bypass -File scripts/git-publish.ps1*)
---

# cleanup-milestone

## Trigger

The user invokes `/cleanup-milestone`. It takes no argument. Claude never invokes it on its own.

One invocation runs the cleanup as far as it can go without the user: it launches the loop script in the background, stays open, and when the loop stops at a gate it asks the user right there, then relaunches. The user re-invokes only to resume after closing the session, and for Review, which runs in a fresh session. Every invocation, first or fiftieth, does the same thing: read the state from disk and act on it. There is no special first run and no special resume.

## Objective

Leave the milestone branch in the best code state before it merges into `main`: the code clean and without gaps, the Documentation complete and consistent, no useless tests, and code, tests, and Documentation in sync — with a permanent check that keeps the Documentation's lists in sync after the cleanup. Behaviour stays as built, except a gap fix the user approved. Nothing else: no feature, no new system, no tuning.

## Shape

```
Setup ─► Code pass ─► Docs pass ─► Tests pass ─► Sync pass ─► Review ─► release-milestone (dispatched)
└──────────────────── Current node stays Implementation Done ────────────────────┘
          each pass: audit (batches) ─► approval ─► fix (batches) ─► close
          └ loop ┘                     └ user ┘    └──── loop ────┘
```

The loop runs from one approval to the next without stopping: a pass's fixes, its close, then the next pass's whole audit. The user sees: one approval per pass, the playtest, and the release confirmation. Nothing else, unless a step fails for real.

The cleanup adds no workflow node. Current node is `Implementation Done` from start to finish, and this skill never invokes `update-state`; the dispatched `release-milestone` moves the state to `Milestone` at its end, as it always has. The step comes from git and the files in `current/cleanup/`:

| Git and files | Step |
|---|---|
| The milestone branch (or `main`, once the release merged) has a complete cleanup merge — subject exactly `Merge branch '<cleanup-branch>'` — and no `Merge branch 'scope-` commit after it | Release — dispatch `release-milestone` (a first run, or a resume after it stopped) |
| A complete cleanup merge exists, but a scope was merged after it | Setup — the scope invalidated the cleanup; it runs again from the start |
| The latest cleanup merge is a partial one (subject ends `(partial)`) and no scope was merged after it | Stop. The user chose to build a missing feature in this milestone (Review step 6): add the scope first |
| No `current/cleanup/` | Setup |
| `current/cleanup/plan.md` exists, a pass not `Closed` | The loop (see The loop) |
| All four `Closed` | Review |

Other workflow skills stay out of the way without a new node: add-scope requires the milestone branch checked out, and the cleanup works on the cleanup branch. `release-milestone` is `user-invocable: false` and only this skill dispatches it, so no release skips the cleanup.

Why this order: the code goes first because everything else describes it. The Documentation is cleaned against the final code, and becomes the reference the tests are judged by — a useless test is one that proves nothing the Documentation states, or proves what another test already proves. The sync pass closes the loop and catches what fell between the passes.

## Names and files

- **Milestone branch:** named after the milestone file in `.state.md`.
- **Cleanup branch:** the milestone branch name plus `-cleanup`.
- **`scripts/run-cleanup-loop.ps1`** — the loop script, committed. Its header documents how it derives each step.
- **`current/loop.lock`** — held by the loop while it runs (the same lock the agentic loop uses).
- **`current/cleanup/`** — working files, gitignored, never committed, deleted at the end of Review:
  - `plan.md` — baseline, system order, batches. Written once, at Setup.
  - `code.md`, `docs.md`, `tests.md`, `sync.md` — one findings file per pass. The state of the cleanup.
  - `handoff-note.md` — written when a step needs the user. Deleted by the loop when that step succeeds.
  - `review.md` — the Review checks, the playtest result, and `Status: Checking | Accepted`.
  - `sync-map.md` — the temporary map from each Behavior bullet to its tests and code. Its references are positional (`recall.md B3` = the 3rd Behavior bullet) and exist only in this file. Nothing in a committed file carries an ID.

## Context

Read, in order:

1. `.state.md` — Current node and Milestone.
2. `current/cleanup/plan.md` and the current pass's findings file, if they exist.
3. The milestone file in `docs/milestones/` — Goal, Acceptance criteria, Scope, Out of scope.
4. `docs/system-map.md` — the systems and their dependencies.
5. Only the files of the current batch: each system's Documentation file, the code files it lists, and its test files. Never all systems at once.
6. `.claude/skills/implement-cards/SKILL.md`, sections **Coding conventions (inlined)** and **Testing conventions (inlined)** — the one copy of the conventions.
7. `.claude/skills/write-documentation/SKILL.md`, **Process step 4** and **Template** — the Documentation format and its review checklist.

The session that orchestrates the loop reads only 1, 2 (the findings file's Summary and statuses), and the handoff note. Steps 3–7 are for step runs and Review.

## Shared rules

- **Behaviour stays as built.** The code is the truth: where Documentation or a test disagrees with the code, the Documentation or test changes. The code changes only through an approved `fix`.
- **A `fix` is a gap, never a feature.** A gap is something already decided — in the Documentation, `docs/decisions.md`, or the milestone file — that the code does not handle: a missing guard, an unhandled edge, a signal left connected. A missing feature, a new rule, or a tuning change is not a gap: it goes to Out of scope. When unsure, it is Out of scope. A `fix` is test-first: failing test, seen red, then the code.
- **Anything else that would change behaviour** is marked `needs decision`, skipped, and reported.
- **Lint and format** (`gdformat --check`, `gdlint`) are clean on every changed `.gd` file before every commit.
- **Test runs — only what each change needs.** Commands are in CLAUDE.md's How to run; the JUnit XML is the source of truth; zero tests run is a failure; create `artifacts/` first if it is missing. A one-file or several-file run uses `-gconfig=` and `-gtest=` with a comma-separated list of `res://` paths (without `-gconfig=`, GUT also runs every test in `.gutconfig.json`'s `dirs`).
  - **The full suite runs once per fix batch**, at its end, before the batch is ticked fixed. It is the batch's gate. It also runs at Setup (baseline) and in Review.
  - **No full suite at the start of a fix run.** The previous step left it green (a fix batch ends green; audits change no code). Exception: a run that resumes partial work or follows a user's fix direction runs it first.
  - **Before a commit that changes code or tests:** the test files of the system it touches (its Documentation's Tests list), not the full suite.
  - **A commit that changes only comments, class docs, or Documentation runs no tests.** Lint and format still apply to `.gd` files.
  - **Test-first and pin tests:** run the one new test file to see red (or, for a pin, green).
  - **End-of-batch suite red:** find the commit that broke it (`git log` of the batch, the failing tests' systems) and fix forward with a new commit. The 3-attempt rule applies.
- **At most 3 fix attempts** per finding when tests go red. After the 3rd, mark the finding `blocked` with what was tried, write the handoff note, and stop the run with `NEEDS_INTERVENTION`. Never discard the uncommitted work; the user directs the fix.
- **Commits** go through the `commit` skill, `<type>(<system>): <summary>`, one logical change per commit, Documentation separate from code, only on the cleanup branch. Never `--no-verify`.
- Write files with the Write and Edit tools, never shell redirection. Delete tracked files with `git rm`.
- Every finding's status is written to its findings file as soon as it changes. A batch is ticked audited only after its findings are written, and ticked fixed only after its last commit and the green suite. The findings file is the memory between runs: a run that is cut off leaves the batch unticked, so the same step runs again and finds where it stopped.
- Never invent names, systems, or rules. Never load `docs/brainstorm.md`.

## Setup

In the session, not the loop.

1. **Guard.** Stop and report if any is true: Current node is not `Implementation Done`; a scope branch exists locally or on the remote; `current/prd.md` or `current/kanban.md` exists; the branch is not the milestone branch; `git status` shows uncommitted changes or a merge in progress.
2. **Baseline.** Run the full suite, then `gdformat --check` and `gdlint` on every `.gd` file in the game folders and `tests/`. Red, zero tests, or a finding is a stop: the cleanup does not start dirty. Record the count and `git rev-parse --short HEAD`.
3. **Branch.** `git checkout -b <cleanup-branch>`, then `git push -u origin <cleanup-branch>`. The invocation is the approval for this push.
4. **Plan.** Write `current/cleanup/plan.md` from the template:
   - **System order:** from the System Map, each system after every system it depends on, so a shared system is settled before its callers.
   - **Batches:** consecutive systems, grouped until the batch reaches about 1,500 lines of code plus tests (`wc -l` on the files each Documentation file lists). A system bigger than that is a batch on its own. Every pass uses the same batches.
   - **Unowned files:** game `.gd` files and `tests/**/test_*.gd` files that no Documentation file lists. Each becomes a finding in the pass it belongs to.
5. Report the plan, then go on to The loop in the same session.

## The loop

**Merges and pushes.** Every `git merge` and `git push` in this skill runs through `scripts/git-publish.ps1`, never git directly: the project settings ask before a direct merge or push, and this script, which allows only the merges and pushes the workflow defines, does not. Run it as `powershell -ExecutionPolicy Bypass -File scripts/git-publish.ps1 <operation> <name>`:

| Written below as | Run as |
|---|---|
| `git merge <branch>` (on the target branch) | `git-publish.ps1 merge <branch>` |
| `git merge --no-ff <branch> -m "<message>"` | `git-publish.ps1 merge <branch> -NoFastForward -Message "<message>"` |
| `git push origin <branch>` | `git-publish.ps1 push <branch>` |
| `git push -u origin <branch>` | `git-publish.ps1 push <branch> -SetUpstream` |
| `git push origin vX.Y.Z` | `git-publish.ps1 push-tag vX.Y.Z` |
| `git push origin --delete <branch>` | `git-publish.ps1 delete-remote <branch>` |

A refusal from the script is a stop: report it, never work around it.

The session orchestrates; the script does the work. Every invocation that reaches this section runs these steps, whatever happened before — a first launch, a relaunch after a gate, a resume after a crash, a closed session, or a usage limit are all the same case.

1. **Guard.** Current node is `Implementation Done`; the cleanup branch is checked out; `current/cleanup/plan.md` exists. A dirty tree is **not** a stop: it is partial work from an interrupted step, and the step's next run finishes it.
2. **Lock.** If `current/loop.lock` names a running PowerShell process (`powershell -NoProfile -Command Get-Process -Id <pid>`), a loop is already running: report its PID and start time and stop. Do not touch anything. A lock whose process is gone is not a stop: the script clears it.
3. **Sync.** `git pull --ff-only origin <cleanup-branch>`. If it cannot fast-forward, stop and report: the local and remote branches have diverged.
4. **Look.** Run `powershell -ExecutionPolicy Bypass -File scripts/run-cleanup-loop.ps1 -DryRun` (prints the next step, changes nothing). Then act on it:
   - **A handoff note exists** (`current/cleanup/handoff-note.md`): show it — what failed, what was tried, what is needed — and ask the user for a fix direction. Append it under `## Fix direction from the user`. If the note marked a finding `blocked`, set that finding back to `open`. Then launch. The loop pastes the note into the step's next run.
   - **`<pass>-gate`:** the approval gate (see How every pass runs). On approval, launch.
   - **`review`:** if this session launched or watched a loop, tell the user to `/clear` and invoke `/cleanup-milestone` again: Review reads the result in a fresh session. Otherwise run Review.
   - **Anything else:** launch.
5. **Launch.** Launch the loop with the Bash tool's background option (`run_in_background: true`), from the repo root, never in the foreground (a foreground call is killed after at most 10 minutes):

   ```
   powershell -ExecutionPolicy Bypass -File scripts/run-cleanup-loop.ps1
   ```

   The loop keeps the computer awake while it runs, and Windows releases that when it exits; there is no separate keep-awake step. Every step runs through `scripts/run-claude.ps1`, which waits out a usage limit and relaunches a step run cut off without a marker, at most 2 times in a row. Tell the user the loop is running, that this session must stay open, what it will stop for, that `powershell -ExecutionPolicy Bypass -File scripts/watch-loop.ps1` shows it live in a second terminal, and that a Windows notification appears when it needs them. End the turn. Do not poll its output: the exit notification wakes the session.
6. **On exit**, read the last line, `LOOP_RESULT: …`, and go back to step 4 (`approval <pass>` lands on the gate, `review` on Review, `intervention` on the handoff note). Exit with no `LOOP_RESULT` line (the script was killed) is the same as any other case: step 1.

What the script handles on its own, without the session: usage limits (it waits until the limit resets, then runs the step again), runs cut off with no report (it runs the step again, up to 2 times in a row), a stale lock, a step run left alive by a dead loop (it waits for it), closing a pass, and pushing the cleanup branch after each fix step. The script's header documents each rule.

If the session closes while the loop runs, the loop dies with it, but its current step run may not. On the next invocation the script waits for that run, clears the stale lock, and derives the step from disk like any other time.

## A step run

Each step is one fresh `claude -p` process (audits on Opus, fixes on Sonnet) that the script starts with the step's ID and instruction. A step run:

1. Reads this skill: Context, Shared rules, How every pass runs, and the section of its pass. Nothing about the loop or the gates.
2. Checks: Current node `Implementation Done`, the cleanup branch, `plan.md` present. If the tree has uncommitted changes, they are partial work from an interrupted run of this step: reads `git status` and `git diff`, re-verifies every finding of the batch against the code and `git log`, and finishes or redoes the work. Changes that do not belong to this step are a stop.
3. If a handoff note names the step, reads it first and follows the user's fix direction.
4. Does exactly its one step, writing every status to the findings file as it changes.
5. Prints one marker on its own line: `CLEANUP_STEP_DONE <step-id>` when the step is written to disk and the tree is clean, or `NEEDS_INTERVENTION` after writing `current/cleanup/handoff-note.md` from the template.

A step run never asks the user anything, never pushes, never merges, never runs the loop script, and never invokes `update-state`.

## How every pass runs

Each pass runs the same cycle. The script picks the step from the pass's findings file:

| Findings file | Step | Who |
|---|---|---|
| Missing, or `Status: Auditing` with batches not yet audited | **Audit** the next batch (`<pass>-audit-<k>`) | step run, Opus |
| Docs pass only: every batch audited, `cross-document audited` not ticked | **Cross-document audit** (`docs-crossdoc`) | step run, Opus |
| `Status: Auditing`, everything audited | **Wrap the audit** (`<pass>-wrap`) | step run, Opus |
| `Status: Draft` | **Approval gate** | the session, with the user |
| `Status: Approved`, a batch not yet fixed | **Fix** the next batch (`<pass>-fix-<k>`) | step run, Sonnet |
| Docs pass only: every batch fixed, `cross-document fixed` not ticked | **Cross-document fix** (`docs-crossdocfix`) | step run, Sonnet |
| Sync pass only: every batch fixed, `docs sync check added` not ticked | **Permanent check** (`sync-synccheck`) | step run, Sonnet |
| `Status: Approved`, everything fixed | **Close the pass** | the script |
| `Status: Closed` | the next pass | |

**Audit a batch — read-only.** Read the batch's files and write the batch's findings into the pass's file. If the file does not exist, create it from the template first, with `Status: Auditing` and one batch line per batch in `plan.md` (plus the pass's extra lines: `cross-document audited` and `cross-document fixed` for docs, `docs sync check added` for sync). Findings use IDs for this file only (`C12`, `D4`, `T31`). Tick the batch audited. Audit two batches in one run when they are both under half the size budget. No commit.

**Wrap the audit.** Re-read only the findings file, not the code. Merge duplicates, move anything that is not cleanup to Out of scope, and write the Summary. Set `Status: Draft`. Do not ask for approval: the session presents it.

**Approval gate.** In the session. Present the Summary, then the findings per batch. The user approves, strikes, or relabels findings. Edit the file to match (struck findings stay, marked `struck`). On approval set `Status: Approved` and launch the loop. Without approval, stop; re-invoking resumes here. This is one of the cleanup's user gates.

**Fix a batch.** Re-read the batch fresh. The batch's findings are the ones under its own `## Batch <k>` heading, and only those: findings under `## Cross-document` are not batch work, even when they name a batch, and have their own step. Re-verify each approved finding still applies — an earlier batch may have fixed it or moved it — and mark the stale ones `obsolete`. Apply the rest per the pass's rules below, committing per system, with the test runs the Shared rules give. At the end: lint and format, then the full suite. Tick the batch fixed with the test count.

**Close the pass.** Done by the script: every finding is `done`, `struck`, `obsolete`, or `needs decision`, and the file is set to `Status: Closed`. A `blocked` or `open` finding is a stop.

## Code pass — code.md

**Audit for:**

- Dead code: unused functions, variables, signals, constants, exports, scenes, resources, and `.uid` files whose source is gone.
- Duplication across files that should be one shared piece.
- Convention misses: implement-cards' conventions review checklist, and GDScript warnings.
- Debug leftovers: `print()`, commented-out code, `TODO(scope-nn)` for a finished scope.
- Names or comments that contradict the code, or use a word the canonical vocabulary forbids.
- Gaps (`fix`), each with the expected behaviour and where it is already decided.

Each finding: `refactor` or `fix`, the file and line, what is wrong, the change.

**Fix:**

- **Pin before a refactor.** If the code a `refactor` changes has no test that calls it, write a test that pins its current behaviour first, and see it pass. The tests pass decides later whether it stays. A comment-only refactor needs no pin and no test run.
- `refactor` findings first, then `fix` findings (test-first). A change to a public method or signal lists every use first and changes them all in the same commit.
- Commits: `refactor(<system>): ...`; for each fix, `test(<system>): ...` then `fix(<system>): ...`.
- Do not touch Documentation in this pass, except the Files list when a file is renamed, moved, or deleted — the Documentation must not point at nothing. Everything else waits for the docs pass.

## Docs pass — docs.md

**Audit each Documentation file against the code as it now stands**, with write-documentation's format and review checklist:

- Summary, Behavior, Constants, Files, Dependencies, Limitations, Stubs, and Tests sections that disagree with the code, or are missing something the code does.
- Stale limitations and stubs.
- A system with code but no file; an unowned code file (from the plan); a file over 150 lines.
- Broken relative links.

**Then, after the last batch, one cross-document audit** (its own step run) reading only the Documentation files, `docs/system-map.md`, and `docs/decisions.md`, written under `## Cross-document`:

- The same fact stated differently in two files, or a fact in two places that belongs in one (link, do not duplicate).
- The same concept named two ways.
- A Dependencies entry that does not match the other system's file.
- The System Map: every file linked, Relationships matching the Dependencies sections.

A cross-document finding names every file it changes and the change in each. It names no batch: the batch fix runs never apply it.

**Fix:** edit Documentation only, never code or tests. A finding that turns out to need a code change is marked `needs decision`. Commit per system, `docs(<system>): ...`; the System Map rebuild as `docs(system-map): ...`. Documentation-only commits run no tests; the end-of-batch full suite still runs (it holds `tests/test_docs_sync.gd` once that exists).

**Then, after the last batch is fixed, one cross-document fix** (`docs-crossdocfix`, its own step run). It applies every approved finding under `## Cross-document`, across every file each one names, re-verifying each against the files as they now stand (a batch fix may already have done part of it: mark that part in the status). Then it rebuilds the System Map's Relationships from the Dependencies sections as they now stand. One `docs(<system>)` commit per Documentation file, the System Map last. Then the full suite, and it ticks `cross-document fixed`.

## Tests pass — tests.md

**Audit each test file against the code and the cleaned Documentation.** Each finding names the test (file and function), the action, and the reason.

- `delete`, with one reason:
  - Proves nothing the Documentation states, and the behaviour is not worth stating (asserts a tuning constant's value, a private member, an exact node path, scene layout, or engine behaviour).
  - Proves the same behaviour under the same condition as another test — name the test that stays.
  - Proves behaviour a later scope removed.
- `merge into <test>` — near-duplicates that read better as one test; the merged test keeps every case.
- `rewrite` — the behaviour is right to test, but the test breaks the testing conventions (logic in the test, order dependence, a bare number where the placeholder constant belongs, an unseeded random).
- `add` — a Behavior bullet with no test. Only when the audit sees the code does what the bullet states: the new test must pass against the code as it is. If the code does not do it, the finding is not `add`: it is a `fix` (the behaviour is already decided elsewhere, so the code changes, test-first) or a Documentation correction (the bullet overstates the code), and the user picks at the approval.
- `document` — a test that proves real behaviour the Documentation does not state: the fix adds the Behavior bullet, not a deletion.
- Unowned test files (from the plan): each gets `delete`, or `document` with the system it belongs to.

For every `delete`, name the test that still covers the behaviour, or `behaviour no longer exists`. Never delete the last test of a stated behaviour. Regression tests for a real past bug stay. Record the expected test count after the pass in the Summary.

**Fix:**

1. Before a `delete` or `merge`, confirm the covering test exists and passes (run its file). If not, the deletion is not safe: mark `needs decision`.
2. An `add` test must pass against the code as it is. If it fails, do not commit it and do not change the code: the code does not do what the bullet states. Mark the finding `needs decision — fix or Documentation correction`; the user picks at Review, and the answer becomes a Review fix in the code pass (a `fix`) or the docs pass (a correction). A passing `add` test proves it can fail: break the code on purpose, see red, remove the break, see green. Note it in the commit body.
3. After each system, the system's test files are run and the count changes by exactly what the findings say (removed, merged, added). Any other change is a stop. The end-of-batch full suite confirms the total.
4. Commits: `test(<system>): ...`, with each removed test and its reason in the body. A `document` finding's bullet goes in a separate `docs(<system>): ...` commit, and the Tests section is updated there too.

## Sync pass — sync.md

**Audit a batch: build its part of `sync-map.md`.** For each Behavior bullet of each system in the batch: the bullet's position (`recall.md B3`), the tests that prove it, and the code that implements it. Then for each of the system's tests, the bullets it proves. A finding is any of:

- A bullet with no test, or no code.
- A test that proves no bullet.
- A bullet whose wording does not match what its test asserts or what its code does (a number, a condition, a case the bullet names and the test does not check).
- A Constants entry whose value or file does not match the code.

Each finding says which side changes. By the shared rule, the code is the truth: the bullet or the test changes, unless the finding is an approved `fix`.

**Fix:** as the earlier passes do for that side. Commits per system.

**The permanent check** (`sync-synccheck`, after every batch is fixed). Add `tests/test_docs_sync.gd`, which checks the parts of the sync that need no IDs. It reads the files with `FileAccess` and `DirAccess` and fails, naming the Documentation file and line, when:

1. A Files entry names a file that does not exist.
2. A game `.gd` file (in `characters/`, `monsters/`, `projectiles/`, `rooms/`, `ui/`, `systems/`, `gear/`) is listed under Files in no Documentation file. A file may be listed by several.
3. A Tests entry names a file that does not exist, or a `tests/**/test_*.gd` file is listed under Tests in no Documentation file. `tests/test_docs_sync.gd` itself is exempt.
4. A Constants entry names a constant that is not declared in its file, or whose declared value differs. The Documentation format allows two forms, and the check reads both: a list bullet, `` `NAME` = <value> <unit>, in `<path>` ``, and a table row with the name, the value (with unit), and the file in its own columns (read the columns by their header: a header containing "constant" or "name", one containing "value", one containing "file" or "where"). An entry in neither form is a failure too, naming the line, so the format cannot drift out of the check's reach.
5. A Documentation file is not linked from `docs/system-map.md`, or a relative link in `docs/documentation/` or the System Map points to a missing file or heading.

It is a test like any other: one test per check, named `test_<behavior>_<condition>`, following the testing conventions. Prove each check can fail: break one Documentation line on purpose, run the one file and see that test go red, restore it. Note the breaks in the commit body. Then run the full suite once. Commit `test(docs): Add the Documentation sync check`. Tick `docs sync check added`. The suite now holds every later card to these checks.

Delete nothing from `sync-map.md` yet; Review reads it. The script then closes the pass.

## Review — review.md

In the session, a fresh one, so it reads the result without having written it. Write each check's result to `current/cleanup/review.md` as it finishes, so a session that ends mid-review resumes at the first unfinished check.

1. **Guard.** Current node is `Implementation Done`; the cleanup branch; a clean tree; all four findings files `Closed`; no loop running.
2. **Suite and lint.** Full suite green, including `test_docs_sync.gd`; `gdformat --check` and `gdlint` clean on every `.gd` file. Compare the count to the plan's baseline and the tests pass's expected count.
2b. **Frame-rate check.** Run the full suite twice more, with `--fixed-fps 30` and with `--fixed-fps 144` in place of `--fixed-fps 60`. Both must be green with the same count as step 2. A test that passes at 60 and fails at another rate has found a real defect — the game depends on the frame rate, or the test does: it is a cleanup problem (step 6), or a `needs decision` finding if the fix would change behavior.
3. **Clean clone.** `git clone` the repo into the scratchpad, check out the cleanup branch, run `tools/godot/Godot_console.exe --headless --import --path <clone>` from the main checkout (`tools/godot/` is gitignored), then the full suite with `--path <clone>`. The count must match step 2; a difference means a test depends on an untracked or ignored file.
4. **Leftovers.** Grep the game folders and `tests/` for `print(`, `TODO(scope-` for a finished scope, and unreferenced `.tres`, `.tscn`, and `.uid` files.
4b. **Open decisions.** List every `needs decision` finding from the four findings files. The user resolves each: a cleanup change (it becomes a cleanup problem in step 6, back to its pass) or carry it forward (it goes into the milestone file at step 8).
5. **Playtest gate.** Ask the user to play one full run on the cleanup branch against the milestone's Acceptance criteria, quoted from the milestone file, plus every system that got a `fix`. Wait for the result. This is a user gate.
6. **Outcome.**
   - **Cleanup problems** (a failed check above, or a playtest regression or gap): with the user's approval, add each as a finding to the findings file of the pass it belongs to, set that file back to `Status: Approved` with the batch unticked fixed, and set every later pass's file back to `Approved` with that batch unticked fixed too. Delete `review.md`. Launch the loop (The loop, step 5): it reruns those batches only, closes the passes, and stops at `review`.
   - **A missing feature**, or an acceptance criterion that fails because something was never built: not cleanup. Report it and ask the user to pick one of two exits:
     - **Carry it forward.** Add it to the Out of scope list of the pass it was found in; it goes into the milestone file at step 8. Continue the review.
     - **Build it in this milestone.** The cleanup work so far is kept: run the full suite on the cleanup branch (red is a stop), check out the milestone branch, `git merge --no-ff <cleanup-branch> -m "Merge branch '<cleanup-branch>' (partial)"`, then delete the cleanup branch and push the milestone branch as in step 10. The user's pick is the approval for this merge and these pushes. Delete `current/cleanup/`. Stop. The user adds a scope (`/add-scope`, from `Implementation Done`, on the milestone branch). When that scope closes, `/cleanup-milestone` starts again from Setup; until a scope is merged, it refuses (see the step table).
   - **Accepted:** continue.
7. **Release confirmation.** Ask the user, as its own question, separate from the playtest: "Release Milestone [nn] as vX.Y.Z — merge the cleanup into the milestone branch, then merge into `main`, tag, and push?" The answer yes is the approval for every merge and push from here to the end of the release. Without it, stop; re-invoking resumes here. Record the answer in `review.md` and set `Status: Accepted`.
8. **Carry forward.** Write every Out of scope item and every `needs decision` finding from the four findings files into the milestone file under `## Open items and risks`, one bullet each, with where it was found. Commit `docs(milestone): Carry cleanup findings forward`.
9. **Merge.** The confirmation at step 7 is the approval. Check `git merge-base --is-ancestor <milestone-branch> <cleanup-branch>`. Check out the milestone branch, then `git merge --no-ff <cleanup-branch> -m "Merge branch '<cleanup-branch>'"` — always a merge commit, because this skill finds the finished cleanup by it on a re-invoke. A conflict is a stop: do not resolve it. If the milestone branch had moved, run the full suite on it now; red is a stop — do not undo the merge, push nothing.
10. **Delete.** `git branch --unset-upstream <cleanup-branch>`, `git branch -d <cleanup-branch>` (never `-D`), `git push origin --delete <cleanup-branch>`, then `git push origin <milestone-branch>`. The confirmation at step 7 is the approval for these pushes. Never force. Then delete `current/cleanup/`.
11. **Release.** Dispatch `release-milestone`, on the milestone branch. It runs its full suite, marks the milestone complete (its Release section records the release), merges into `main`, bumps the version, tags, pushes, deletes the milestone branch, and invokes `update-state` with `Milestone`. If it stops partway, report its stop; the user fixes the cause and invokes `/cleanup-milestone` again, which finds the cleanup merge in git and dispatches `release-milestone` again — it resumes from git on its own.

## Rules

- No new workflow node. Current node stays `Implementation Done`; progress lives in git and `current/cleanup/`. This skill never invokes `update-state`; the dispatched release does.
- Every step is derived from disk, every time. No step depends on what an earlier session or run remembers.
- `release-milestone` is reached only through this skill, after Review and the release confirmation.
- Passes run in order: code, Documentation, tests, sync. A pass never starts before the previous one closes.
- Each pass: audit in batches, one approval, fix in batches. One batch per fix run.
- The loop runs in the background only, one at a time (`current/loop.lock`). The session never deletes a lock held by a running process.
- The code is the truth. Documentation and tests conform to it; the code changes only through an approved `fix`. A feature is never cleanup.
- The last test of a stated behaviour is never deleted. A deletion names the test that still covers it, and that test passes before the deletion.
- Lint and format are clean before every commit. The full suite is green, the count above zero, at the end of every fix batch, at Setup, and in Review. Other test runs follow the Shared rules.
- All work is on the cleanup branch. It merges into the milestone branch only, with a merge commit, never into `main`. The loop pushes the cleanup branch after each fix step; that push is part of the cleanup's approval.
- Never resolve a merge conflict on the user's behalf. Never `--no-verify`, `-D`, or force-push.
- The gates: the four pass approvals, the playtest, and the release confirmation. Neither the session nor the loop moves past one without the user.
- The behaviour map is temporary: positional references in `current/cleanup/sync-map.md`, deleted at the end. No committed file carries an ID. The permanent check, `tests/test_docs_sync.gd`, uses only the Files, Tests, and Constants sections and the System Map.
- References only the one copy of each rule it uses: implement-cards' conventions sections and write-documentation's format. Dispatches only `commit` and `release-milestone`.

## Output

The session reports at each stop:

```
Step: <Setup | loop launched — next: <step-id> | approval: <pass> | needs the user: <step-id> | Review>
Since last stop: <passes closed, batches audited / fixed, from the findings files>
Suite: <count from the last fixed batch> green; lint and format clean
Release: <not yet | dispatched — release-milestone's own report follows | stopped — <why>>
Next: <the approval, fix direction, playtest, or release confirmation asked for above | wait: the loop is running | /clear, then /cleanup-milestone (Review)>
```

## Edges

| Situation | Action |
|---|---|
| Invoked at a node other than `Implementation Done` | Stop. Report the node and the skill it expects |
| Invoked while a loop runs (live lock) | Report its PID and start time. Stop; touch nothing |
| Invoked, stale lock or a dirty tree | Business as usual: launch. The script clears the lock and the step's run finishes the partial work |
| A step run left alive by a dead loop | The script waits for it, then derives the step from disk |
| Usage limit during a step | The runner waits until the reset time it reads from the output (else 30 minutes) and runs the step again, up to 6 times in a row, then the loop writes a handoff note and stops |
| A step run reaches the 100-turn cap | Stuck, not interrupted: never relaunched. The loop writes a handoff note and stops |
| A step run ends with no marker | The runner runs it again, up to 2 times in a row, then the loop writes a handoff note and stops |
| A step run reports done, but the findings file shows no progress, the tree is dirty, or an audit committed | The script writes a handoff note and stops |
| `git pull --ff-only` cannot fast-forward | Stop. The branches diverged; report it |
| A push of the cleanup branch fails | A warning; the next fix step pushes again |
| A complete cleanup merge is in git, no scope merged after it | Dispatch `release-milestone`; it resumes from git |
| A scope was merged after the cleanup merge | Setup again: the cleanup is no longer valid |
| A partial cleanup merge, no scope merged after it | Stop. Add the scope first |
| An `add` test fails against the code | Do not commit it, do not change the code. `needs decision — fix or Documentation correction` |
| A Constants entry in neither the list nor the table form | The sync check fails on that line |
| Release confirmation not given | Stop before the merge. Re-invoking resumes at the confirmation |
| The dispatched release stops | Report its stop. The user fixes the cause and invokes `/cleanup-milestone` again |
| A scope branch, PRD, or kanban exists at Setup | Stop. The last scope is not closed |
| Baseline red, zero tests, or lint dirty | Stop before creating the branch |
| A pass's approval not given, session ends | The file stays Draft; re-invoking resumes at the gate |
| A finding would change behaviour and is not an approved `fix` | `needs decision`, skip, report |
| A `fix` needs a new rule or feature | Out of scope. Skip, report |
| The covering test for a deletion is missing or fails | Do not delete. `needs decision` |
| Test count after a system is not what the findings say | `NEEDS_INTERVENTION`, with the difference in the handoff note |
| Tests red after 3 attempts on one finding | `blocked`, handoff note, `NEEDS_INTERVENTION` |
| A finding already fixed by an earlier batch | `obsolete` |
| The docs pass needs a code change | `needs decision` — the code pass is closed |
| The sync check cannot be made to fail for one of its checks | The check is wrong. Fix it before committing |
| Clean-clone count differs | Review problem: a test depends on an untracked or ignored file |
| Playtest finds a regression or gap | Back to that pass, that batch only, through the loop |
| Playtest finds a missing feature | Not cleanup. The user picks: carry it forward, or build it (partial merge, then a new scope, then the cleanup again) |
| The merge conflicts | Stop. Do not resolve it |
| Asked to merge into `main` | Stop. The cleanup branch merges into the milestone branch only |
| Asked to run the loop in the foreground | Do not. Background only |

## Template — current/cleanup/plan.md

```markdown
# Cleanup plan — Milestone [nn]: [Title]

Baseline: <count> tests, green, lint clean, at <commit>
Cleanup branch: <cleanup-branch>

## Batches

Systems in dependency order, about 1,500 lines of code plus tests per batch.

1. <system>, <system> — <lines> lines
2. <system> — <lines> lines

## Unowned files

- `<path>` — game file | test file — listed by no Documentation file
```

## Template — current/cleanup/<pass>.md

The loop reads the `Status:` line and the batch lines; keep their shape exactly (`- [x] <k> audited — [ ] fixed`, any text may follow).

```markdown
# Cleanup — <Code | Docs | Tests | Sync> pass

Status: Auditing | Draft | Approved | Closed
Expected test count after this pass: <count>   (tests pass only)

## Summary

<counts per finding type; written at the audit wrap>

## Batches

- [x] 1 audited — [ ] fixed
- [ ] 2 audited — [ ] fixed
- [ ] cross-document audited   (docs pass only)
- [ ] cross-document fixed   (docs pass only)
- [ ] docs sync check added   (sync pass only)

## Batch 1 — <systems>

- C1 [refactor] `<file>:<line>` — <what is wrong> — <the change>. Status: open
- C2 [fix] `<file>:<line>` — <the gap> — expected: <behaviour>, decided in <where>. Status: done <hash>
- T3 [delete] `<test file>::<test name>` — <reason>. Covered by `<test name>`. Status: struck
- D4 `<doc>` <section> — <what is wrong> — <the change>. Status: obsolete — <why>
- S5 `recall.md B3` — <mismatch> — change: <bullet | test | fix>. Status: needs decision — <why>

Status values: open | done <hash> | struck | obsolete — <why> | needs decision — <why> | blocked — <what was tried>

A finding may run over several lines (indented sub-bullets). Its status is the last `Status:` in it, and the loop reads it from there.

## Cross-document   (docs pass only)

- D… <the files it changes, and the change in each>. Status: open

## Out of scope

Not fixed here. Carried into the milestone file at Review.

- <item> — <where found> — <why it is not cleanup>
```

## Template — current/cleanup/handoff-note.md

```markdown
# Handoff note — <step-id>

Step: <step-id>
Status: Blocked — <reason in one line>

## What failed, and why

## Attempts

## What was already tried — do not redo

## Files changed (uncommitted)

## Needed from the user

## Fix direction from the user

<Added by the session when the user gives it.>
```

## Template — current/cleanup/sync-map.md

```markdown
# Sync map — temporary, deleted at the end of Review

## <system> — docs/documentation/<system>.md

| Bullet | Tests | Code |
|---|---|---|
| B1 — <first words of the bullet> | `test_<name>` | `<file>::<function>` |
| B2 — … | none | `<file>::<function>` |

Tests proving no bullet: `test_<name>`, …
```
