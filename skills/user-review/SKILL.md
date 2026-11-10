---
name: user-review
model: opus
description: "Takes your feedback after implementation — playtest, code review, or Post-Implementation Critic findings — triages each item as a Minor update, a Major update, or accepted, and applies it. Use when implementation is done and you have feedback, at the User Review step. Not for writing a PRD, creating a kanban, or implementing cards."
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

# user-review

## Trigger

The user invokes this skill when implementation is done and they have feedback — playtest feedback, code review feedback, or Post-Implementation Critic findings — or to accept the work as is. The user invokes it directly, at the User Review step. Claude never invokes it on its own.

## Objective

Take the user's feedback, triage each item as a Minor update, a Major update, or accepted, apply the Minor items directly, dispatch write-prd for the Major items, and move to the right next state. Nothing else.

## Context

The feedback is in the session context — the user just gave it. It can be one item or many at once. Read these before triaging:

1. `.state.md` — the current node, scope, and milestone.
2. `current/prd.md` — the scope's plan, to check what the feedback changes.
3. `current/kanban.md` — the cards, to find the card each item belongs to.
4. `docs/decisions.md` — the locked decisions, to check if an item changes one.
5. The code the feedback is about — only for code review feedback, to understand what the code does.

## Process

### 1. Guard — run first, before triaging

Verify the context, then stop and report if any of these is true:

- The current node is not `User Review`. The guard checks the current node and the files on disk only. Stop and report the current state and the skill that state expects.
- Not on the scope branch. Derive the expected branch from the scope and milestone in `.state.md` and compare it to the actual git branch.
- The PRD does not exist (`current/prd.md`). Feedback is about the scope's plan — without a PRD there is nothing to change. Stop and report it.
- The kanban does not exist (`current/kanban.md`). Stop and report it.
- No feedback in context. Stop and report it — ask the user for the feedback.

### 2. Collect the feedback items

Take every feedback item the user gave, whether it is one item or a list. A batch is fine — triage each item separately. Accept feedback in any form:

- A one-liner, if it is clear ("the switch cooldown feels too long").
- A list of items from a playtest session.
- A detailed report, in the preferred format: what was played (scope, version, commit), what happened (in observable terms), what was expected, and how it will be known fixed.
- Post-Implementation Critic findings, brought back by the user.

Also collect every `- Found:` line in `current/kanban.md`: a behavior problem a card run found in existing code and did not fix. Add each one to the list as an item, marked as found by a card run, so the user decides it with the rest — fix it (a Minor or Major update), accept it, or park it as a future idea. Never drop one silently.

If an item is too vague to act on ("it feels off", "something is wrong with switching"), ask the user what specifically — what they did, what they saw, what they expected. Do not guess what a vague item means. Do not block on a perfect format — a clear one-liner is enough.

Loop until the user is out of feedback. After collecting the items, present the list back to the user and ask if there is more. If the user has more, collect it and ask again. If the user says that is all, proceed to triage. Do not triage or apply anything until the user confirms the list is complete — feedback often comes in waves, and an item given after triage started would be missed.

### 3. Triage each item

For each item, decide which of these it is:

- **Minor update** — a tuning value, a small behavior tweak, a wording fix, a code-quality fix that does not change behavior. The change is small and the card already exists.
- **Major update** — a new mechanic, a locked-decision change, a new system, a scope change, or anything that needs a new card. The change is large or the PRD needs re-deriving.
- **Accepted** — the work is fine as is. No change.
- **Future idea** — an idea for a later scope, not this one. Note it, do not apply it to this scope.
- **Question** — the user is asking why something works this way, or whether an alternative is possible. Answer it from the PRD, the code, and the decisions log. If the answer leads to a change, triage that change as Minor or Major.

State the triage to the user before applying it — each item, its category, and the exit it leads to — so the user can correct a wrong triage before anything is applied. Then proceed. The user is in the session and can stop or correct the skill at any point.

Triage rules:

- If a new card is needed, that is a Major update. A Minor update never adds a card.
- A tuning value is Minor. A mechanic change is Major.
- A code-quality fix that does not change behavior (a refactor, a rename, splitting a long function) is Minor — it edits the card, not the PRD (the behavior, and therefore the acceptance criteria, did not change). Its Feedback note is marked `refactor (no behavior change)`.
- If the item contradicts a locked decision in `docs/decisions.md`, it is a Major update (the decision is being changed), unless it is only a tuning value — a tunable value is not a decision, so changing it does not change the decision.

### 4. Apply the Minor items

For each Minor item, one at a time — each item gets its own focused edit, not a bundled mega-edit:

- Find the card the item belongs to. If no card covers it, the item is a Major update (it needs a new card) — re-triage it.
- Edit the card in place: the value, the Acceptance, or the Tests — whatever the item changes. The card's Acceptance must match the PRD's updated acceptance criteria, so the later re-derive reads them as unchanged.
- If the item changes a behavior or a value, edit the PRD in place too: the Design details value and the Constants table. Do not regenerate the PRD.
- Return the card to To do, so the loop re-implements it. A Done card is reopened by a Minor edit. A To do card stays To do.
- Do not edit code. For a tuning value, the constants file is updated when the card is re-implemented — the code must still hold the old value when the test is written, or the TDD red step cannot happen. The PRD, the constants file, and the kanban card are one logical change, delivered in two parts: this skill edits the plan (PRD + kanban), and the re-implementation edits the code.
- Record the item on the card, as a Feedback note: the item in one line, and the iteration count. For a code-quality item that does not change behavior, start the note with `refactor (no behavior change)`. If every item on the card this round is such a refactor, the card run proves the suite green before and after the change instead of writing a failing test first, because a behavior-preserving change cannot make a test fail. If the card also gets a behavior change, the whole card follows normal TDD. Each time the same item comes back, increment the count. The count is information only, so the user can see an item that keeps returning; it never stops anything. There is no iteration cap: take the item as many times as the user brings it. The user alone decides when an item is done — accept it, park it, or escalate it to a design change.

