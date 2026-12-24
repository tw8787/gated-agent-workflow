---
name: release-check
description: "Checks a finished milestone before its release, then dispatches release-milestone. Looks for duplication across features and documents that contradict each other, hunts for bugs in the riskiest systems and breaks the code on purpose to prove the tests notice, fixes what matters, and runs the scripted checks (lint, the suite at three frame rates, a clean clone, leftovers). Runs unattended in a background loop (scripts/run_release_check.py); the user approves no findings and only confirms the release. Use when the milestone's last feature is closed (Implementation Done) and the user invokes /release-check. Not for adding features, closing a feature, or tidying code."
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
  - Bash(git merge-base *)
  - Bash(git ls-remote *)
  - Bash(git pull --ff-only *)
  - Bash(rm -r .workflow/release-check)
  - Bash(python scripts/run_release_check.py*)
  - Bash(python scripts/check_lock.py*)
  - Bash(python scripts/git_publish.py*)
---

# release-check

## Trigger

The user invokes `/release-check` when a milestone's last feature is closed. Claude never invokes it on its own. Every invocation, first or tenth, does the same thing: read the state from disk and go on from there.

## Objective

Answer one question: is this milestone safe to release? Find what could hurt the player or the next milestone, fix it, prove the tests would notice if it broke, and bring the user to one yes. It is a check with an end, not a search for everything that could be better.

## The bar for a finding

A finding names the harm it does if it is left alone, and the harm is one of these:

- **The player** would see, feel, or lose something.
- **The next milestone** would build on something wrong: a rule kept in two places that can drift apart, a document that says what the code does not do.
- **A test would not notice** when a rule that matters breaks.

Anything else is dropped, not recorded: wording, comment style, order, naming taste, a list that could be fuller, a test that could be neater. "No findings" is a good result, and the expected one for a clean area. There is no target and no limit on the number of findings: every real one is fixed, and none is added to fill a list.

## Shape

```
Setup ─► looks (each: look, then fix) ─► scripted checks ─► the user's yes ─► release-milestone
session  └──────────── the loop, unattended ───────────┘    session, one gate
```

Current node stays `Implementation Done` from start to finish; this skill never invokes `update-state`. The work is done on the milestone branch. The step comes from git and `.workflow/release-check/`:

| On disk | Step |
|---|---|
| The milestone branch (or `main`, once the release merged) has the commit `docs(milestone): Record the release check`, and nothing but the milestone file (and on `main` also the version file and `README.md`) changed after it | Release: dispatch `release-milestone`, a first run or a resume |
| No `.workflow/release-check/plan.md` | Setup |
| `plan.md` exists, `checks.md` does not read `Status: Passed` for the current commit | The loop |
| `checks.md` reads `Status: Passed` for the current commit, and every look is ticked fixed | The user's yes |

A feature merged after the record commit changes other files, so the check runs again by itself.

## Files

`.workflow/release-check/`, gitignored, deleted at the end:

- `plan.md` — the looks, with their ticks. Written at Setup.
- `<look>.md` — one look's findings.
- `checks.md` — the scripted checks' result, written by the script.
- `handoff-note.md` — why the loop stopped and what it needs.

`scripts/run_release_check.py` is the loop; its header documents how it picks each step. It shares `.workflow/loop.lock` with the task loop.

## Setup

In the session.

1. **Guard.** The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. Stop and report if any is true: the checked-out branch is not the milestone branch; a feature branch exists locally or on the remote; `.workflow/spec.md` or `.workflow/tasks.md` exists; `git status` shows changes or a merge in progress. Then `git pull --ff-only origin <milestone-branch>`; a branch that cannot fast-forward is a stop.
2. **Find what to hunt.** `git diff --stat main...HEAD` shows what the milestone changed. From the System Map, pick the systems where a bug costs the player something they care about (hp, gold, energy, a run, or a saved setting) and that the milestone changed, or that depend on one it changed. Add every system with a defect the user found since the last release: `git log main..HEAD --grep="Found by playing"`. Group systems that work together (for example damage, shields, and healing) into one hunt, small enough that one run can read all of its code. A system that fits neither rule is not hunted.
3. **Write `plan.md`** from the template: `duplication`, `docs`, `decisions`, then one `hunt-<name>` per group.
4. Go on to The loop. Do not ask the user about the plan.

## The loop

1. **Lock.** If `.workflow/loop.lock` is held by a running loop (`python scripts/check_lock.py` prints `running`), a loop is running: report it and stop. A stale lock is not a stop: the script clears it.
2. **A handoff note exists:** explain in plain words what stopped and what the choices are, with a recommendation, then append the user's answer under `## Fix direction from the user`. Set a `blocked` finding it answers back to `open`.
3. **Launch** with the Bash tool's background option (`run_in_background: true`), from the repo root, never in the foreground:

   ```
   python scripts/run_release_check.py
   ```

   Tell the user it is running, that this session must stay open, and that a notification says when it needs them. End the turn; do not poll.
4. **On exit**, read the last line. `LOOP_RESULT: ready` goes to The user's yes; `LOOP_RESULT: intervention`, or no such line, goes back to step 1.

