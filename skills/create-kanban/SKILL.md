---
name: create-kanban
model: opus
description: "Creates the kanban for a scope from the approved PRD, or updates an existing kanban from a changed PRD after a Major update. Use when the user says create the kanban, or invokes /create-kanban, after the PRD is approved. Not for writing a PRD, implementing a card, or updating a card for a Minor update."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
---

# create-kanban

## Trigger

The user invokes `/create-kanban`. Only the user invokes this skill.

## Objective

Turn the approved PRD into the work queue for the cycle: one kanban, in `current/kanban.md`, with one card per implementable unit, ordered by the PRD's Build order. If a kanban already exists (a Major update changed the PRD), update it to match the new PRD instead of creating a new one. Nothing else.

## Context

This skill runs in a fresh context — normally a `claude -p` run the chain (`scripts/run_chain.py`) starts, or a session the user starts to resume. Derive everything from disk. Read these files, in this order:

1. `.state.md` — the current node, scope, and milestone.
2. The scope file, in `docs/scopes/` — the scope being built, for the kanban header.
3. `current/prd.md` — the approved PRD. The kanban is derived from the PRD, not from the scope or the brainstorm. The acceptance criteria are the record: they carry what changed across the context clear.
4. `current/kanban.md` — only if it exists. A kanban on disk means this is an update (a Major update from User Review), not a fresh creation.
5. The code and tests the PRD's sections touch — only for the overlap check (step 4b): which acceptance criteria the existing code already meets.
6. `current/chain-handoff.md` — only if it exists. An earlier run of this node stopped and wrote what it found. Carry every item it lists into the kanban (a test on a card's Tests line, the card a criterion goes on), unless the PRD now settles it differently. Delete the file once the kanban is written, never before: a fresh run cannot see a finding that only lived in a deleted note.

This skill reads only the files above.

## Process

### 1. State guard — run first, before any cards

Read `.state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. This skill runs only after the PRD is approved. The rules also allow it at `Implement Cards` after `User Review`, for one thing only: do no work and stop, and if both `current/prd.md` and `current/kanban.md` exist, add a PRD-vs-kanban check to the stop report (see below).
- The current git branch is not the scope branch. Derive the expected branch from Scope: the scope branch is named after the scope file.
- `current/prd.md` is missing. There is no kanban without a PRD. Tell the user to run the Planning Session first (or User Review, for a Major update).
- The scope file or the milestone file is missing. Files on disk win.

**PRD-vs-kanban check, after a Minor update.** A Minor update from User Review edits the PRD in place too, so an edited PRD alone does not mean a Major update. When the guard stops at `Implement Cards` with Last completed `User Review`, compare every acceptance criterion in `current/prd.md` with every card's Acceptance in `current/kanban.md`, word for word, in both directions. The check reads only those two files and edits nothing. Add the result to the stop report:

- **They match** — the Minor update kept the PRD and kanban in step. No re-derive is needed. Tell the user to invoke `/implement-cards`.
- **They differ** — list each criterion that is in the PRD but on no card, and each card criterion that is not in the PRD. The PRD changed beyond the kanban, which a Minor update must not do. Tell the user to invoke `/user-review` and triage the change as Major, which routes the state to Kanban. Do not re-derive the kanban from this state.

### 2. Read Last completed and pick the behavior

Read Last completed AFTER the guard passes. The guard does not check it. It tells the skill whether this is a fresh kanban or an update:

- `Planning Session`, and no kanban on disk — a fresh kanban. Slice the whole PRD into cards (step 3).
- `User Review`, and a kanban on disk — a Major update. Re-derive the cards from the changed PRD and reconcile them against the existing kanban (step 4).
- Any other combination — a kanban on disk with Last completed `Planning Session`, or no kanban with Last completed `User Review` — stop and report the inconsistency. The kanban on disk and the state disagree about where the work is.

### 3. Fresh kanban — slice the PRD

Read the PRD: the Design details subsections, the Build order, the Constants, and the Assumptions.

Slice each Design details subsection into 1 to 3 cards. A card is one implementable unit: one behavior, one system, testable, fitting one session. A card is a vertical slice — it delivers a working, testable piece of behavior, not a horizontal layer.

If a Design details subsection is not detailed enough to slice (no acceptance criteria, no tests to name), stop and tell the user — the PRD needs more detail, not a kanban workaround.

If a subsection needs more than 3 cards, stop — the subsection must be split in the PRD, not in the kanban. Tell the user to split it there.

Write each card with all fields, in this order: Acceptance, PRD section, Tests, Documentation to update, Status, Depends on, Code files.

- Acceptance: the acceptance criteria for this card, carried from its PRD section. If the subsection was sliced into more than one card, each card gets the criteria that belong to it. Acceptance is the one piece of PRD content copied into the kanban, because it is the card's definition of done, and it is short. Copy each criterion word for word, including any `(no-change)` marker — the card run relies on it. Write one criterion as text on the same line (`- Acceptance: Given …`). Write more than one as indented sub-bullets under `- Acceptance:`, one criterion per sub-bullet. The loop script reads both forms.
- PRD section: a link to the Design details subsection this card implements, for example [Switching](prd.md#switching). The design detail lives in the PRD, not in the card.
- Tests: the automated tests to write, named in `test_<behavior>_<condition>` form, one per acceptance criterion (or per testable behavior). Also list every existing test the card must change, with what changes, for example `test_x (replaces test_y)` or `test_z (asserts the icon, not the dot)`. When the card removes or renames a property, method, constant, signal, or node, search the tests for each name (`git grep -n <name> -- tests/`) and list every test that reads it. When the card adds files to a folder, search the tests for that folder's path (`git grep -n "res://<folder>" -- tests/`) and list every test that scans it, since a test that allows only known files fails on a new one. When a listed test's change needs a helper in its file changed, list every other test that calls that helper too. The loop blocks a card that changes a test its Tests line does not list, or a helper an unlisted test calls.
- Documentation to update: the Documentation file(s) to update after the card is built, for example `docs/documentation/switching.md`. If the system has no Documentation file yet, write `new file: docs/documentation/[system].md`.
- Status: To do. At creation, every card is To do.
- Depends on: the card IDs this card depends on, or `none`. A card is unblocked when its dependencies are Done.
- Code files: the expected files (or feature folders) this card's work touches, from the PRD section.

Order the cards by the PRD's Build order, then by dependencies: a card comes after the cards it depends on. The order in the file is the build order.

Then run the overlap check (step 4b).

### 4. Major update — re-derive and reconcile

Re-slice the whole current PRD into cards, the same way as step 3. Then reconcile the derived cards against the existing kanban, by PRD section, comparing acceptance criteria — not the section prose. The acceptance criteria are the record of what changed. For each section:

- **Unchanged** — the acceptance criteria match the existing card's Acceptance. Keep the existing card exactly as it is: ID, status, everything. No edit.
- **Changed** — the acceptance criteria differ from the existing card's Acceptance.
  - The existing card is Done: create a NEW card (the next number, Status To do) with the new acceptance criteria, placed where it must be built. The Done card stays untouched. A Done card is never reopened — its work is committed, and the change is new work.
  - The existing card is not Done (To do, In progress, or Blocked): update the card in place — Acceptance, Tests, and Code files — to match the new criteria. Keep its ID and its Status. The work is not committed yet, so there is nothing to preserve.
- **New section** — no existing card for it. Create a new card (the next number, Status To do), placed where it must be built.
- **Removed section** — an existing card with no PRD section.
  - The existing card is not Done: remove the card. The work is no longer wanted, and nothing was built.
  - The existing card is Done: keep the card and report it. Its work is committed, and the committed code for a removed section needs a decision. Do not remove a Done card silently.

New cards get the next number after the highest existing card number. Card IDs are never renumbered. New cards are placed in Build order, next to the cards for the same section.

Every existing card is explicitly accounted for — kept, updated, removed, or flagged. No card is silently dropped.

Make targeted edits to `current/kanban.md`. Do not regenerate the file. The kanban header Date does not change on an update — it is the creation date, not the last edit date. Then run the overlap check (step 4b) on the new and updated cards.

### 4b. Overlap check — no card with nothing to build

A card is new work. A criterion that an earlier card's work, or the existing code, already meets costs a card run that finds nothing to build. For each card, in build order, ask of each Acceptance criterion: does an earlier card's work, or the code already on the branch, meet it?

- An earlier card's work meets it: move the criterion, and its test, onto that earlier card.
- The existing code already meets it: the PRD should mark it `(no-change)`. If it does, keep it (the card run proves its test with the break check). If it does not, stop and tell the user — the PRD needs the marker, not a kanban workaround.
- A card whose every criterion moved is not a card: delete it, and remove it from every Depends on.
- An integration card (wiring systems that earlier cards built) is kept only if it has at least one criterion no earlier card meets; its other criteria move to the cards that build them.

This is a judgement made from the PRD and the code before any card runs. A test that still passes before its code exists is caught by the card run's break check, which proves the test can fail and lets the card continue — so a miss here costs time, not a Blocked card.

### 5. Self-check

Check the kanban against the review checklist, and fix anything that fails before handing it to the loop:

- Every Design details subsection in the PRD has 1 to 3 cards. No subsection is missing. No card is for a Scope out item.
- Each card has all fields: ID, Goal, Acceptance, PRD section, Tests, Documentation to update, Status, Depends on, Code files.
- Each card's Acceptance is carried from its PRD section, the criteria for this card only, word for word with any `(no-change)` marker; more than one criterion as indented sub-bullets.
- Each card's Tests are named automated tests, one per acceptance criterion (or per testable behavior), plus every existing test that reads a name the card removes or renames, scans a folder the card adds files to, or shares a helper a listed test's change touches.
- The cards are ordered by the PRD's Build order, and a card comes after the cards it depends on.
- The dependency graph has no cycles: no card depends on itself, directly or through other cards.
- At creation, every card is To do. After an update, Done cards keep their status and are never reopened.
- No design detail is copied into the kanban, except Acceptance. The PRD section link resolves.
- Each card is a vertical slice: a working, testable piece of behavior, not a horizontal layer.
- Card IDs are `card-[nn]-[slug]`, numbered in creation order, never renumbered.
- The overlap check ran: no criterion is met by an earlier card's work, and no card is left with nothing to build.

### 6. Update the state, then stop

When the chain runs this skill (unattended), skip this step: an unattended run never writes `.state.md`, and the chain moves the state itself once the kanban is written. Otherwise, invoke the `update-state` skill with the argument `Implement Cards`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome.

Then stop. The chain starts the agentic loop next.

## Rules

- One kanban at a time, in `current/kanban.md`. Temporary, deleted after Verify Documentation. A scope closes only when all of its PRD work is done — nothing carries forward.
- The kanban is derived from the PRD, not from the scope or the brainstorm. Every card traces to a Design details subsection. A card with no PRD section is scope expansion.
- Acceptance is the one piece of PRD content copied into the kanban. Everything else is linked, not copied. A card that copies the PRD's design detail will drift from the PRD.
- The acceptance criteria are the record. On an update, compare acceptance criteria, not section prose — if the behavior changed, what is observably true changed, so the criteria must change.
- Cards do not get branches. All of a scope's cards commit to the scope branch.
- The dependency graph cannot be circular: a card's dependencies must not lead back to itself, directly or through other cards.
- A Minor update never adds a card. If a new card is needed, that is a Major update, and it goes through this skill.
- This skill derives everything from disk. The context was cleared before it ran, so nothing from the Planning Session or User Review session survives except what is on disk. The PRD is the record.
- This skill is self-contained. It inlines the rules it needs and references only committed files: the scope file, and the `update-state` skill.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Kanban: <created | updated> — current/kanban.md
Cards: <count> total
State: Implement Cards, last completed Kanban
Next: the chain runs the cards.
```

For an update, add the breakdown after the Cards line:

```
Cards: <count> total (<kept> kept, <new> new, <updated> updated, <removed> removed)
```

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
| --- | --- |
| `.state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Current node is `Implement Cards`, Last completed `User Review`, PRD was edited | Stop. Run the PRD-vs-kanban check. Match → `/implement-cards`. Differ → list the differences, `/user-review` to triage as Major |
| Not on the scope branch | Stop. The kanban is created on the scope branch |
| `current/prd.md` missing | Stop, tell the user to run the Planning Session first (or User Review, for a Major update) |
| Scope file or milestone file missing | Stop, tell the user to add the scope (or milestone) first |
| Kanban on disk and Last completed disagree | Stop, report the inconsistency — the kanban and the state disagree about where the work is |
| PRD subsection has no acceptance criteria | Stop, tell the user the PRD needs more detail — do not work around it in the kanban |
| Subsection needs more than 3 cards | Stop, tell the user to split the subsection in the PRD |
| Changed section, existing card is Done | Create a new card with the new criteria. Never reopen the Done card |
| Removed section, existing card is Done | Keep the card and report it — the committed code needs a decision |

## Template

```markdown
# Kanban: Scope [nn] — [Scope title]

Date: YYYY-MM-DD
PRD: [prd](prd.md)
Scope: [scope-[nn]-[slug]](../docs/scopes/scope-[nn]-[slug].md)

## Cards

### card-01-[slug]: [Goal]

- Acceptance:
  - [Acceptance criterion from the PRD section, word for word]
  - [Next criterion; a criterion that ends with (no-change) keeps the marker]
- PRD section: [Section name](prd.md#section-anchor)
- Tests: [test_<behavior>_<condition>, ...]
- Documentation to update: [docs/documentation/[system].md, or new file]
- Status: To do
- Depends on: none
- Code files: [expected files, from the PRD section]

### card-02-[slug]: [Goal]

- Acceptance: [a single acceptance criterion may stay on this line, word for word]
- PRD section: [Section name](prd.md#section-anchor)
- Tests: [test_<behavior>_<condition>, ...]
- Documentation to update: [docs/documentation/[system].md, or new file]
- Status: To do
- Depends on: [card IDs that must be Done before this card, or none]
- Code files: [expected files, from the PRD section]
```
