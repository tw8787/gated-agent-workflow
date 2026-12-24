---
name: documentation-critic
model: opus
description: "Runs the Documentation critic on a feature's Documentation in a fresh context: checks every Documentation file the cycle changed, and the file of every system that depends on a changed system, against the code and the tests, for missing behavior, wrong behavior, and untested behavior only, and reports each failure with evidence. Used by the Documentation critic loop (scripts/run_critic_loop.py --loop documentation) at Verify Documentation: 2-3 critic runs in parallel and one triage run per round, which turns accepted findings into fix tasks. Not for writing Documentation, checking the Files, Tests, and Constants lists or the links (the docs sync test does that), or style."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(git diff *)
  - Bash(git show *)
---

# documentation-critic

## Trigger

The Documentation critic loop (`scripts/run_critic_loop.py --loop documentation`) runs this skill unattended at Verify Documentation, after the gaps are filled and the System Map is rebuilt: 2 or 3 critic runs in parallel, then one triage run, each a fresh process. There is no separate user approval of the Documentation; this critic replaces it, and the user's invocation of finish-feature is the approval. A session that wrote or verified the Documentation never runs it.

## Objective

Check that the Documentation states what the code does, completely and correctly, and that every stated behavior is proven by a test. Three questions, and only these:

1. **Missing** — does the code have a behavior the file does not state?
2. **Wrong** — does the file state something the code contradicts?
3. **Untested** — does the file state a behavior no test proves?

The code is the truth. A missing or wrong statement is fixed in the Documentation, never by changing the code. This skill checks; the triage run decides and turns accepted findings into fix tasks.

## Context

Read these, in this order. Load only what the check needs.

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `.workflow/tasks.md` — the cycle's tasks and their Documentation to update fields: the files the cycle changed.
3. `docs/system-map.md` — its Relationships: the systems that depend on a changed system. A change to one system can make a file that depends on it wrong without touching that file, so those files are in feature too.
4. The Documentation files the cycle changed. A file of a system that only depends on a changed one is searched, not read (step 2).
5. For each file: the code files its Files section lists, and the test files its Tests section lists — only those.
6. `docs/decisions.md` — only to understand a behavior a file links a decision for. Never to judge the Documentation against the decisions: the code is the truth.

Never load `docs/brainstorm.md`, the features, or the whole codebase.

## Process

### 1. Guard — run first, before checking

Stop and report the state, if any of these is true:

- `.workflow/state.md` is missing.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
- The current git branch is not the feature branch (named after the feature file).
- `.workflow/tasks.md` is missing: the files the cycle changed cannot be found.

### 2. Build the feature

Two lists make the checklist:

- **Changed files:** every file a task names in its Documentation to update field. One item per file, and inside each file, one item per Behavior bullet. Steps 3 to 5 apply in full.
- **Lines elsewhere that name a change:** from the feature diff, list the names the cycle changed or removed (classes, methods, signals, constants, items) and the values it changed. Grep the rest of `docs/documentation/` for them. Each matching Behavior bullet is one item, and only step 4 applies: is it still true? Do not read those files whole, nor the code behind their other lines: nothing there changed.

### 3. Missing

For each file, read its code. List each observable behavior the code has — what happens, under what condition, with what value — that no Behavior bullet states. An internal detail (a private helper, a cache) is not a behavior. A behavior only another system's file should state is not missing here.

### 4. Wrong

For each Behavior bullet, find the code that implements it. A bullet the code contradicts — a different value, a different condition, a behavior the code no longer has — is wrong. A number with the wrong unit, or a constant whose value differs from the code, is wrong.

### 5. Untested

For each Behavior bullet, find the test that proves it, in the files the Tests section lists. A bullet with no test that would fail if the behavior broke is untested. A test that only restates a constant's value does not prove a behavior.

Rank it by what a break would cost, not by how it reads:

- **blocking** — a break would lose the player something (an item, gold, energy, progress, a run, a setting), change a combat number, leave the player stuck, or break a rule in a decision. Example: "a drop the game cannot place leaves the item in its slot". If that breaks, the item is gone.
- **minor** — a break would only look or read a little different. Example: "the panel has a 1 px border". It gets a line in the triage, and no test and no round of its own.

When unsure, name the worst thing a player would notice. If that is hard to name, it is minor.

### 6. Not in this check

- The Files, Tests, and Constants lists and every relative link: a docs-sync test, where the project has one, checks them at every commit; where it has none, check them here.
- Wording, style, and format.
- Whether the behavior is the right design: that was decided before the code was written.

## Critic run (one critic in a critic loop)

