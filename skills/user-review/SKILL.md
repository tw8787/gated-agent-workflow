---
name: user-review
model: opus
description: "Takes the user's feedback after implementation — playtest, code review, or Implementation critic findings — triages each item as a Minor update, a Major update, or accepted, and applies it. Use when implementation is done and the user has feedback, at the User Review step. Not for writing a spec, creating a task list, or implementing tasks."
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
  - Bash(git rev-parse *)
  - Bash(python scripts/run_chain.py*)
  - Bash(mv .workflow/critic/*)
  - Bash(mkdir -p .workflow/critic/*)
  - Bash(cp .workflow/spec.md .workflow/critic/*)
---

# user-review

## Trigger

The user invokes this skill when the chain has stopped at User Review (all tasks built, the Implementation critic loop done) and they have feedback — playtest feedback, code review feedback, or their answers to the critic's open calls — or to accept the work as is. The user also invokes it to answer the open calls a critic loop holds at another gate (`gate calls spec` after a Major update, `gate calls documentation` at Verify Documentation). Claude never invokes it on its own.

## Objective

Take the user's feedback, type what they found by playing as a defect, a gap, or a change request and log it, triage each item as a Minor update, a Major update, or accepted, apply the Minor items directly, dispatch write-spec for the Major items, and move to the right next state. Nothing else.

## Context

The feedback is in the session context — the user just gave it. It can be one item or many at once. Read these before triaging:

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `.workflow/spec.md` — the feature's plan, to check what the feedback changes.
3. `.workflow/tasks.md` — the tasks, to find the task each item belongs to.
4. `docs/decisions.md` — the locked decisions, to check if an item changes one.
5. `.workflow/critic/<loop>/open-calls.md` and `.workflow/critic/<loop>/rejected.md` for the loop the chain stopped on — the findings the critic holds for the user's call, and the findings its triage rejected, with reasons.
6. `docs/playtest-log.md` — the three types and the earlier entries, to type each item and to see whether a kind of defect came back.
7. The code the feedback is about — only for code review feedback, to understand what the code does.

## Process

### 1. Guard — run first, before triaging

Verify the context, then stop and report if any of these is true:

- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. The rules allow it at `User Review`, and at `Tasks` or `Verify Documentation` only while that node's critic loop holds open calls.
- Not on the feature branch. Derive the expected branch from the feature and milestone in `.workflow/state.md` and compare it to the actual git branch.
- The spec does not exist (`.workflow/spec.md`). Feedback is about the feature's plan — without a spec there is nothing to change. Stop and report it.
- The task list does not exist (`.workflow/tasks.md`). Stop and report it.
- No feedback in context. Stop and report it — ask the user for the feedback.

### 2. Collect the feedback items

Take every feedback item the user gave, whether it is one item or a list. A batch is fine — triage each item separately. Accept feedback in any form:

- A one-liner, if it is clear ("the switch cooldown feels too long").
- A list of items from a playtest session.
- A detailed report, in the preferred format: what was played (feature, version, commit), what happened (in observable terms), what was expected, and how it will be known fixed.
- The critic's open calls: every line of the open-calls file is an item, with a recommendation for it. Present the rejected log too, so the user can overrule a rejection; an overruled rejection becomes an item.

Also collect every `- Found:` line in `.workflow/tasks.md`: a behavior problem a task run found in existing code and did not fix. Add each one to the list as an item, marked as found by a task run, so the user decides it with the rest — fix it (a Minor or Major update), accept it, or park it as a future idea. Never drop one silently.

If an item is too vague to act on ("it feels off", "something is wrong with switching"), ask the user what specifically — what they did, what they saw, what they expected. Do not guess what a vague item means. Do not block on a perfect format — a clear one-liner is enough.

Loop until the user is out of feedback. After collecting the items, present the list back to the user and ask if there is more. If the user has more, collect it and ask again. If the user says that is all, proceed to triage. Do not triage or apply anything until the user confirms the list is complete — feedback often comes in waves, and an item given after triage started would be missed.

### 3. Triage each item

For each item, decide which of these it is:

- **Minor update** — a tuning value, a small behavior tweak, a wording fix, a code-quality fix that does not change behavior. The change is small and the task already exists.
- **Major update** — a new mechanic, a locked-decision change, a new system, a scope change, or anything that needs a new task. The change is large or the spec needs re-deriving.
- **Accepted** — the work is fine as is. No change.
- **Future idea** — an idea for a later feature, not this one. Note it, do not apply it to this feature.
- **Question** — the user is asking why something works this way, or whether an alternative is possible. Answer it from the spec, the code, and the decisions log. If the answer leads to a change, triage that change as Minor or Major.

**Type each item the user found by playing.** The type says whose miss it was; Minor or Major says how big the change is. Every combination is possible. The user describes what they saw in their own words and is never asked to pick a type.

- **Defect** — the game contradicts something already decided (the spec, `docs/decisions.md`, the Documentation), crashes, or breaks something that worked before. Name what it contradicts, or the crash, or what used to work. The workflow failed.
- **Gap** — the game does something nobody decided: no document covers the case. Name the case. The plan missed it.
- **Change request** — the game does what was decided, and the user wants something different. Name where it was decided. Nothing failed: this is design.

Look it up before typing it: search the spec, the decisions, and the Documentation for the behavior. When a document covers it, it is never a gap. When two documents contradict each other, it is a defect. A critic's open call, a `- Found:` line, a question, and a future idea get no type: the user did not find them by playing.

For each defect, also state in one line how it got through (the check or test that should have caught it, and why it did not), and what stops it coming back:

- A test that fails while the defect is there, added to the task's Tests. This is the default.
- When no test can see it (a look, a feel), say so.
- When the log already holds a defect of the same kind, one test is not enough: propose to the user, in the report, one permanent check for the whole kind. It is a workflow change, so it is never made here: the user approves it, and it is made on `main`.

Give an opinion on every item, with the evidence for it, before stating the triage. Agree when the item is right. Push back when it is not — it contradicts a locked decision, expands the feature, asks for a behavior the spec rules out, would break something already built, or the work already does what it asks — and say what to do instead. Never add an item to the list by default just because it was raised; a growing list with no judgement is not a triage. The user decides.

State the triage to the user before applying it — each item, its type, the opinion on it, its category, and the exit it leads to — so the user can correct a wrong triage before anything is applied. Then proceed. The user is in the session and can stop or correct the skill at any point.

Triage rules:

- If a new task is needed, that is a Major update. A Minor update never adds a task.
- A tuning value is Minor. A mechanic change is Major.
- A code-quality fix that does not change behavior (a refactor, a rename, splitting a long function) is Minor — it edits the task, not the spec (the behavior, and therefore the acceptance criteria, did not change). Its Feedback note is marked `refactor (no behavior change)`.
- If the item contradicts a locked decision in `docs/decisions.md`, it is a Major update (the decision is being changed), unless it is only a tuning value — a tunable value is not a decision, so changing it does not change the decision.

### 3b. Log the playtest

Once the triage stands, add one entry at the top of `## Entries` in `docs/playtest-log.md`, also when the user played and found nothing. Skip it only when the user did not play (answers to open calls, or code review feedback alone). Use the Template's log entry: the counts, then one line per typed item. An item that comes back because its fix did not work is a new defect. The log names no task and links nothing in `.workflow/`.

Invoke the `commit` skill with only `docs/playtest-log.md`, on the feature branch, as `docs(playtest): Log the Feature [nn] playtest`. If the commit fails, stop and report it.

### 4. Apply the Minor items

For each Minor item, one at a time — each item gets its own focused edit, not a bundled mega-edit:

- Find the task the item belongs to. If no task covers it, the item is a Major update (it needs a new task) — re-triage it.
- Edit the task in place: the value, the Acceptance, or the Tests — whatever the item changes. A defect always adds its test to the Tests line, unless no test can see it. The task's Acceptance must match the spec's updated acceptance criteria, so the later re-derive reads them as unchanged.
- If the item changes a behavior or a value, edit the spec in place too: the Design details value and the Constants table. Do not regenerate the spec.
- Return the task to To do, so the loop re-implements it. A Done task is reopened by a Minor edit. A To do task stays To do.
- Do not edit code. For a tuning value, the constants file is updated when the task is re-implemented — the code must still hold the old value when the test is written, or the TDD red step cannot happen. The spec, the constants file, and the task list task are one logical change, delivered in two parts: this skill edits the plan (spec + task list), and the re-implementation edits the code.
- Record the item on the task, as a Feedback note: the item in one line, and the iteration count. For a code-quality item that does not change behavior, start the note with `refactor (no behavior change)`. If every item on the task this round is such a refactor, the task run proves the suite green before and after the change instead of writing a failing test first, because a behavior-preserving change cannot make a test fail. If the task also gets a behavior change, the whole task follows normal TDD. Each time the same item comes back, increment the count. The count is information only, so the user can see an item that keeps returning; it never stops anything. There is no iteration cap: take the item as many times as the user brings it. The user alone decides when an item is done — accept it, park it, or escalate it to a design change.

### 5. Apply the Major items

If there are any Major items, do these in order:

- **First, record and commit any locked-decision change.** If a Major item changes a locked decision, invoke the `update-decisions` skill before dispatching write-spec, with the decision in context (title, the decision, why, the rejected options a future session could re-propose, and the decision it replaces — the old entry is deleted and its links repointed). Then invoke the `commit` skill with only `docs/decisions.md` and the files under `docs/` whose links were repointed, on the feature branch, as `docs(decisions): Record Decision NNN replacing Decision MMM`. If the commit fails, stop and report it — do not dispatch write-spec. A tuning value does not need this — it is not a decision.
- **Then, seed the spec recheck.** Rename `.workflow/critic/spec/` to `.workflow/critic/spec-pass-<n>/` (the next free n), create a new `.workflow/critic/spec/`, and copy the spec as it is now into `.workflow/critic/spec/recheck-base.md`. The chain runs one critic pass on the sections the Major update changes, before the task list follows them.
- **Then, dispatch write-spec once for all Major items.** Invoke the `write-spec` skill, in this session, to update the spec from the feedback. One dispatch covers all Major items — write-spec updates the spec as a whole. Do not dispatch it once per item. Do not edit the spec or the task list directly for a Major item.
- The Major update's changed spec sections get a critic round (the chain runs it, from `recheck-base.md`). The task list is re-derived only after it.

### 6. Determine the exit, update the state, and relaunch the chain

Before any exit that changes code (a Minor or a Major item), seed the implementation recheck, so the Implementation critic checks the changed code on the way back to User Review: rename `.workflow/critic/implementation/` to `.workflow/critic/implementation-pass-<n>/` (the next free n), create a new `.workflow/critic/implementation/`, and write the current commit (`git rev-parse HEAD`) into `.workflow/critic/implementation/recheck-base.txt`.

At `gate calls documentation`: an answered open call that needs a change becomes a fix task (a Minor item at the end of the task list, Status To do); move every answered line from `.workflow/critic/documentation/open-calls.md` to `.workflow/critic/documentation/answered.md`. The state stays `Verify Documentation`; the chain builds the fix tasks and closes the step.

The exit is set by the largest change in the batch. Invoke the `update-state` skill with the destination as the argument. That argument is the destination node — the one piece of information only this skill knows, because it triaged the feedback and knows the exit.

- **Any Major item → Task list.** Invoke the `update-state` skill with the argument `Tasks`. The chain runs the spec recheck, then re-derives the task list from the updated spec. The Minor tasks are already consistent (their Acceptance matches the spec), so the re-derive keeps them; the Major tasks are updated or created.
- **Only Minor items → Implement Tasks.** Invoke the `update-state` skill with the argument `Implement Tasks`. The loop re-implements the reopened tasks.
- **All items accepted, or only future ideas and answered questions → Verify Documentation.** Invoke the `update-state` skill with the argument `Verify Documentation`. Nothing changed, so there is nothing to re-implement.

Then launch the chain with the Bash tool's background option (`run_in_background: true`), from the repo root: `python scripts/run_chain.py`. From the new state it runs on its own: the rechecks, the tasks, the critic loops, and it stops at the next gate.

### 7. Report the outcome

Report what was done: each item, its type, the opinion on it, its category, and the exit. Give the defect count next to the previous playtests' counts from the log, so the user sees the trend in one line. Plain words: the user plays the game and does not read the code. The user reads this to confirm the triage was right. Tell the user the chain is running, that a status window opens by itself and closes when it ends, and that a notification says when it next needs them. Tell them the session stays open until the chain exits: the chain runs in its background, and closing the session stops it (the work resumes from disk when the user invokes the skill for the Current node in `.workflow/state.md`).

## Rules

- This skill triages and applies feedback. It does not implement tasks, write a spec from scratch, or create a task list.
- A Minor update never adds a task. If a new task is needed, that is a Major update.
- A Major update always goes through write-spec, then the task list is re-derived. user-review never updates the spec directly or the task list directly for a Major update.
- A Minor update edits the spec and the task list task manually, in place. It never dispatches a skill.
- user-review does not edit code. The constants file is updated when the task is re-implemented.
- user-review does not create tasks. New tasks are created when the task list is re-derived from the updated spec.
- The smallest change that fixes the item. One item at a time. No iteration cap: an item gets as many rounds of fix-and-review as the user wants; the iteration count on the Feedback note is information only.
- Feedback is stated in observable terms: what was played, what happened, what was expected, how it will be known fixed. A clear one-liner is enough; a vague item gets a clarifying question, not a guess.
- A Done task is reopened by a Minor edit (returned to To do). A Done task is never edited silently — the reopening is the record.
- A Major update's changed spec sections get a critic round before the task list follows them. Planning Session is never involved in a Major update.
- Every item the user found by playing is typed and logged. Only a defect counts against the workflow; a gap or a change request is never reported as a failure. A defect is never typed as a gap or a change request to keep the count low.
- The skill has opinions: it pushes back on an item on the merits, never adds one by default, and the user decides.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.workflow/state.md`, `.workflow/spec.md`, `.workflow/tasks.md`, `.workflow/critic/`, and `scripts/run_chain.py`.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Feedback: <count> items (<minor> Minor, <major> Major, <accepted> accepted)
Playtest: <defects> defects, <gaps> gaps, <changes> change requests (last playtests' defects: <n, n, n>) | not a playtest
Permanent check proposed: <the kind of defect, and the check | none>
Minor: <task IDs edited, or none>
Major: <spec updated via write-spec | none>
State: <Implement Tasks | Task list | Verify Documentation>, last completed User Review
Chain: running in the background — next stop: <User Review | the end of Verify Documentation>
Next: keep this session open; closing it stops the chain.
```

## Edges

| Scenario | Action |
| --- | --- |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the feature branch | Stop, report it |
| Spec does not exist | Stop. Feedback is about the feature's plan — report it |
| Task list does not exist | Stop, report it |
| No feedback in context | Stop. Ask the user for the feedback |
| Feedback is too vague to act on | Ask what specifically — what they did, what they saw, what they expected. Do not guess |
| A Minor item has no task covering it | Re-triage it as Major — it needs a new task |
| A Major item changes a locked decision | Record it via update-decisions, commit `docs/decisions.md` via commit, then dispatch write-spec |
| A Major item is only a tuning value | It is Minor, not Major — a tunable value is not a decision |
| The same item comes back again, any number of times | Increment its iteration count and handle it as usual. No cap — the user decides when it is done (accept, park, or escalate) |
| The user disagrees with a triage | Correct the triage and re-apply that item. The user is in the session |
| It is unclear whether a document covers the behavior | Search the spec, the decisions, and the Documentation. Nothing covers it: a gap |
| The user played and reports nothing wrong | Log the playtest with zero counts, then exit as all accepted |
| The user disagrees with a type | Correct it, in the log too |
| Feedback is a future idea, not for this feature | Note it, do not apply it to this feature |
| Feedback is a question | Answer it from the spec, the code, and the decisions log. If the answer leads to a change, triage that change |
| All items accepted | Exit to Verify Documentation. Nothing to re-implement |

## Template

The preferred feedback format (a clear one-liner is enough if it is unambiguous):

```
What was played: [feature, version, commit]
What happened: [in observable terms — what was seen]
What was expected: [what should have happened]
How it will be known fixed: [the observable check]
```

The triage report (stated before applying):

```
Triage:
- [Item, one line] — Defect, Minor → task-[nn]-[slug], returned to To do
- [Item, one line] — Change request, Major → write-spec, then the task list is re-derived
- [Item, one line] — Accepted, no change
Exit: [Implement Tasks | Task list | Verify Documentation]
```

The log entry:

```
### YYYY-MM-DD — Feature [nn]: [title], at [commit]

Defects: <n> | Gaps: <n> | Change requests: <n>

- Defect: [what the user saw]. Contradicts: [what was decided, or "crash", or "worked before"]. Got through: [why no check caught it]. Stopped by: [the test, or "judged in playtest"].
- Gap: [what the user saw]. Undecided case: [the case].
- Change request: [what the user wants instead].
```
