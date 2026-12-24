---
name: planning-session
model: opus
description: "Runs a Planning Session: grills the user with questions about a feature, records the picks in the spec, confirms shared understanding, writes the spec, launches the chain, which runs the spec critic loop, presents the spec with the critic's open calls and rejected findings for the user's reading and approval, then hands over to the chain. Use when the user says plan a feature, start a Planning Session, or invokes /planning-session. Not for writing a spec on its own, running a critic, updating a spec from User Review feedback, or implementing a task."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(python scripts/run_chain.py*)
  - Bash(mv .workflow/critic/*)
  - Bash(mkdir -p .workflow/critic/*)
  - Bash(cp .workflow/spec.md .workflow/critic/*)
---

# planning-session

## Trigger

The user invokes `/planning-session`. Only the user invokes this skill.

## Objective

Plan one feature: grill the user with questions, record the picks in the spec, confirm shared understanding, write the spec, launch the chain for the spec critic loop, present the spec for the user's approval, record the decisions, and hand over to the chain. Nothing else. This skill never runs a critic itself.

## Context

Read these files, in this order, before asking the first question:

1. `.workflow/state.md` — the current node, feature, milestone, and last completed node.
2. The feature file, in `docs/features/` — the feature being planned.
3. `docs/decisions.md` — the index at the top, then only the entries the feature touches. Search the file for the names of the systems the feature changes: a title does not name everything its entry rules.
4. The spec, in `.workflow/spec.md` — only if it exists (a grill or a critic loop to continue).
5. `docs/system-map.md` — the systems already built, so the plan fits the whole game.

This skill reads only the files above.

The spec is written by write-spec (dispatched in step 5). The critic is never run in this session: the chain (`scripts/run_chain.py`) runs the spec critic loop in fresh contexts, and its findings come back as files in `.workflow/critic/spec/`.

## Process

### 1. State guard — run first, before any questions

Read `.workflow/state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.workflow/state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. This skill runs only after a feature is added.
- The current git branch is not the feature branch. Derive the expected branch from Feature: the feature branch is named after the feature file.
- The feature file or the milestone file is missing. Files on disk win.
- The files on disk contradict `.workflow/state.md` — a task list already exists. The spec is already written and task list created, so the work is past Planning Session. Files on disk win.

A spec on disk is not a contradiction. It marks a session to continue. Read that after the guard passes, in step 2.

### 2. Read Last completed and pick the behavior

Read Last completed AFTER the guard passes. The guard does not check it. It tells the skill where the call came from:

- `Feature`, and no spec on disk — a fresh session. No spec exists yet. Start the grill from the feature file.
- The spec on disk says `Status: draft` — the grill was cut off. Play back the picks in its `## Picks` section, confirm them, and go on with the questions still open (step 3).
- A finished spec exists on disk, and Last completed is `Feature` or `Planning Session` — a critic-loop continuation. The session ended mid-loop. First play back the settled picks and decisions from the spec and confirm them with the user, so a resumed session does not re-grill decided questions. Then go to step 6: if `.workflow/critic/spec/done` exists, the critic loop finished and the spec waits for the user's reading; otherwise relaunch the chain, which resumes the critic loop at the right round.

### 3. Grill the user

Ask the questions the feature needs, one at a time. Do not ask a question whose answer depends on an unanswered question. Ask only when the answer would change what gets built. Never ask the user for anything answerable from the files on disk or the codebase — look it up instead.

Cover the systems, the mechanics, the numbers, the edge cases, the error states, the testability, the out-of-feature, the tradeoffs, and what modules and systems the feature touches — everything the spec needs. Record each answer as a pick, in the spec, as it is given.

On the first answer, create `.workflow/spec.md` with its title, the line `Status: draft`, and a `## Picks` section. Each pick is one bullet: the question in a few words, then the answer. The section holds the answers as they stand, not their history: when the user changes their mind, edit the bullet. Two things are said on the bullet itself:

- **It replaces something.** `Replaces the feature document: <the rule>`, or `Replaces the decision: <its title>`. The spec wins over the feature document, which is never edited after `add-feature`.
- **It is a decision.** `Decision — why: <the reason, and what was given up>; rejected: <the option someone would propose again, and why it lost>`. Mark a pick this way only when someone who reads the Documentation and the code, and nothing else, would undo it by mistake. "Set bonuses are modifiers, not wired into each character" passes: the code does not say why. "The card shows the items the character wears" fails: that is how the game works, and the Documentation says it. Most sessions have one to three. A workflow rule is never a decision.

Spend the user's attention where it changes the game. A question with a clear default, whose other answers the user would hardly notice in play, is not asked on its own: collect these, and near the end present them once as a list, "I will assume these unless you object", one line each.

Say what a thing is the first time a question names it, in a few words, when the user may not know it by that name ("the character card, the panel at the left of the bottom bar").

Give every question a recommended answer, with reasoning. For a short-answer question, give a Suggested answer instead. "Yes" accepts the recommendation.

When a question is really a choice between approaches, present 2–3 options with their tradeoffs, recommend one, and ask the user to pick.

Stop when every coverage category is answered or the user says done. Then output a short coverage summary: which categories were covered and which questions remain open, if any.

### 4. Confirm shared understanding

After the grill, play back a short written summary of the picks and get the user's confirmation before dispatching `write-spec`. Do not act on it until the user confirms.

### 5. Write the spec

After the user confirms, dispatch the `write-spec` skill to write the spec in `.workflow/spec.md` from the picks and the confirmed summary. `write-spec` fills in the draft, keeps its `## Picks`, and takes out the `Status: draft` line. The chain refuses a draft.

### 6. The spec critic loop, then the user's reading

After `write-spec` writes the spec, launch the chain with the Bash tool's background option (`run_in_background: true`), from the repo root, never in the foreground:

```
python scripts/run_chain.py
```

The chain runs the spec critic loop: each round, critics in fresh contexts (2 in the first, then 1) check the spec against its checklist (contradictions with locked decisions, scope expansion, testability, length), and a fresh triage run accepts, rejects with a reason, or holds each finding for the user's call, and updates the spec from the accepted ones. The loop ends when a round accepts no blocking finding, or after 3 rounds. Do not run a critic in this session, and do not review the spec as a stand-in for it — the session that produced the work never critiques it. Tell the user the chain is running, that a status window opens by itself and closes when it ends, and that a notification appears when the spec is ready, and that the session stays open until the chain exits: the chain runs in its background, and closing the session stops it (the work resumes from disk when the user invokes the skill for the Current node in `.workflow/state.md`). End the turn; the exit notification wakes the session.

When the chain stops at the spec gate (its last line is `CHAIN_RESULT: gate spec`), present to the user, in this order:

1. The spec's location, `.workflow/spec.md`, and the critic loop's result (`.workflow/critic/spec/done`: clean, or max-rounds with what is still open).
2. Every open call in `.workflow/critic/spec/open-calls.md`, with a recommendation for each.
3. Every rejected finding in `.workflow/critic/spec/rejected.md`, with the reason, so the user can overrule a rejection.

Then wait for the user:

- **The user approves the spec:** go to step 7.
- **The user asks for changes** (or overrules a rejection, or answers an open call that changes the spec): give an opinion on each change first — agree, or push back with the reason when a change contradicts a locked decision, expands the feature, or makes a criterion untestable; the user decides. Then start a recheck: rename `.workflow/critic/spec/` to `.workflow/critic/spec-pass-<n>/` (the next free n), create a new `.workflow/critic/spec/`, and copy the spec as it is now into `.workflow/critic/spec/recheck-base.md`. Then dispatch `write-spec` to apply the changes, and relaunch the chain: its round 1 checks only the changed sections against `recheck-base.md`. When it stops at the gate again, present as above and wait for the approval.
- **An open call needs a pick:** treat it as a grill question (step 3) for that question only, then update the spec and recheck as above.

The state file does not change while the critic loop runs or while the spec waits for the user.

### 7. Record the decisions, update the state, then hand over to the chain

After the user approves the spec, and not before, record each pick marked as a decision, as it now stands, by invoking the `update-decisions` skill once per pick. Name the entry it replaces, if any. Then run `git status`. If `docs/decisions.md` has changes, invoke the `commit` skill with that file and every other file under `docs/` whose links `update-decisions` repointed, and nothing else, on the feature branch, as `docs(decisions): Record Feature [nn] Planning Session decisions`. If it has no changes (no pick is marked as a decision), skip the commit. The spec is never committed. If the commit fails, stop and report it — do not update the state. The move to Tasks is refused while `docs/` has uncommitted changes.

Then invoke the `update-state` skill with the argument `Tasks`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome.

Then launch the chain again in the background (as in step 6). From Tasks it runs on its own: the task list, the task loop, the Implementation critic loop, then it stops at User Review. Tell the user, that the notification says when User Review is ready, and that the session stays open until the chain exits: the chain runs in its background, and closing the session stops it (the work resumes from disk when the user invokes the skill for the Current node in `.workflow/state.md`).

## Rules

- This skill runs the grill, writes the spec, and launches the chain, which runs the spec critic loop. It never runs a critic itself.
- Picks change as often as the user does, in the spec. Decisions are recorded and committed once, after the spec is approved: `docs/decisions.md` and the files whose links were repointed, on the feature branch, via the `commit` skill. `update-decisions` records; this skill commits.
- The state file does not change during the critic loop or while the spec waits for the user.
- The feature document is never edited, and never corrected: it is what was planned before this session.
- The spec is approved by the user, after the critic loop has run. A change the user asks for gets one more critic round, on the changed sections only, before the approval.
- The session has opinions: it recommends an option for every question, and pushes back on a critic finding or a requested change on the merits, never by default.
- `.workflow/state.md` stays out of every commit. Verify with `git status` that it still shows as ignored.
- This skill is self-contained. It inlines the rules it needs and references only committed files: the feature file, `docs/decisions.md`, `docs/system-map.md`, and `scripts/run_chain.py`, and the `write-spec`, `update-decisions`, `commit`, and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Spec: <written | updated> — .workflow/spec.md
Decisions recorded: <count> in docs/decisions.md
Decisions commit: <hash | none — no decisions this session>
Critic loop: <clean | max-rounds>, <n> rounds
State: Task list, last completed Planning Session
Chain: running in the background — next stop: User Review
Next: keep this session open; closing it stops the chain.
```

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.workflow/state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the feature branch | Stop. The Planning Session runs on the feature branch |
| Feature file or milestone file missing | Stop, tell the user to add the feature (or milestone) first |
| Task list already exists | Stop. The spec is already written and task list created — the work is past Planning Session |
| The critic loop ends at max-rounds | Present what is still open; the user decides whether to approve, change, or answer the open calls |
| The user changes the spec at the gate | Opinion first, then recheck: archive `.workflow/critic/spec/`, seed `recheck-base.md`, write-spec, relaunch the chain |
| A critic finding is wrong | The triage rejects it with a reason; the user sees it at the gate and may overrule it |
| User ends the session mid-loop | The state file still reads Current Planning Session, Last completed Feature (or Planning Session). Re-invoke this skill to continue — a spec on disk marks it as a continuation, and `Status: draft` in it a grill that is not finished |
| User approves the spec | Record and commit the decisions, update-state to Tasks, relaunch the chain: it creates the task list and runs the tasks on its own |
