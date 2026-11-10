---
name: update-decisions
model: sonnet
description: "Records one decision in docs/decisions.md — a new entry, or a superseding entry that changes a locked decision. Use when planning-session dispatches it after a pick becomes a decision, when user-review dispatches it for a Major update that changes a locked decision, or when release-milestone dispatches it to record the release decision. Not for recording a pick that does not pass the decision threshold, writing a PRD, creating a kanban, or updating the state."
user-invocable: false
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Bash(git status *)
  - Bash(git branch *)
---

# update-decisions

## Trigger

The `planning-session` skill dispatches this skill when a pick becomes a decision, as it is decided. The `user-review` skill dispatches it when feedback changes a locked decision, before dispatching `write-prd` for a Major update. The `release-milestone` skill dispatches it when the milestone is complete, to record the release decision. Only `planning-session`, `user-review`, and `release-milestone` dispatch it. Claude never invokes it on its own. The user never invokes it directly.

## Objective

Record one decision in `docs/decisions.md`. A new decision becomes a new entry. A decision that changes a locked decision becomes a new entry that supersedes the old one. Nothing else.

## Context

The decision is in the session context: its title, the context (why it was needed), the decision itself, its consequences (what changes if it is wrong), and the rejected options (the alternatives considered and why they lost). If it changes a locked decision, the decision it supersedes is in context. This skill reads the context, not a separate handoff. Read these files before writing:

1. `docs/decisions.md` — the log. Read the index at the top for the next free number and to check whether the decision is already recorded, and read the entry being superseded (if any).
2. `.state.md` — the current node, scope, and milestone. This skill runs while Current node is `Planning Session` (dispatched by planning-session), `User Review` (dispatched by user-review for a Major update), or `Implementation Done` (dispatched by release-milestone to record the release decision).

## Process

### 1. Guard — run first, before writing

Verify the context, then stop and report if any of these is true:

- `.state.md` is missing, or Current node is not `Planning Session`, `User Review`, or `Implementation Done`. This skill runs only when dispatched by planning-session, user-review, or release-milestone.
- `docs/decisions.md` is missing. This skill records a decision in the log; it does not create the log.
- No decision in context — no title, no context, no decision, no consequences, or no rejected options. A decision without its fields is a guess, not a record. Stop and report it.
- The decision is already recorded in `docs/decisions.md` — the same title, or the same decision. Do not record a duplicate. Stop and report it.
- The decision is a tunable value, a keybinding, or a naming convention. Those live in the PRD, the Input Map, or the coding conventions, not the log. Stop and report it.
- The current git branch is not the scope branch or the milestone branch. Derive the expected branch: the scope branch is named after the scope file (Planning Session or User Review), the milestone branch is named after the milestone file (release-milestone, Implementation Done). Decisions are recorded on the scope branch, or on the milestone branch for a milestone decision. This is an exception to the rule that docs go directly on main.

### 2. Assign the next number

Read the index at the top of `docs/decisions.md`. Take the highest existing number and add 1. Numbers are zero-padded to three digits (`001`, `002`, …) and are never reused, even when an entry is superseded.

### 3. Write the entry

Append the new entry at the bottom of `docs/decisions.md`, after the last entry, using the template below. The Date is the date the decision was made (`YYYY-MM-DD`). The Status is `Accepted`. If it supersedes a locked decision, set `Supersedes: Decision NNN`; if it supersedes nothing, set `Supersedes: —`.

### 4. Wire a supersede, if any

If the new entry supersedes an earlier entry, flip the old entry's Status line to `Superseded by Decision MMM` and add the link. Flipping the Status line is the only in-place edit allowed on an accepted entry. Do not edit the old entry's body. Do not delete it.

### 5. Update the index

Add a row to the index table at the top of the file, using the exact columns: Decision, Title, Status, Date, Supersedes, Superseded by. The Decision column holds `Decision NNN`, for example `Decision 001`. If an entry was superseded, update its row's Status and Superseded by columns.

### 6. Hand back

Report the decision number and title to the dispatching skill, then stop.

## Rules

- One decision per entry. One entry per invocation.
- The dispatching skill applies the decision threshold before invoking this skill: a pick becomes a decision only if it is hard to reverse and someone will need to understand it later. This skill records decisions; it does not decide what counts as one.
- Append-only. Never edit an accepted entry's body. Never delete an entry. Never rewrite a decision after it is Accepted. To change a decision, append a new entry that supersedes it.
- A new entry starts as `Accepted` — there is no proposal stage, because the user approves the pick when they make it.
- Keep the entry short: one page or less, often a few paragraphs. The Context is value-neutral (facts, not advocacy). The Decision is affirmative, in active voice, in one or two sentences. The Consequences include what becomes harder and what was given up, not only the benefits. The Rejected options name at least one alternative, with what it was, why it was considered, and why it was not chosen.
- Link, do not duplicate. If the decision's detail lives in the PRD or the Documentation, the entry links to it; it does not copy it. The entry records the WHY and the rejected options; the PRD and the Documentation record the WHAT.
- This skill is self-contained. It inlines the rules it needs and references only `docs/decisions.md` and `.state.md`.

## Output

Decision recorded: Decision NNN — [Title]

## Edges

| Situation | Action |
| --- | --- |
| Current node is not Planning Session, User Review, or Implementation Done | Stop. This skill runs only when dispatched by planning-session, user-review, or release-milestone |
| `docs/decisions.md` missing | Stop. This skill records a decision in the log; it does not create the log |
| No decision in context | Stop. A decision without its fields is a guess — report it |
| Decision already recorded | Stop. Do not record a duplicate — report it |
| Decision is a tunable value, a keybinding, or a naming convention | Stop. It lives in the PRD, the Input Map, or the coding conventions, not the log |
| Not on the scope branch or the milestone branch | Stop. Decisions are recorded on the scope branch, or on the milestone branch for a milestone decision |
| The new entry supersedes a locked decision | Set `Supersedes: Decision NNN` in the new entry, flip the old entry's Status to `Superseded by Decision MMM`, update both index rows. Do not edit the old entry's body |

## Template

```markdown
## Decision NNN: [Title]

**Date:** YYYY-MM-DD
**Status:** Accepted
**Supersedes:** —

### Context

[The forces at play — the problem, the constraints, what was true when the decision was made. Value-neutral, as facts.]

### Decision

[What was decided, affirmatively, in active voice, in one or two sentences. Why this option over the alternatives.]

### Consequences

- [What becomes easier.]
- [What becomes harder, or what was given up. Be honest about the trade-off.]
- [What we are now committed to, or what we ruled out.]

### Rejected options

- **[Option name]:** [What it was, why it was considered, why it was not chosen.]
- **[Option name]:** [What it was, why it was considered, why it was not chosen.]
```