### 5. Apply the Major items

If there are any Major items, do these in order:

- **First, record and commit any locked-decision change.** If a Major item changes a locked decision, invoke the `update-decisions` skill before dispatching write-prd, with the decision in context (title, context, decision, consequences, rejected options, and the decision it supersedes). Then invoke the `commit` skill with only `docs/decisions.md`, on the scope branch, as `docs(decisions): Record Decision NNN superseding Decision MMM`. If the commit fails, stop and report it — do not dispatch write-prd. A tuning value does not need this — it is not a decision.
- **Then, dispatch write-prd once for all Major items.** Invoke the `write-prd` skill, in this session, to update the PRD from the feedback. One dispatch covers all Major items — write-prd updates the PRD as a whole. Do not dispatch it once per item. Do not edit the PRD or the kanban directly for a Major item.
- The Post-PRD Critic is skipped for a Major update. The PRD change from User Review does not go through the critic again.

### 6. Determine the exit and update the state

The exit is set by the largest change in the batch. Invoke the `update-state` skill with the destination as the argument. That argument is the destination node — the one piece of information only this skill knows, because it triaged the feedback and knows the exit.

- **Any Major item → Kanban.** Invoke the `update-state` skill with the argument `Kanban`. The kanban is re-derived in a fresh session from the updated PRD. The Minor cards are already consistent (their Acceptance matches the PRD), so the re-derive keeps them; the Major cards are updated or created.
- **Only Minor items → Implement Cards.** Invoke the `update-state` skill with the argument `Implement Cards`. The loop re-implements the reopened cards.
- **All items accepted, or only future ideas and answered questions → Verify Documentation.** Invoke the `update-state` skill with the argument `Verify Documentation`. Nothing changed, so there is nothing to re-implement.

### 7. Report the outcome

Report what was done: each item, its category, and the exit. The user reads this to confirm the triage was right. Then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.

## Rules

- This skill triages and applies feedback. It does not implement cards, write a PRD from scratch, or create a kanban.
- A Minor update never adds a card. If a new card is needed, that is a Major update.
- A Major update always goes through write-prd, then the kanban is re-derived. user-review never updates the PRD directly or the kanban directly for a Major update.
- A Minor update edits the PRD and the kanban card manually, in place. It never dispatches a skill.
- user-review does not edit code. The constants file is updated when the card is re-implemented.
- user-review does not create cards. New cards are created when the kanban is re-derived from the updated PRD.
- The smallest change that fixes the item. One item at a time. No iteration cap: an item gets as many rounds of fix-and-review as the user wants; the iteration count on the Feedback note is information only.
- Feedback is stated in observable terms: what was played, what happened, what was expected, how it will be known fixed. A clear one-liner is enough; a vague item gets a clarifying question, not a guess.
- A Done card is reopened by a Minor edit (returned to To do). A Done card is never edited silently — the reopening is the record.
- The critic is skipped for a Major update. Planning Session is never involved in a Major update.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.state.md`, `current/prd.md`, and `current/kanban.md`.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Feedback: <count> items (<minor> Minor, <major> Major, <accepted> accepted)
Minor: <card IDs edited, or none>
Major: <PRD updated via write-prd | none>
State: <Implement Cards | Kanban | Verify Documentation>, last completed User Review
Next: the user starts a fresh session (or runs `/clear`).
```

## Edges

| Scenario | Action |
| --- | --- |
| Current node is not User Review | Stop. Report the current state and the skill that state expects |
| Not on the scope branch | Stop, report it |
| PRD does not exist | Stop. Feedback is about the scope's plan — report it |
| Kanban does not exist | Stop, report it |
| No feedback in context | Stop. Ask the user for the feedback |
| Feedback is too vague to act on | Ask what specifically — what they did, what they saw, what they expected. Do not guess |
| A Minor item has no card covering it | Re-triage it as Major — it needs a new card |
| A Major item changes a locked decision | Record it via update-decisions, commit `docs/decisions.md` via commit, then dispatch write-prd |
| A Major item is only a tuning value | It is Minor, not Major — a tunable value is not a decision |
| The same item comes back again, any number of times | Increment its iteration count and handle it as usual. No cap — the user decides when it is done (accept, park, or escalate) |
| The user disagrees with a triage | Correct the triage and re-apply that item. The user is in the session |
| Feedback is a future idea, not for this scope | Note it, do not apply it to this scope |
| Feedback is a question | Answer it from the PRD, the code, and the decisions log. If the answer leads to a change, triage that change |
| All items accepted | Exit to Verify Documentation. Nothing to re-implement |

## Template

The preferred feedback format (a clear one-liner is enough if it is unambiguous):

```
What was played: [scope, version, commit]
What happened: [in observable terms — what you saw]
What was expected: [what should have happened]
How it will be known fixed: [the observable check]
```

The triage report (stated before applying):

```
Triage:
- [Item, one line] — Minor → card-[nn]-[slug], returned to To do
- [Item, one line] — Major → write-prd, then the kanban is re-derived
- [Item, one line] — Accepted, no change
Exit: [Implement Cards | Kanban | Verify Documentation]
```
