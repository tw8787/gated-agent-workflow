---
name: write-spec
model: opus
description: "Writes the spec for a feature from the Planning Session picks and the confirmed summary, or updates an existing spec from User Review feedback for a Major update. Use when planning-session dispatches it after the grill and the shared-understanding confirmation, or when user-review dispatches it for a Major update, to write .workflow/spec.md. Not for running a Planning Session, running the Spec critic, creating a task list, or implementing a task."
user-invocable: false
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
---

# write-spec

## Trigger

The `planning-session` skill dispatches this skill after the grill and the shared-understanding confirmation, to write a fresh spec. The `user-review` skill dispatches it for a Major update, to update an existing spec from the feedback. Only `planning-session` and `user-review` dispatch it.

## Objective

Write `.workflow/spec.md` for one feature, from the Planning Session picks and the confirmed summary, or update an existing spec from User Review feedback for a Major update, following the spec rules. Nothing else.

## Context

The input is the session context: the picks and the confirmed summary (from planning-session) or the feedback (from user-review for a Major update). Read these files before writing:

1. `.workflow/state.md` — the current node, feature, and milestone. This skill runs while Current node is `Planning Session` (dispatched by planning-session) or `User Review` (dispatched by user-review for a Major update).
2. The feature file, in `docs/features/` — the frozen feature this spec implements. Link to it.
3. `docs/decisions.md` — the index, then the entries the feature touches. Link to them. The session's own decisions are not there yet: they are picks in the spec, recorded once the user approves it.
4. The milestone file, in `docs/milestones/` — the milestone this feature belongs to. Link to it.
5. `docs/system-map.md` — the systems already built, so the plan fits the whole game.
6. `.workflow/spec.md` — the picks, in its `## Picks` section. With `Status: draft` it holds nothing else: this is a fresh write. Without that line this is an update (a re-plan, a critic-fail fix, or a Major update from User Review feedback). Edit it in place.

## Process

### 1. Guard — run first, before writing

Verify the context, then stop and report if any of these is true:

- `.workflow/state.md` is missing, or Current node is neither `Planning Session` nor `User Review`. This skill runs only inside a Planning Session (dispatched by planning-session) or a User Review (dispatched by user-review for a Major update).
- The current git branch is not the feature branch. Derive the expected branch from Feature: the feature branch is named after the feature file.
- The feature file or the milestone file is missing. Files on disk win.
- No input in context — neither picks and a confirmed summary (from planning-session) nor feedback (from user-review). A spec without Planning Session picks is a guess, not a plan. Stop and report it.
- A question that would change what is in or out is still open. Open questions go back to the Planning Session. If a question is still open, stop.
- An input is missing, or a link to one is broken. Stop and tell the user.

### 2. Keep the picks

The spec's `## Picks` section holds every answer the user gave, the small ones included. The critics and the triage run in fresh contexts and cannot see the conversation: a pick that is not there comes back to the user as a question. Add any that are missing. When the user answers an open call or changes a pick, edit its bullet. The rest of the spec never says something a pick does not allow.

### 3. Find what the change touches

Before writing, or before updating a subsection, list every existing thing the feature changes, replaces, or removes: a class, a method, a signal, a constant's value, a table, a node other code holds, an input action, a rule the Documentation records as built. For each, Grep the code and the tests for its readers. Read only the matching lines and enough around them to judge.

Put what the search finds in the subsection that causes it:

- each reader that must change or must keep working, and what happens to it; behavior that must stay gets a `(no-change)` criterion;
- each existing test that contradicts the new behavior, by file and test name, with its new expectation. A task may change only the tests it lists, so a test the spec does not name blocks the task;
- the names several subsections share (a class, its file, its public methods and signals), so separate task runs do not invent two.

### 4. Write the spec

If `.workflow/spec.md` does not exist or says `Status: draft`, write the spec from the template below around the picks it holds, and leave the `Status: draft` line out. Otherwise edit it in place with targeted edits — a re-plan updates the changed subsections, a critic-fail fix updates only the failed questions, a Major update from User Review updates the changed subsections per the feedback.

Size each Design details subsection so it slices into 1 to 3 tasks. If a subsection would need more than 3 tasks, it is two subsections. Acceptance criteria become tests: every acceptance criterion in a subsection becomes one behavior, one test. There is no separate question of which subsections get tests — all of them do.

A criterion whose expected outcome is that something stays unchanged (a guard that does nothing, a boundary that leaves a value as it is) ends with the marker `(no-change)`, for example "Given a character at 40 HP, when it is healed by 0 HP, then `hp` stays 40 HP (no-change)." Keep such criteria. Do not drop a criterion because it cannot fail before the code exists — the task run proves a marked test can fail against a deliberate, temporary break of the code instead.

For a Major update, update the acceptance criteria for every behavior that changed. The acceptance criteria state what is observably true when the part is done. If the behavior changed, what is observably true changed, so the acceptance criteria must change. The acceptance criteria are the record of what changed.