The loop starts these in parallel, each in a fresh context (2 in round 1, then 1), and names in the prompt the round, this critic's number, what to check this round, the rejected log, and the findings file to write. Follow the Process above, with these rules:

- **A checklist, not a hunt.** Give every item on the checklist a verdict: `pass`, or a finding. "No findings" is a valid result; a critic is not expected to find something.
- **This round's feature.** Round 1 checks the whole checklist. A later round checks only what changed since the round before (the prompt names how to see it) plus every item that failed in the previous triage.
- **Evidence, or it is not a finding.** Each finding names the Documentation file and bullet (or, for missing, the file), the code or test file and line that shows the problem, and what is missing, wrong, or untested.
- **Severity.** Missing and wrong are `blocking`: a later plan or build trusts the file. Untested is `blocking` or `minor` by step 5. Wording is `minor`.
- **The rejected log.** Read it first. Do not raise a finding it lists again unless the finding brings evidence the log did not have; say what is new.
- **Change nothing** but the findings file.

Write the findings file in this format, then print the marker the prompt asks for:

```markdown
# Critic findings — documentation, round <n>, critic <k>

## Checklist

- pass — docs/documentation/<system>.md
- F1 — docs/documentation/<system>.md > Behavior bullet <n>

## Findings

### F1 — <blocking | minor> — <missing | wrong | untested>: <one-line title>

Where: docs/documentation/<system>.md > <section or bullet>
Code or test: <file:line>
What: <what is missing, wrong, or untested>
New evidence (only if the rejected log lists it): <what is new>
```

## Triage run (one per round)

After the critics, the loop starts one triage run in a fresh context, standing in for the tasks that wrote the Documentation. The prompt names the findings files, the rejected log, and the open-calls file.

1. Read every findings file of the round. In round 1, also read `.workflow/critic/documentation/verify-findings.md`, if it exists: the checklist failures, coverage gaps, and broken links verify-documentation reported; treat each line as a finding. Merge findings that describe the same problem into one, keeping the strongest evidence.
2. Check each merged finding against the code and tests directly. Give it one verdict, with the evidence for it:
   - **accept** — it is right;
   - **reject** — it is wrong, out of scope (a list, a link, or style), already handled, or a duplicate of a rejected finding with no new evidence. Push back on the merits; never accept by default;
   - **needs the user's call** — an untested behavior whose test would fail against the code as it is: the code does not do what the file states, and the user decides whether the code or the Documentation is wrong.
3. Apply the accepted findings as fix tasks in `.workflow/tasks.md`, at the end, with the next task number and Status `To do`. A minor untested finding gets no task: its line in the triage file is the record. A finding that needs a test goes in one task per Documentation file, with that file's other findings. **Every finding that changes only documents goes in one task together**, whatever files it touches: each task costs a full run of the suite, which proves nothing about a list entry. A task's Acceptance states the observable fix (the statement the file must make, or the behavior a new test must prove); its Tests name any new test; its Documentation to update names the files; and it carries a `- Feedback (1): documentation critic, round <n>: <finding titles>` line. A missing or wrong statement is fixed in the Documentation, because the code is the truth. An untested behavior gets a test, which must pass against the code as it is.
4. Append each rejected finding to the rejected log (`- <title> — rejected: <reason>`), and each needs-call finding to the open-calls file (`- <title> — <the question for the user>`). Never delete a line from either.
5. Write the triage file: one line per merged finding — its system, its title, its severity, its verdict, and the reason. End with `Accepted blocking: <k>`.
6. Print `TRIAGE_DONE accepted_blocking=<k>`.

## Rules

- The code is the truth. A finding never asks for a code change, except through the user's call on an untested behavior whose test would fail.
- Only missing, wrong, and untested. Lists, links, and style are out of this check.
- A critic changes nothing but its findings file. The triage changes only the task list, the triage file, the rejected log, and the open-calls file.
- Every finding carries evidence. A finding without it is not written.
- The Documentation never links to or names the spec, the task list, or a task; a fix task's Acceptance never asks it to.

## Edges

| Scenario | Action |
|---|---|
| No Documentation file changed this cycle | The checklist is the lines elsewhere that name a change; if none, the run is a pass |
| A behavior belongs in another system's file | Not missing here; if that file is in scope, it is missing there |
| A bullet's test exists but would pass if the behavior broke | Untested |
| An untested behavior's test would fail against the code | Needs the user's call: the code or the Documentation is wrong |
| A finding is about a list, a link, or wording | Not a finding; the docs sync test and style are out of this check |
| The rejected log lists the finding, no new evidence | Do not raise it |