The invocation is the approval for the loop's pushes of the milestone branch after its fixes.

## A step run

One fresh `claude -p` process per step, started by the script with the step's name. It reads this skill's The bar for a finding, Shared rules, and its own step's section, and nothing about the session's part. It does exactly its one step, then prints one marker on its own line: `RELEASE_STEP_DONE <step-id>`, or `NEEDS_INTERVENTION` after writing `.workflow/release-check/handoff-note.md` from the template. It never asks the user, pushes, merges, or runs the loop. Uncommitted changes it finds are partial work from a cut-off run of the same step: it finishes or redoes them.

## Shared rules

- **Behavior stays as decided.** The spec is gone by now; what was decided is in the Documentation, `docs/decisions.md`, and the milestone file. Code that breaks a decided rule is fixed. A case nobody decided is a `gap`: its status is `needs decision`, with the question in the player's terms and a recommendation.
- **Never a feature.** A missing feature or a tuning change goes under `## Out of scope` in the look's file.
- **Evidence.** Every finding names the file and line, and what was run or read to see it. A bug is reproduced, not argued: a script or a test that shows it.
- **Conventions** for code and tests are in `.claude/skills/implement-tasks/SKILL.md`, sections Coding conventions (inlined) and Testing conventions (inlined); Documentation format is in `.claude/skills/write-documentation/SKILL.md`. Only a fix step needs them. Commands to run tests are in CLAUDE.md.
- **Findings are written as they are found,** so a cut-off run loses nothing.

## A look

Read-only for the repository: it writes only its findings file and its tick, and makes no commit. Create `.workflow/release-check/<look>.md` from the template. Tick the look in `plan.md` only after its last finding is written.

**`duplication`.** Features are built one at a time, so the same rule can be written twice in two of them. Look at what the milestone added (`git diff main...HEAD`) for a rule, a formula, or a value that lives in two places and must stay equal, and for a second version of something the game already has. Two pieces of code that merely look alike are not a finding: it counts only when changing one and forgetting the other would break something. Name that break.

**`docs`.** Read `docs/documentation/`, `docs/system-map.md`, and `docs/decisions.md`. Find two documents that say different things about the same behavior, and a document that contradicts a decision. Check the code to see which side is right. `.workflow/logs/doc-critic/`, if it exists, says what earlier checks found. Files, Tests, and Constants lists are held by the project's docs-sync test, where it has one: then do not check them.

**`decisions`.** Read all of `docs/decisions.md`, the one step that does, and give each entry one verdict:

- **keep** — someone who reads the Documentation and the code, and nothing else, would undo it by mistake; or it is not built yet.
- **move** — it says how the game works, and nothing more. The Documentation must say it before the entry goes.
- **delete** — it no longer applies, a later entry covers it, or it is a value that only `Tuning` or its like holds.

Every `move` and `delete` is a finding of type `decision`. The harm is that each session reads or searches the log, and an entry nobody needs hides one somebody does. Two entries that contradict each other are a `docs` finding. When unsure, keep. The user is not asked: git keeps what is removed.

**`hunt-<name>`.** Two halves, for the systems on its line in `plan.md`:

1. **Hunt.** Read the code against its Documentation and try to make it fail in ways a player can reach: at the limits of a value, pressed against a wall, two things in the same frame, switching or dying or extracting in the middle of it, opening the menu during it, a setting changed during it. Reproduce each suspicion with a throwaway test or script in the copy the prompt names. What cannot be reached by playing is not a finding.
2. **Break it on purpose.** For each rule in these systems whose failure would cost the player hp, gold, energy, a run, or a saved setting, break that rule in the copy, and run the full suite there. A red suite is proof the tests would notice. A green suite is a finding of type `test`: give the exact break. Write the breaks as one script that applies a break, runs the suite, records the result, and puts the file back, so the whole list runs in few turns. Check first that the copy's suite is green with no break.

Every break of a hunt is made in the copy, never in the repository. List the breaks tried and their results under `## Breaks` in the findings file.

## A fix

The fix step reads its look's findings fresh and treats each `open` one as a claim. It checks the finding against the code and the bar. A finding that is wrong, or that does not clear the bar, is `rejected` with the reason. The rest are fixed:

- `bug`: a test that fails because of the bug, seen red, then the code, then green. `test(<system>)`, then `fix(<system>)`.
- `test`: add or strengthen the test. Prove it: make the finding's exact break, see red, take it out, see green, and check with `git diff` that nothing of the break is left. Say so in the commit body.
- `duplication`: one home for the rule, every user pointed at it. If no test covers what changes, pin the behavior with a test first. `refactor(<system>)`.
- `docs`: the document that is wrong changes. `docs(<system>)`.
- `decision`: for a `move`, check that the Documentation says the rule, and add it where it does not. Then delete the entry and its index row, and repoint or remove every link to it. One commit, `docs(decisions): Prune the decisions log`, with the removed titles in its body.