Write the header first, then the sections in order. Header is Title, Date, and Purpose only, in that order:

- Title, as a `#` heading, in the form `Spec: Feature [nn] — [Feature title]`, for example `# Spec: Feature 01 — Collision and Switching Prototype`.
- Date: the date the spec was created, in `YYYY-MM-DD` form, not the date of the last edit. Git carries the change history.
- Purpose: one sentence, naming the feature and the player outcome, carried from the feature's Player outcome.

Write only these sections, in this order. Do not add process sections. Process rules belong in `CLAUDE.md` or a workflow document, not in a spec.

1. **Inputs** — the feature (linked), the feature's Done criteria (what done means for this cycle), the decisions used (linked to their `docs/decisions.md` entries by title), the milestone (linked). A pick that changed something from the feature says so in Picks. Do not copy the feature, the decisions, or the brainstorm into the spec. Link to them.
2. **Scope in** — mirrors the feature's Scope in, plus Planning Session refinements. Bulleted list, one thing per bullet, MUST for required things, numbers with units every time. If a thing is a placeholder to tune in playtest, say so in the same bullet and name it in Constants.
3. **Scope out** — mirrors the feature's Scope out, plus anything the Planning Session explicitly deferred. Bulleted list, MUST NOT for things explicitly out. Be explicit about tempting things that are out. If it is not listed as in, and not listed as out, it is ambiguous. List it in one of the two.
4. **Design details** — one subsection per system or behavior, as `###` headings. Each subsection states how that part behaves (what happens, in what order, with what numbers), its edge cases and error states (empty states, failure states, boundary conditions — what happens when the input is missing, the target is dead, the backpack is full, or a value hits its limit), and its acceptance criteria. Acceptance states what is observably true when that part is done. Where a criterion has a condition, write it in Given/When/Then form. Acceptance must not restate the behavior in different words. Behavior, not code. Name the systems, signals, and files the behavior touches. When a behavior depends on an Input Map action, name the action in snake_case, for example `switch_1`. Numbers with units, every time. A number that appears here appears in Constants with its value. Placeholders are marked as placeholders in the same sentence. Link to the coding conventions. A rejected option appears only in Picks.
5. **Constants** — the tunable values for this feature, in a table: constant name, value, unit, and whether it is a placeholder. Each value names the constants file it lives in. Mark each constant this feature adds with `(new)` after its name: the state checks that a task builds each one. Every number in Design details appears here with its value and unit. If a number has no value yet, it is a placeholder, and the table says what would decide it.
6. **Build order** — the order the design subsections are built in, and the dependencies between them. Numbered list, in build order, foundations first. If two subsections are independent, say so. A dependency is a fact about the build, not a wish.
7. **Assumptions and placeholders** — assumptions the spec makes that the Planning Session did not lock, and placeholder values to tune in playtest. Bulleted list. Each one states the belief, what would decide it, and what changes if it is wrong.
8. **Playtest checklist** — the manual checklist for this feature, separate from the Design details acceptance criteria. The acceptance criteria are what the code tests prove; the playtest checklist is what a person judges by playing. A checklist of observable feel items, each pass/fail by playing. Do not duplicate a code test. If an item can be proven by an automated test (a number, a state, a count), it belongs in the Design details acceptance criteria, not here.
9. **Picks** — last. One bullet per answer, as the Planning Session wrote it (its step 3 has the form).

Language: active voice, present tense. Plain English. Sentence case for headings. Short sentences, one idea per sentence, one decision per bullet. One word per concept, used consistently. Numbers with units, every time. MUST for absolute requirements, MUST NOT for absolute prohibitions, MAY for truly optional. Avoid SHOULD. Lead with the most important thing in each section. Lists and tables over long paragraphs. No personal information, no secrets, no marketing hype, no AI slop, no filler phrases.

Length: target 3 to 5 pages of prose, plus tables. If a spec would be over 10 pages, the feature is too big for one cycle: stop and tell the user to split the feature. Do not bloat the spec.

Link to the source. If a decision lives in decisions.md, link to it. If a rule lives in the coding conventions, link to it. If a behavior is already documented in Documentation, link to it.

### 5. Self-check the spec, then hand it back

This check is not the spec critic. The spec critic loop runs separately: the chain (`scripts/run_chain.py`) runs critics in fresh contexts (2 in the first round, then 1), covering contradictions with locked decisions, scope expansion, testability, and length, and a triage run applies the accepted findings. It never runs in this session.

Before handing the spec back to the dispatching skill, check it and fix anything that fails:

- Header is complete: Title as a `#` heading, Date, Purpose, all present; Purpose names the feature and the player outcome; no Last modified, Status, Version, Changelog, Authors, or Reviewers fields.
- Inputs name the feature, the feature's Done criteria, the decisions, and the milestone, linked, not copied.
- Scope in and Scope out mirror the feature plus the refinements, with no scope expansion.
- Design details: one subsection per system or behavior, behavior with numbers and units, edge cases and error states stated, acceptance criteria stated in Given/When/Then form where the criterion has a condition, Input Map actions named where a behavior uses them, placeholders marked, no code in the spec, no restated coding conventions, no-change criteria marked `(no-change)`, none dropped for testability.
- Readers and existing tests: each thing the spec changes or removes was searched for, and what the search found is in the spec.
- Constants: every number in Design details appears here with its value and unit, placeholders marked.
- Build order: dependencies between design subsections stated, foundations first.
- Assumptions and placeholders: marked, with what would decide each and what changes if each is wrong; no open questions.
- Playtest checklist: the manual/feel items are listed, separate from the Design details acceptance criteria; each item is observable by playing; no item duplicates a code test.
- No locked decision re-litigated; no story or lore unless it is a mechanic.
- Language check: active voice, sentence case headings, one term per concept, MUST / MUST NOT / MAY used consistently, SHOULD avoided.
- Length check: 3 to 5 pages of prose, plus tables, or split the feature if longer.
- Links check: decisions, feature, milestone, and coding conventions linked, not duplicated.
- Naming check: the file is always `.workflow/spec.md`, one spec at a time, never numbered or versioned by filename.
- Change check: the spec changes during the cycle.

If any box fails, fix it before handing the spec back. The spec is never committed; every change to it, even a tiny tweak to a constant value, is an in-place edit of `.workflow/spec.md`.

Then stop and hand the spec back to the dispatching skill.

## Rules

- This skill writes the spec only.
- Do not write the tasks in the spec.
- The spec is never locked. It changes during the cycle.
- A scope change is a Major update. It goes through this skill (dispatched by user-review) to update the spec.
- Edit the file. Targeted edits are the normal change, during the cycle. Git carries version and changelog. Do not add a document history table to the file.
- When the cycle ends and Documentation is written, the spec is deleted (with the task list). Git history is the record. A feature closes only when all of its spec work is done — nothing carries forward.
- Docs commits are separate from code commits. A spec edit is a docs change, not a code commit.
- When a placeholder is tuned in playtest, the spec and the constants file are updated in the same change. A tuned value with no spec update is a silent decision, and it will be re-litigated.
- `.workflow/state.md` stays out of every commit. Verify with `git status` that it still shows as ignored.
- This skill is self-contained. It inlines the rules it needs and references only committed files: the feature file, `docs/decisions.md`, and `docs/system-map.md`.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Spec: <written | updated> — .workflow/spec.md
Design details subsections: <count>
```

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.workflow/state.md` missing, or Current node is neither `Planning Session` nor `User Review` | Stop. This skill runs only inside a Planning Session or a User Review |
| Not on the feature branch | Stop. The spec is written on the feature branch |
| Feature file or milestone file missing | Stop, tell the user to add the feature (or milestone) first |
| No input in context — neither picks and a confirmed summary nor feedback | Stop. A spec without Planning Session picks is a guess — report it |
| A question that would change what is in or out is still open | Stop. Open questions go back to the Planning Session; do not write the spec yet |
| An input is missing, or a link to one is broken | Stop and tell the user. |
| `.workflow/spec.md` already exists | Edit it in place with targeted edits. |
| Dispatched by user-review for a Major update | Update the changed subsections per the feedback. Hand back to user-review |
| The spec would be over 10 pages | Stop and tell the user to split the feature. |
| The user rejects the Design details subsection structure | Stop and ask what to change. |
| A self-check box fails | Fix it before handing the spec back |

## Template

Copy this template for a new spec.

```
# Spec: Feature [nn] — [Feature title]

Date: [YYYY-MM-DD]
Purpose: [One sentence: what this spec is for — which feature, which cycle]

## Inputs
- Feature: [link]
- Done criteria: [feature's Done criteria — what done means for this cycle]
- Decisions: [links to decisions.md entries]
- Milestone: [link]

## Scope in
- [Thing that MUST be built in this cycle, with numbers and units]
- [Thing that MUST be built in this cycle]

## Scope out
- [Thing that MUST NOT be built in this cycle]
- [Thing that MUST NOT be built in this cycle]

## Design details
### [Design subsection: system or behavior]
[Behavior, numbers, edge cases, acceptance criteria. Feeds 1-3 tasks in the task list step.]

### [Design subsection]
[Behavior, numbers, edge cases, acceptance criteria.]

## Constants
| Constant | Value | Unit | Placeholder? |
|---|---|---|---|
| `[CONSTANT]` (new) | [value] | [unit] | Yes — [what would decide it] / No — locked |

## Build order
1. [Design subsection]
2. [Design subsection] (depends on [design subsection])

## Assumptions and placeholders
- [Assumption or placeholder — belief, what would decide it, and what changes if it is wrong]

## Playtest checklist
- [ ] [Feel item, observable by playing — for example, "movement feels responsive"]
- [ ] [Feel item]

## Picks
- [Question in a few words]: [answer]
- [Question]: [answer]. Replaces the feature document: [rule]
- [Question]: [answer]. Decision — why: [reason, and what was given up]; rejected: [option]: [why it lost]
```
