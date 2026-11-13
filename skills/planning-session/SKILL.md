---
name: planning-session
model: opus
description: "Runs a Planning Session: grills the user with questions about a scope, records the picks as decisions, confirms shared understanding, writes the PRD, and waits through the Post-PRD Critic loop (the user runs the critic in a separate context and brings the findings back) until it passes. Use when the user says plan a scope, start a Planning Session, or invokes /planning-session. Not for writing a PRD on its own, running a critic, updating a PRD from User Review feedback, or implementing a card."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
---

# planning-session

## Trigger

The user invokes `/planning-session`. Only the user invokes this skill.

## Objective

Plan one scope: grill the user with questions, record the picks as decisions, confirm shared understanding, write the PRD, wait through the Post-PRD Critic loop until the critic passes, and commit the decisions. Nothing else. This skill never runs the critic.

## Context

Read these files, in this order, before asking the first question:

1. `.state.md` — the current node, scope, milestone, and last completed node.
2. The scope file, in `docs/scopes/` — the scope being planned.
3. `docs/decisions.md` — the decisions already recorded.
4. The PRD, in `current/prd.md` — only if it exists (a critic-loop continuation).
5. `docs/system-map.md` — the systems already built, so the plan fits the whole game.

This skill reads only the files above.

The PRD is written by write-prd (dispatched in step 5). The critic is not run in this session or by Claude: the user runs it in a separate fresh context and brings the findings back.

## Process

### 1. State guard — run first, before any questions

