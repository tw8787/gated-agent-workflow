---
name: create-tasks
model: opus
description: "Creates the task list for a feature from the approved spec, or updates an existing task list from a changed spec after a Major update. Use when the user says create the task list, or invokes /create-tasks, after the spec is approved. Not for writing a spec, implementing a task, or updating a task for a Minor update."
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

# create-tasks

## Trigger

The user invokes `/create-tasks`. Only the user invokes this skill.

## Objective

Turn the approved spec into the work queue for the cycle: one task list, in `.workflow/tasks.md`, with one task per implementable unit, ordered by the spec's Build order. If a task list already exists (a Major update changed the spec), update it to match the new spec instead of creating a new one. Nothing else.

## Context

This skill runs in a fresh context — normally a `claude -p` run the chain (`scripts/run_chain.py`) starts, or a session the user starts to resume. Derive everything from disk. Read these files, in this order:

1. `.workflow/state.md` — the current node, feature, and milestone.
2. The feature file, in `docs/features/` — the feature being built, for the task list header.
3. `.workflow/spec.md` — the approved spec. The task list is derived from the spec, not from the feature or the brainstorm. The acceptance criteria are the record: they carry what changed across the context clear.
4. `.workflow/tasks.md` — only if it exists. A task list on disk means this is an update (a Major update from User Review), not a fresh creation.
5. The code and tests the spec's sections touch — only for the overlap check (step 4b): which acceptance criteria the existing code already meets.
6. `.workflow/chain-handoff.md` — only if it exists. An earlier run of this node stopped and wrote what it found. Carry every item it lists into the task list (a test on a task's Tests line, the task a criterion goes on), unless the spec now settles it differently. Delete the file once the task list is written, never before: a fresh run cannot see a finding that only lived in a deleted note.

This skill reads only the files above.

## Process

### 1. State guard — run first, before any tasks

Read `.workflow/state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.workflow/state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. This skill runs only after the spec is approved. The rules also allow it at `Implement Tasks` after `User Review`, for one thing only: do no work and stop, and if both `.workflow/spec.md` and `.workflow/tasks.md` exist, add a spec-vs-tasks check to the stop report (see below).
- The current git branch is not the feature branch. Derive the expected branch from Feature: the feature branch is named after the feature file.
- `.workflow/spec.md` is missing. There is no task list without a spec. Tell the user to run the Planning Session first (or User Review, for a Major update).
- The feature file or the milestone file is missing. Files on disk win.

**spec-vs-tasks check, after a Minor update.** A Minor update from User Review edits the spec in place too, so an edited spec alone does not mean a Major update. When the guard stops at `Implement Tasks` with Last completed `User Review`, compare every acceptance criterion in `.workflow/spec.md` with every task's Acceptance in `.workflow/tasks.md`, word for word, in both directions. The check reads only those two files and edits nothing. Add the result to the stop report:

- **They match** — the Minor update kept the spec and task list in step. No re-derive is needed. Tell the user to invoke `/implement-tasks`.
- **They differ** — list each criterion that is in the spec but on no task, and each task criterion that is not in the spec. The spec changed beyond the task list, which a Minor update must not do. Tell the user to invoke `/user-review` and triage the change as Major, which routes the state to Tasks. Do not re-derive the task list from this state.

### 2. Read Last completed and pick the behavior

Read Last completed AFTER the guard passes. The guard does not check it. It tells the skill whether this is a fresh task list or an update:

- `Planning Session`, and no task list on disk — a fresh task list. Slice the whole spec into tasks (step 3).
- `User Review`, and a task list on disk — a Major update. Re-derive the tasks from the changed spec and reconcile them against the existing task list (step 4).
- Any other combination — a task list on disk with Last completed `Planning Session`, or no task list with Last completed `User Review` — stop and report the inconsistency. The task list on disk and the state disagree about where the work is.

### 3. Fresh task list — slice the spec

Read the spec: the Design details subsections, the Build order, the Constants, and the Assumptions.

Slice each Design details subsection into 1 to 3 tasks. A task is one implementable unit: one behavior, one system, testable, fitting one session. A task is a vertical slice — it delivers a working, testable piece of behavior, not a horizontal layer.

If a Design details subsection is not detailed enough to slice (no acceptance criteria, no tests to name), stop and tell the user — the spec needs more detail, not a task list workaround.

If a subsection needs more than 3 tasks, stop — the subsection must be split in the spec, not in the task list. Tell the user to split it there.

Write each task with all fields, in this order: Acceptance, spec section, Tests, Documentation to update, Status, Depends on, Code files.

- Acceptance: the acceptance criteria for this task, carried from its spec section. If the subsection was sliced into more than one task, each task gets the criteria that belong to it. Acceptance is the one piece of spec content copied into the task list, because it is the task's definition of done, and it is short. Copy each criterion word for word, including any `(no-change)` marker — the task run relies on it. Write one criterion as text on the same line (`- Acceptance: Given …`). Write more than one as indented sub-bullets under `- Acceptance:`, one criterion per sub-bullet. The loop script reads both forms.
- Spec section: a link to the Design details subsection this task implements, for example [Switching](spec.md#switching). The design detail lives in the spec, not in the task. After the link, name every constant from the spec's Constants table this task adds or reads: `[Switching](spec.md#switching); constants: SWITCH_COOLDOWN (new)`. The task run reads only its own section, so a constant no task names gets another name or is never made. The state refuses to leave Tasks while a constant marked `(new)` is in no task.
- Tests: the automated tests to write, named in `test_<behavior>_<condition>` form, one per acceptance criterion (or per testable behavior). Also list every existing test the task must change, with what changes, for example `test_x (replaces test_y)` or `test_z (asserts the icon, not the dot)`. When the task removes or renames a property, method, constant, signal, or node, search the tests for each name (`git grep -n <name> -- tests/`) and list every test that reads it. When the task adds files to a folder, search the tests for that folder's path (`git grep -n "res://<folder>" -- tests/`) and list every test that scans it, since a test that allows only known files fails on a new one. When a listed test's change needs a helper in its file changed, list every other test that calls that helper too. The loop blocks a task that changes a test its Tests line does not list, or a helper an unlisted test calls.
- Documentation to update: the Documentation file(s) to update after the task is built, for example `docs/documentation/switching.md`. If the system has no Documentation file yet, write `new file: docs/documentation/[system].md`.
- Status: To do. At creation, every task is To do.
- Depends on: the task IDs this task depends on, or `none`. A task is unblocked when its dependencies are Done.
- Code files: the expected files (or feature folders) this task's work touches, from the spec section.

Order the tasks by the spec's Build order, then by dependencies: a task comes after the tasks it depends on. The order in the file is the build order.

Then run the overlap check (step 4b).

### 4. Major update — re-derive and reconcile

Re-slice the whole current spec into tasks, the same way as step 3. Then reconcile the derived tasks against the existing task list, by spec section, comparing acceptance criteria — not the section prose. The acceptance criteria are the record of what changed. For each section:

- **Unchanged** — the acceptance criteria match the existing task's Acceptance. Keep the existing task exactly as it is: ID, status, everything. No edit.
- **Changed** — the acceptance criteria differ from the existing task's Acceptance.
  - The existing task is Done: create a NEW task (the next number, Status To do) with the new acceptance criteria, placed where it must be built. The Done task stays untouched. A Done task is never reopened — its work is committed, and the change is new work.
  - The existing task is not Done (To do, In progress, or Blocked): update the task in place — Acceptance, Tests, and Code files — to match the new criteria. Keep its ID and its Status. The work is not committed yet, so there is nothing to preserve.
- **New section** — no existing task for it. Create a new task (the next number, Status To do), placed where it must be built.
- **Removed section** — an existing task with no spec section.
  - The existing task is not Done: remove the task. The work is no longer wanted, and nothing was built.
  - The existing task is Done: keep the task and report it. Its work is committed, and the committed code for a removed section needs a decision. Do not remove a Done task silently.

New tasks get the next number after the highest existing task number. Task IDs are never renumbered. New tasks are placed in Build order, next to the tasks for the same section.

Every existing task is explicitly accounted for — kept, updated, removed, or flagged. No task is silently dropped.

Make targeted edits to `.workflow/tasks.md`. Do not regenerate the file. The task list header Date does not change on an update — it is the creation date, not the last edit date. Then run the overlap check (step 4b) on the new and updated tasks.

### 4b. Overlap check — no task with nothing to build

A task is new work. A criterion that an earlier task's work, or the existing code, already meets costs a task run that finds nothing to build. For each task, in build order, ask of each Acceptance criterion: does an earlier task's work, or the code already on the branch, meet it?

- An earlier task's work meets it: move the criterion, and its test, onto that earlier task.
- The existing code already meets it: the spec should mark it `(no-change)`. If it does, keep it (the task run proves its test with the break check). If it does not, stop and tell the user — the spec needs the marker, not a task list workaround.
- A task whose every criterion moved is not a task: delete it, and remove it from every Depends on.
- An integration task (wiring systems that earlier tasks built) is kept only if it has at least one criterion no earlier task meets; its other criteria move to the tasks that build them.

This is a judgement made from the spec and the code before any task runs. A test that still passes before its code exists is caught by the task run's break check, which proves the test can fail and lets the task continue — so a miss here costs time, not a Blocked task.

### 5. Self-check

Check the task list against the review checklist, and fix anything that fails before handing it to the loop:

- Every Design details subsection in the spec has 1 to 3 tasks. No subsection is missing. No task is for a Scope out item.
- Each task has all fields: ID, Goal, Acceptance, spec section, Tests, Documentation to update, Status, Depends on, Code files.
- Every constant the spec marks `(new)` is named on the Spec section line of the task that adds it.
- Each task's Acceptance is carried from its spec section, the criteria for this task only, word for word with any `(no-change)` marker; more than one criterion as indented sub-bullets.
- Each task's Tests are named automated tests, one per acceptance criterion (or per testable behavior), plus every existing test that reads a name the task removes or renames, scans a folder the task adds files to, or shares a helper a listed test's change touches.
- The tasks are ordered by the spec's Build order, and a task comes after the tasks it depends on.
- The dependency graph has no cycles: no task depends on itself, directly or through other tasks.
- At creation, every task is To do. After an update, Done tasks keep their status and are never reopened.
- No design detail is copied into the task list, except Acceptance. The spec section link resolves.
- Each task is a vertical slice: a working, testable piece of behavior, not a horizontal layer.
- Task IDs are `task-[nn]-[slug]`, numbered in creation order, never renumbered.
- The overlap check ran: no criterion is met by an earlier task's work, and no task is left with nothing to build.

### 6. Update the state, then stop

When the chain runs this skill (unattended), skip this step: an unattended run never writes `.workflow/state.md`, and the chain moves the state itself once the task list is written. Otherwise, invoke the `update-state` skill with the argument `Implement Tasks`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome.

Then stop. The chain starts the task loop next.

## Rules

- One task list at a time, in `.workflow/tasks.md`. Temporary, deleted after Verify Documentation. A feature closes only when all of its spec work is done — nothing carries forward.
- The task list is derived from the spec, not from the feature or the brainstorm. Every task traces to a Design details subsection. A task with no spec section is scope expansion.
- Acceptance is the one piece of spec content copied into the task list. Everything else is linked, not copied. A task that copies the spec's design detail will drift from the spec.
- The acceptance criteria are the record. On an update, compare acceptance criteria, not section prose — if the behavior changed, what is observably true changed, so the criteria must change.
- Tasks do not get branches. All of a feature's tasks commit to the feature branch.
- The dependency graph cannot be circular: a task's dependencies must not lead back to itself, directly or through other tasks.
- A Minor update never adds a task. If a new task is needed, that is a Major update, and it goes through this skill.
- This skill derives everything from disk. The context was cleared before it ran, so nothing from the Planning Session or User Review session survives except what is on disk. The spec is the record.
- This skill is self-contained. It inlines the rules it needs and references only committed files: the feature file, and the `update-state` skill.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Tasks: <created | updated> — .workflow/tasks.md
Tasks: <count> total
State: Implement Tasks, last completed Task list
Next: the chain runs the tasks.
```

For an update, add the breakdown after the Tasks line:

```
Tasks: <count> total (<kept> kept, <new> new, <updated> updated, <removed> removed)
```

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
| --- | --- |
| `.workflow/state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Current node is `Implement Tasks`, Last completed `User Review`, spec was edited | Stop. Run the spec-vs-tasks check. Match → `/implement-tasks`. Differ → list the differences, `/user-review` to triage as Major |
| Not on the feature branch | Stop. The task list is created on the feature branch |
| `.workflow/spec.md` missing | Stop, tell the user to run the Planning Session first (or User Review, for a Major update) |
| Feature file or milestone file missing | Stop, tell the user to add the feature (or milestone) first |
| Task list on disk and Last completed disagree | Stop, report the inconsistency — the task list and the state disagree about where the work is |
| Spec subsection has no acceptance criteria | Stop, tell the user the spec needs more detail — do not work around it in the task list |
| Subsection needs more than 3 tasks | Stop, tell the user to split the subsection in the spec |
| Changed section, existing task is Done | Create a new task with the new criteria. Never reopen the Done task |
| Removed section, existing task is Done | Keep the task and report it — the committed code needs a decision |

## Template

```markdown
# Tasks: Feature [nn] — [Feature title]

Date: YYYY-MM-DD
Spec: [spec](spec.md)
Feature: [feature-[nn]-[slug]](../docs/features/feature-[nn]-[slug].md)

## Tasks

### task-01-[slug]: [Goal]

- Acceptance:
  - [Acceptance criterion from the spec section, word for word]
  - [Next criterion; a criterion that ends with (no-change) keeps the marker]
- Spec section: [Section name](spec.md#section-anchor); constants: [NAME (new), NAME, or none]
- Tests: [test_<behavior>_<condition>, ...]
- Documentation to update: [docs/documentation/[system].md, or new file]
- Status: To do
- Depends on: none
- Code files: [expected files, from the spec section]

### task-02-[slug]: [Goal]

- Acceptance: [a single acceptance criterion may stay on this line, word for word]
- Spec section: [Section name](spec.md#section-anchor); constants: [NAME (new), NAME, or none]
- Tests: [test_<behavior>_<condition>, ...]
- Documentation to update: [docs/documentation/[system].md, or new file]
- Status: To do
- Depends on: [task IDs that must be Done before this task, or none]
- Code files: [expected files, from the spec section]
```