Commits go through the `commit` skill, one logical change each, Documentation apart from code; the Documentation is updated when the behavior it describes changes. `python scripts/run_lint.py <files>` is clean before each commit. The touched systems' tests run before each commit, and the full suite once at the end. After 3 failed attempts at one finding: `blocked`, the handoff note, `NEEDS_INTERVENTION`. Every finding ends as `done`, `rejected`, or `needs decision`, and the tree is clean. Then tick the look fixed in `plan.md`.

**`checks-fix`** is the same step for a failed scripted check: the failures are in `.workflow/release-check/checks.md`. A test that fails at another frame rate, or only in the clean clone, has found a real problem in the game or in the test: never make it pass by loosening it.

## The user's yes

In the session. The user plays the game and does not read code or findings files. Say it in plain words, in this order:

1. **What changed that they could notice.** One line each, in the player's terms ("the Laser now stops at walls"), from the `done` findings of type `bug`. Ask them to try just those. Nothing noticeable: say so, and ask for no playtest; the last feature's playtest covers the milestone.
2. **What needs their pick.** Every `needs decision` finding as a question a player would understand, with a recommendation, and every item in the previous milestone file's Open items that says to ask at each release. A pick that changes the game: set the finding back to `open` with the pick written in it, untick its look's fix in `plan.md`, and launch the loop again. A pick that changes nothing: `rejected — the user keeps it`.
3. **What was proved,** in one line: how many rules were broken on purpose, and how many the tests noticed before and after the fixes.
4. **The release question,** once nothing above is left: "Release Milestone [nn] as vX.Y.Z: merge it into `main`, tag, push, and delete the milestone branch?" The yes is the approval for every merge and push to the end of the release. Without it, stop.

If the user finds something wrong when trying a fix, type it as `user-review` does, add it as an `open` finding to the look's file, untick the fix, and launch the loop again. If something is missing, the user picks: carry it forward as an open item, or add a feature (`/add-feature`); after that feature closes, this check runs again from Setup, so delete `.workflow/release-check/` first.

After the yes:

1. **Record.** In the milestone file, set Last modified to today and, under `## Open items and risks`, add each Out of scope item, each gap left undecided, and each item to ask again at the next release. Commit it as `docs(milestone): Record the release check`, with the checks' test count and the breaks' count in the body. If the file does not change, make the commit empty (`git commit --allow-empty`): the release looks for it.
2. **Push** the milestone branch (`scripts/git_publish.py push <milestone-branch>`).
3. **Delete** `.workflow/release-check/`.
4. **Release.** Dispatch `release-milestone`. If it stops partway, report why; invoking `/release-check` again finds the record commit and resumes it.

## Rules

- The user's only gates are a real design pick, a stop the loop cannot get past, and the release question. Findings are never presented for approval.
- The bar decides what is fixed. Never a fixed number of findings, never a finding without a named harm.
- The step that finds is never the step that fixes: the fix step is a fresh run that may reject.
- A hunt's breaks and experiments happen in the copy only. A fix step breaks the code in the repository only to prove its new test, and takes it out before the commit.
- Never resolve a merge conflict on the user's behalf. Hooks always run, and nothing is ever forced.

## Output

```
Release check: <running | ready | needs you: <what>>
You could notice: <one line each | nothing>
Your pick: <questions with a recommendation | none>
Proved: <n> rules broken on purpose, tests noticed <a>, now <b>
Next: <wait | try the lines above | the release question>
```

## Edges

| Situation | Action |
|---|---|
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| A look finds nothing | The script marks its fix done and goes on |
| A usage limit, a cut-off run, a closed session, a shutdown | The loop waits, retries, or resumes from disk |
| A step reaches the turn cap, or a finding is `blocked` | The loop writes the handoff note and stops |
| The scripted checks fail | The loop runs `checks-fix`, then the checks again; after 3 failed rounds it stops |
| A commit lands after the checks passed | The checks run again for the new commit |
| A finding appears in two looks | The later fix step finds it already done: `rejected — already fixed` |
| The user does not say yes | Stop. Invoking again asks again |

## Template — plan.md

The loop reads the look lines; keep their shape exactly.

```markdown
# Release check — Milestone [nn]: [Title]

## Looks

- [ ] duplication looked — [ ] fixed
- [ ] docs looked — [ ] fixed
- [ ] decisions looked — [ ] fixed
- [ ] hunt-[name] looked — [ ] fixed — [System], [System]
```

## Template — [look].md

The status is the last `Status:` in a finding.

```markdown
# [look]

- F1 [bug | test | duplication | docs | decision | gap] `<file>:<line>` — <what is wrong> — harm: <who is hurt, and how> — seen by: <what was run or read>. Status: open

## Breaks   (hunts only)

- <the rule> — `<file>`: <the break> — noticed | not noticed (F<n>)

## Out of scope

- <item> — <why it is not for this check>
```

Status values: `open | done <hash> | rejected — <why> | needs decision — <question, and the recommendation> | blocked — <what was tried>`

## Template — handoff-note.md

```markdown
# Handoff note — <step-id>

Status: Blocked — <reason in one line>

## What failed, and what was tried

## Needed from the user

## Fix direction from the user
```
