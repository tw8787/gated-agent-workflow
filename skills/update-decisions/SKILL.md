---
name: update-decisions
model: sonnet
description: "Records one game decision in docs/decisions.md — a new entry, or a new entry that replaces an earlier one (the old entry is deleted and every link to it repointed). Use when planning-session dispatches it after a pick becomes a decision, or when user-review dispatches it for a Major update that changes a decision. Not for workflow rules or releases (never recorded in the log), recording a pick that does not pass the threshold, writing a spec, or updating the state."
user-invocable: false
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Edit
  - Bash(git status *)
  - Bash(git branch *)
---

# update-decisions

## Trigger

The `planning-session` skill dispatches this skill when a pick becomes a decision, as it is decided. The `user-review` skill dispatches it when feedback changes a decision, before dispatching `write-spec` for a Major update. Nothing else dispatches it: a workflow rule lives in the workflow, and a release is recorded in its milestone document.

## Objective

Record one game decision in `docs/decisions.md`. The log holds only decisions in force: a new decision becomes a new entry, and a decision that changes an earlier one becomes a new entry that replaces it — the old entry is deleted, and every link to it is repointed. Nothing else. The dispatching skill commits.

## Context

The decision is in the session context: its title, the decision itself, why it was made (including what was given up), the rejected options a future session could plausibly re-propose (if any), and the decision it replaces (if any).

1. `docs/decisions.md` — the log. Read the index at the top: the highest number ever used, and whether the decision is already recorded. Read the entry being replaced, if any.
2. `.workflow/state.md` — the current node. This skill runs while Current node is `Planning Session` or `User Review`.
3. For a replacement: `docs/documentation/`, `docs/system-map.md`, and the log itself — searched with Grep for links to the replaced entry's anchor.

## Process

### 1. Guard and threshold

Stop and report, if any of these is true:

- No decision in context, or it is missing its title, its decision, or its why.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
- It is not a game decision. A workflow rule (the branch model, versioning, a release, the cycle's steps, critics, loops, gates) is never recorded in the log.
- It fails the threshold: it is easy to reverse (one commit, nothing else changes), or a future session changing this code would not need it to avoid a mistake. It belongs in the spec or the Documentation instead. A pick that drops or contradicts a MUST or MUST NOT line of the feature or the milestone always passes the threshold.
- It is already recorded: an entry in force makes the same decision.

### 2. Assign the next number

The index's first line states the highest decision number ever used (`Highest number used: Decision NNN.`). The new entry takes that number plus 1, zero-padded to three digits. Numbers are never reused, even after an entry is deleted. Update the line. If the line is missing (a log not yet migrated to this format), take the highest number in the index, add 1, and add the line.

### 3. Write the entry

Append the entry at the bottom of `docs/decisions.md`, from the template below. Ten lines or less, not counting blank lines.

- **Decision.** What was decided, affirmatively, in active voice, in one to three sentences, complete without opening anything else.
- **Why.** Why this option, and what was given up for it, in one to three sentences.
- **Rejected.** Only an alternative a future session could plausibly re-propose, or fall into without noticing, with why it lost, in one sentence each. Leave the part out when there is none.
- Name systems and concepts, not file paths. Link only up the knowledge flow: to another entry, the feature, the milestone, or the brainstorm. Never to the Documentation, the System Map, the spec, the task list, a task, or `.workflow/`. Never name a task.
- Active voice, present tense, plain English, the canonical vocabulary (projectile, ability, HP, character, role, monster). No pack or vendor names: state the kind of source.

### 4. Replace an earlier entry, if this one replaces it

1. Delete the old entry and its index row.
2. Grep `docs/documentation/`, `docs/system-map.md`, and `docs/decisions.md` for the old entry's anchor (`#decision-nnn-`). Repoint every link to the new entry's anchor, with the Edit tool. The docs sync test fails on a link left pointing at a deleted anchor.
3. A decision that no longer applies and that nothing replaced is deleted the same way, with every link removed or repointed.

### 5. Update the index

Add a row for the new entry: Decision, Title, Date. Every row is a decision in force; there is no status column.

### 6. Report

Report the number, the title, and, for a replacement, the deleted entry and every file whose links were repointed. The dispatching skill commits `docs/decisions.md` and any repointed Documentation, on the feature branch.

## Rules

- The log holds game decisions in force, and nothing else. Git keeps the history of a replaced entry.
- Never edit an entry's decision in place: a changed decision is a new entry with a new number and date. A fix that does not change the decision (a typo, a stale name, a broken link) is edited in place.
- Numbers are never reused. The highest-number line in the index guards that.
- Files are written with the Write and Edit tools only.
- This skill records; the dispatching skill commits.

## Edges

| Scenario | Action |
|---|---|
| A workflow rule, a release, or the branch model | Not a log entry. Stop and say where it belongs: the workflow, or the milestone document |
| Easy to reverse, or no future session would need it | Not a log entry: it lives in the spec or the Documentation |
| Replaces an earlier entry | Delete the old entry and its row; repoint every link in the Documentation, the System Map, and the log |
| A link to the old entry is in a file this skill cannot repoint | Stop and report it; never leave a dangling link |
| Already recorded | Stop and report the existing entry |

## Template

```markdown
## Decision NNN: [Title]

**Date:** YYYY-MM-DD

**Decision.** [What was decided, affirmatively, in active voice, in one to three sentences.]

**Why.** [Why this option, and what was given up for it, in one to three sentences.]

**Rejected.** [Optional. Only an alternative a future session could plausibly re-propose.]

- **[Option name]:** [Why it lost, in one sentence.]
```