Read `.state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- Current node is not `Planning Session`. This skill runs only after a scope is added.
- The current git branch is not the scope branch. Derive the expected branch from Scope: the scope branch is named after the scope file.
- The scope file or the milestone file is missing. Files on disk win.
- The files on disk contradict `.state.md` — a kanban already exists. The PRD is already written and kanban created, so the work is past Planning Session. Files on disk win.

A PRD on disk is not a contradiction. It marks a critic-loop continuation. Read that after the guard passes, in step 2.

### 2. Read Last completed and pick the behavior

Read Last completed AFTER the guard passes. The guard does not check it. It tells the skill where the call came from:

- `Scope`, and no PRD on disk — a fresh session. No PRD exists yet. Start the grill from the scope file.
- A PRD exists on disk, and Last completed is `Scope` or `Planning Session` — a critic-loop continuation. The session ended mid-loop. First play back the settled picks and decisions from the PRD and the decisions log and confirm them with the user, so a resumed session does not re-grill decided questions. Then read the PRD and pick up where the loop left off. Ask the user for the critic findings if they are not in the prompt.

### 3. Grill the user

Ask the questions the scope needs, one at a time. Do not ask a question whose answer depends on an unanswered question. Ask only when the answer would change what gets built. Never ask the user for anything answerable from the files on disk or the codebase — look it up instead.

Cover the systems, the mechanics, the numbers, the edge cases, the error states, the testability, the out-of-scope, the tradeoffs, and what modules and systems the scope touches — everything the PRD needs. Record each answer as a pick.

Give every question a recommended answer, with reasoning. For a short-answer question, give a Suggested answer instead. "Yes" accepts the recommendation.

When a question is really a choice between approaches, present 2–3 options with their tradeoffs, recommend one, and ask the user to pick.

A pick becomes a decision only if it is hard to reverse and someone will need to understand it later. Most picks go into the PRD only; roughly 5–10 per session become decisions. Record each decision by invoking the `update-decisions` skill, as it is decided. The decision is in context: its title, the context (why it was needed), the decision itself, its consequences (what changes if it is wrong), and the rejected options (the alternatives considered and why they lost). If it changes a locked decision, name the decision it supersedes.

Stop when every coverage category is answered or the user says done. Then output a short coverage summary: which categories were covered and which questions remain open, if any.

### 4. Confirm shared understanding

After the grill, play back a short written summary of the picks and get the user's confirmation before dispatching `write-prd`. Do not act on it until the user confirms.

### 5. Write the PRD

After the user confirms, dispatch the `write-prd` skill to write the PRD in `current/prd.md` from the picks and the confirmed summary.

### 6. The Post-PRD Critic loop

After `write-prd` writes the PRD, stop and wait. Do not run the critic, and do not review the PRD as a stand-in for it — the session that produced the work never critiques it. The user runs the Post-PRD Critic (`/post-prd-critic`) in a separate fresh context and brings the findings back into this session. The critic checks contradictions, scope expansion, testability, and length, and reports only failed questions; a report of `passed` with `No findings.` (or with notes only) is a pass.

When the user brings the findings back:

- If the critic passed: approve the PRD and go to step 7. Approving the PRD includes the critic check — the PRD is approved after it passes.
- If the critic failed: fix only the failed question or questions. Update the PRD by dispatching `write-prd` again, in-session, then stop and wait for the user to re-run the critic. Repeat until the critic passes. There is no limit on critic rounds: take every round of findings the user brings. Do not count rounds against the user or suggest the loop is running out. The user alone decides to continue, park the PRD, or accept it with findings noted.
- If the critic findings are unclear about which questions failed, stop and ask the user to clarify.

A critic-fail fix is not a skip case — the critic re-runs after every fix.

The critic runs for every PRD this skill produces.

The loop stays inside this session. The state file does not change during the loop.

### 7. Commit the decisions, update the state, then stop

After the critic passes and the PRD is approved, commit the decisions recorded in this session. Run `git status`. If `docs/decisions.md` has changes, invoke the `commit` skill with only that file, on the scope branch, as `docs(decisions): Record Scope [nn] Planning Session decisions`. If it has no changes (no pick passed the decision threshold), skip the commit. The PRD is never committed. If the commit fails, stop and report it — do not update the state.

Then invoke the `update-state` skill with the argument `Kanban`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome.

Then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.

## Rules

- This skill runs the grill and waits through the critic loop. It never runs the critic. The user runs the critic in a separate fresh context and brings the findings back.
- Decisions are committed once, after the PRD is approved: `docs/decisions.md` only, on the scope branch, via the `commit` skill. `update-decisions` records; this skill commits.
- The critic loop stays inside this session. The state file does not change during the loop.
- A pick becomes a decision only if it is hard to reverse and someone will need to understand it later.
- The PRD is approved only after the critic passes. Approval includes the critic check.
- `.state.md` stays out of every commit. Verify with `git status` that it still shows as ignored.
- This skill is self-contained. It inlines the rules it needs and references only committed files: the scope file, `docs/decisions.md`, `docs/system-map.md`, and the `write-prd`, `update-decisions`, `commit`, and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
PRD: <written | updated> — current/prd.md
Decisions recorded: <count> in docs/decisions.md
Decisions commit: <hash | none — no decisions this session>
Critic: passed
State: Kanban, last completed Planning Session
Next: the user starts a fresh session (or runs `/clear`).
```

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Current node is not `Planning Session` | Stop, do no work, tell the user the current node and the skill for that node |
| Not on the scope branch | Stop. The Planning Session runs on the scope branch |
| Scope file or milestone file missing | Stop, tell the user to add the scope (or milestone) first |
| Kanban already exists | Stop. The PRD is already written and kanban created — the work is past Planning Session |
| Critic fails | Fix only the failed question or questions via write-prd, then stop and wait for the user to re-run the critic |
| Critic fails again, any number of times | Fix the failed points via write-prd and wait for the next critic round. No round limit — the user decides when to stop |
| Critic findings are unclear | Stop, ask the user to clarify which questions failed |
| User ends the session mid-loop | The state file still reads Current Planning Session, Last completed Scope (or Planning Session). Re-invoke this skill to continue — a PRD on disk marks it as a continuation |
| User asks to create kanban in the same invocation | Stop after the PRD is approved. The kanban is created separately, after the context clears |
