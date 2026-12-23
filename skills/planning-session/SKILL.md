---
name: planning-session
model: opus
description: "Runs a Planning Session: grills the user with questions about a scope, records the picks as decisions, confirms shared understanding, writes the PRD, launches the chain, which runs the PRD critic loop, presents the PRD with the critic's open calls and rejected findings for the user's reading and approval, then hands over to the chain. Use when the user says plan a scope, start a Planning Session, or invokes /planning-session. Not for writing a PRD on its own, running a critic, updating a PRD from User Review feedback, or implementing a card."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(powershell -ExecutionPolicy Bypass -File scripts/run-chain.ps1*)
  - Bash(mv current/critic/*)
  - Bash(mkdir -p current/critic/*)
  - Bash(cp current/prd.md current/critic/*)
---

# planning-session

## Trigger

The user invokes `/planning-session`. Only the user invokes this skill.

## Objective

Plan one scope: grill the user with questions, record the picks as decisions, confirm shared understanding, write the PRD, launch the chain for the PRD critic loop, present the PRD for the user's approval, commit the decisions, and hand over to the chain. Nothing else. This skill never runs a critic itself.

## Context

Read these files, in this order, before asking the first question:

1. `.state.md` — the current node, scope, milestone, and last completed node.
2. The scope file, in `docs/scopes/` — the scope being planned.
3. `docs/decisions.md` — the decisions already recorded.
4. The PRD, in `current/prd.md` — only if it exists (a critic-loop continuation).
5. `docs/system-map.md` — the systems already built, so the plan fits the whole game.

This skill reads only the files above.

The PRD is written by write-prd (dispatched in step 5). The critic is never run in this session: the chain (`scripts/run-chain.ps1`) runs the PRD critic loop in fresh contexts, and its findings come back as files in `current/critic/prd/`.

## Process

### 1. State guard — run first, before any questions

Read `.state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. This skill runs only after a scope is added.
- The current git branch is not the scope branch. Derive the expected branch from Scope: the scope branch is named after the scope file.
- The scope file or the milestone file is missing. Files on disk win.
- The files on disk contradict `.state.md` — a kanban already exists. The PRD is already written and kanban created, so the work is past Planning Session. Files on disk win.

A PRD on disk is not a contradiction. It marks a critic-loop continuation. Read that after the guard passes, in step 2.

### 2. Read Last completed and pick the behavior

Read Last completed AFTER the guard passes. The guard does not check it. It tells the skill where the call came from:

- `Scope`, and no PRD on disk — a fresh session. No PRD exists yet. Start the grill from the scope file.
- A PRD exists on disk, and Last completed is `Scope` or `Planning Session` — a critic-loop continuation. The session ended mid-loop. First play back the settled picks and decisions from the PRD and the decisions log and confirm them with the user, so a resumed session does not re-grill decided questions. Then go to step 6: if `current/critic/prd/done` exists, the critic loop finished and the PRD waits for the user's reading; otherwise relaunch the chain, which resumes the critic loop at the right round.

### 3. Grill the user

Ask the questions the scope needs, one at a time. Do not ask a question whose answer depends on an unanswered question. Ask only when the answer would change what gets built. Never ask the user for anything answerable from the files on disk or the codebase — look it up instead.

Cover the systems, the mechanics, the numbers, the edge cases, the error states, the testability, the out-of-scope, the tradeoffs, and what modules and systems the scope touches — everything the PRD needs. Record each answer as a pick.

Give every question a recommended answer, with reasoning. For a short-answer question, give a Suggested answer instead. "Yes" accepts the recommendation.

When a question is really a choice between approaches, present 2–3 options with their tradeoffs, recommend one, and ask the user to pick.

A pick becomes a decision only if it is a game decision, hard to reverse, and a future session would need it to avoid a mistake. A workflow rule is never a decision. Most picks go into the PRD only; a few per session become decisions. Record each decision by invoking the `update-decisions` skill, as it is decided. The decision is in context: its title, the decision itself, why (including what was given up), and only the rejected options a future session could plausibly re-propose. If it changes a decision already in the log, name the decision it replaces: the old entry is deleted and its links repointed.

Stop when every coverage category is answered or the user says done. Then output a short coverage summary: which categories were covered and which questions remain open, if any.

### 4. Confirm shared understanding

After the grill, play back a short written summary of the picks and get the user's confirmation before dispatching `write-prd`. Do not act on it until the user confirms.

### 5. Write the PRD

After the user confirms, dispatch the `write-prd` skill to write the PRD in `current/prd.md` from the picks and the confirmed summary.

### 6. The PRD critic loop, then the user's reading

After `write-prd` writes the PRD, launch the chain with the Bash tool's background option (`run_in_background: true`), from the repo root, never in the foreground:

```
powershell -ExecutionPolicy Bypass -File scripts/run-chain.ps1
```

The chain runs the PRD critic loop: each round, 2–3 critics in fresh contexts check the PRD against its checklist (contradictions with locked decisions, scope expansion, testability, length), and a fresh triage run accepts, rejects with a reason, or holds each finding for the user's call, and updates the PRD from the accepted ones. The loop ends when a round accepts no blocking finding, or after 3 rounds. Do not run a critic in this session, and do not review the PRD as a stand-in for it — the session that produced the work never critiques it. Tell the user the chain is running, that a status window opens by itself and closes when it ends, and that a Windows notification appears when the PRD is ready, and that the session stays open until the chain exits: the chain runs in its background, and closing the session stops it (the work resumes from disk when the user invokes the skill for the Current node in `.state.md`). End the turn; the exit notification wakes the session.

When the chain stops at the PRD gate (its last line is `CHAIN_RESULT: gate prd`), present to the user, in this order:

1. The PRD's location, `current/prd.md`, and the critic loop's result (`current/critic/prd/done`: clean, or max-rounds with what is still open).
2. Every open call in `current/critic/prd/open-calls.md`, with a recommendation for each.
3. Every rejected finding in `current/critic/prd/rejected.md`, with the reason, so the user can overrule a rejection.

Then wait for the user:

- **The user approves the PRD:** go to step 7.
- **The user asks for changes** (or overrules a rejection, or answers an open call that changes the PRD): give an opinion on each change first — agree, or push back with the reason when a change contradicts a locked decision, expands the scope, or makes a criterion untestable; the user decides. Then start a recheck: rename `current/critic/prd/` to `current/critic/prd-pass-<n>/` (the next free n), create a new `current/critic/prd/`, and copy the PRD as it is now into `current/critic/prd/recheck-base.md`. Then dispatch `write-prd` to apply the changes, and relaunch the chain: its round 1 checks only the changed sections against `recheck-base.md`. When it stops at the gate again, present as above and wait for the approval.
- **An open call needs a pick:** treat it as a grill question (step 3) for that question only, then update the PRD and recheck as above.

The state file does not change while the critic loop runs or while the PRD waits for the user.

### 7. Commit the decisions, update the state, then hand over to the chain

After the user approves the PRD, commit the decisions recorded in this session. Run `git status`. If `docs/decisions.md` has changes, invoke the `commit` skill with only that file, on the scope branch, as `docs(decisions): Record Scope [nn] Planning Session decisions`. If it has no changes (no pick passed the decision threshold), skip the commit. The PRD is never committed. If the commit fails, stop and report it — do not update the state.

Then invoke the `update-state` skill with the argument `Kanban`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome.

Then launch the chain again in the background (as in step 6). From Kanban it runs on its own: the kanban, the agentic loop, the Post-Implementation critic loop, then it stops at User Review. Tell the user, that the Windows notification says when User Review is ready, and that the session stays open until the chain exits: the chain runs in its background, and closing the session stops it (the work resumes from disk when the user invokes the skill for the Current node in `.state.md`).

## Rules

- This skill runs the grill, writes the PRD, and launches the chain, which runs the PRD critic loop. It never runs a critic itself.
- Decisions are committed once, after the PRD is approved: `docs/decisions.md` only, on the scope branch, via the `commit` skill. `update-decisions` records; this skill commits.
- The state file does not change during the critic loop or while the PRD waits for the user.
- A pick becomes a decision only if it is hard to reverse and someone will need to understand it later.
- The PRD is approved by the user, after the critic loop has run. A change the user asks for gets one more critic round, on the changed sections only, before the approval.
- The session has opinions: it recommends an option for every question, and pushes back on a critic finding or a requested change on the merits, never by default.
- `.state.md` stays out of every commit. Verify with `git status` that it still shows as ignored.
- This skill is self-contained. It inlines the rules it needs and references only committed files: the scope file, `docs/decisions.md`, `docs/system-map.md`, and `scripts/run-chain.ps1`, and the `write-prd`, `update-decisions`, `commit`, and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
PRD: <written | updated> — current/prd.md
Decisions recorded: <count> in docs/decisions.md
Decisions commit: <hash | none — no decisions this session>
Critic loop: <clean | max-rounds>, <n> rounds
State: Kanban, last completed Planning Session
Chain: running in the background — next stop: User Review
Next: keep this session open; closing it stops the chain.
```

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the scope branch | Stop. The Planning Session runs on the scope branch |
| Scope file or milestone file missing | Stop, tell the user to add the scope (or milestone) first |
| Kanban already exists | Stop. The PRD is already written and kanban created — the work is past Planning Session |
| The critic loop ends at max-rounds | Present what is still open; the user decides whether to approve, change, or answer the open calls |
| The user changes the PRD at the gate | Opinion first, then recheck: archive `current/critic/prd/`, seed `recheck-base.md`, write-prd, relaunch the chain |
| A critic finding is wrong | The triage rejects it with a reason; the user sees it at the gate and may overrule it |
| User ends the session mid-loop | The state file still reads Current Planning Session, Last completed Scope (or Planning Session). Re-invoke this skill to continue — a PRD on disk marks it as a continuation |
| User approves the PRD | Commit the decisions, update-state to Kanban, relaunch the chain: it creates the kanban and runs the cards on its own |
