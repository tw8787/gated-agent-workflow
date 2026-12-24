---
name: spec-critic
model: opus
description: "Runs the Spec critic on .workflow/spec.md in a fresh context: checks the spec against the feature, the locked decisions, the existing Documentation, and the code, for contradictions with locked decisions (including regressions to built behavior), scope expansion, testability, and length, judging each section by whether it slices into a good task list that task runs can build into good code, and reports only failures, with evidence. Used by the spec critic loop (scripts/run_critic_loop.py --loop spec), which runs 2-3 critic runs in parallel and one triage run per round, each in a fresh context; the user may also invoke /spec-critic in a fresh session. Not for writing or fixing a spec, running a Planning Session, reviewing code after implementation, or creating a task list."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(wc *)
  - Bash(grep *)
---

# spec-critic

## Trigger

The spec critic loop (`scripts/run_critic_loop.py --loop spec`), started by the chain after `write-spec` has written or updated the spec, runs this skill unattended: 2 or 3 critic runs in parallel, then one triage run, each a fresh process (see Critic run and Triage run, below). The user may also invoke `/spec-critic` in a fresh session; that run reports in the Output format instead of writing a findings file. The session that produced the spec never runs it.

## Objective

Run the Spec critic on `.workflow/spec.md`: answer four questions — contradictions with locked decisions, scope expansion, testability, and length — each pass or fail with evidence, and report the findings for the user to carry back into the Planning Session. Nothing else. This skill checks; it does not fix the spec, re-run the Planning Session, or decide. The user decides.

This is the generator critic pattern: Claude generated the spec in the Planning Session; the critic checks it here, in a context that did not produce it.

The spec is judged by what comes after it. `create-tasks` slices each Design details subsection into 1 to 3 tasks, and each task runs in a fresh `claude -p --model sonnet` process that reads the task and its spec section, writes a failing test, writes the code, and commits — and stops with `NEEDS_INTERVENTION` if it has to invent, creep feature, or fails 3 times. Every question below is asked through that lens (step 3): a gap that a task run would have to fill by guessing, or a change that would break built code, is a finding under the question it belongs to. The lens is a way of reading each section, not a fifth question and not a section of the report.

## Context

Read these, in this order, before checking. Load only what the check needs.

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `.workflow/spec.md` — the spec under check.
3. The feature file, in `docs/features/` — what was planned before the Planning Session: Scope in, Scope out, locked decisions, Done criteria. A pick in the spec wins over it.
4. `docs/decisions.md` — the index, then every entry the spec touches. Search the file for the name of each system, constant, and rule the spec changes: a title does not name everything its entry rules. This session's decisions are not there yet; they are in Picks.
5. The spec's `## Picks` section — every answer the user gave in the Planning Session. A question it answers is settled.
6. The milestone file, in `docs/milestones/` — where the feature sits in the sequence.
7. `docs/system-map.md` — the systems already built and their relationships.
8. The Documentation files in `docs/documentation/` for the systems the spec touches — only those. Find them through the System Map and the systems, signals, and files the spec names.
9. The code and constants files the spec names, and the files listed in the touched Documentation files' Files lists — only those, and only the parts the check needs (signals, constant names and values, public methods and their signatures, existing behavior the spec builds on).
10. For the regression sweep (step 2): the readers of every existing symbol the spec changes or removes, found with Grep across the game code and `tests/`. Read only the matching lines and enough around them to judge the impact; do not load whole files the spec does not touch.

A command that prints more than 30,000 characters is cut off, and the files must be read again: print less than that per command.

Never load `docs/brainstorm.md`. Never load all features, all Documentation, or the whole codebase. Never read `.workflow/tasks.md` beyond checking that it does not exist.

## Process

### 1. Guard — run first, before checking

Run `git status`, `git branch --show-current`, and `git log --oneline -3`. Stop, do no checking, and report the current state and what to invoke instead, if any of these is true:

- `.workflow/state.md` is missing.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. The critic runs only inside a spec critic loop: the Planning Session's, or the recheck at `Tasks` after a Major update.
- The current git branch is not the feature branch. Derive the expected branch from Feature: the feature branch is named after the feature file.
- `.workflow/spec.md` does not exist. There is nothing to check — the Planning Session has not written the spec yet.
- `.workflow/tasks.md` exists. The spec is past the critic.
- The feature file or the milestone file is missing. Files on disk win.
- This context ran the Planning Session or wrote the spec (the grill, the picks, or a `write-spec` dispatch is in this conversation). The session that produced the work never critiques it. Tell the user to start a fresh session (or run `/clear`) and invoke this skill there.

### 2. Build the trace

Before judging, map the spec to its sources. For each Scope in bullet, each Scope out bullet, each Design details subsection, and each constant, record its source: a feature bullet, a pick, a decisions.md entry (by title), an existing Documentation file, or none. Keep the trace in context; it is the evidence base for questions 1 and 2. Do not write it to disk.

Then run the regression sweep. List every existing thing the spec changes or removes: a class's base type, a method signature, a signal, a constant (renamed, removed, or with a new value), a scene's node structure, a table's ids or `create` signature, and any behavior a Documentation file records as built. For each, Grep for its readers in the game code and in `tests/`, and record:

- which callers, scenes, and systems read it, and whether the spec names each one and says what happens to it;
- which existing test files cover it, and whether they keep passing unchanged or must be edited;
- which built behavior must stay the same, and whether a `(no-change)` acceptance criterion protects it.

The sweep is evidence for questions 1 and 3. Keep it in context; do not write it to disk.

### 3. Read each section through the task list lens

Read each Design details subsection as the task run that will build it: a fresh context that has only the task, this subsection, the coding conventions, and the code on disk. While answering questions 1 to 4, ask of each subsection:

- Does it slice into 1 to 3 tasks, each with one goal, acceptance carried from the subsection, named test files, and a named Documentation file to update?
- Can each task be built test-first without inventing anything: a class or file name, a signature, a signal, where a value comes from, how time or randomness reaches the code, which existing node it hooks into? Anything a task run would have to invent is a stop for the loop, and a finding here.
- Does it fit the code that exists: does it reuse the components the spec says it reuses, with the shapes they really have, so the task does not have to rewrite a built system to make the spec true?
- Does the Build order give the tasks an order in which every task's dependencies are already built?
- Will the result be good code: one firing or movement path rather than two, numbers from the constants file, no duplicated logic the spec could have pointed at an existing component for?

A lens failure is reported under the question it belongs to: a mismatch with built code or a regression under question 1, an unsourced addition under question 2, a gap a task would have to invent or a criterion a test cannot check under question 3, too much for one cycle's tasks under question 4. Do not report a lens problem that does not fit one of the four questions; it is a note.

### 4. Question 1 — Contradictions with locked decisions

A locked decision is a decision in `docs/decisions.md` that is not superseded, a decision the feature marks as locked and no pick replaces, or behavior already built and recorded in Documentation or the code. A regression is a contradiction with built behavior, so it is checked here. Fail the question for each of these, with evidence:

- The spec states a behavior, number, or rule that conflicts with a locked decision, and no pick says it replaces it.
- The spec re-litigates a locked decision: it reopens, re-weighs, or rewrites a choice the decisions log or feature already made.
- The spec changes behavior that Documentation records as built (a constant value, a signal, a rule) without a pick or a decision behind the change.
- The spec names a system, signal, file, or constant that exists in the code with a different meaning, name, or shape than the spec assumes — for example a signal with different arguments, or a constant name already used for another value.
- A superseded decision is linked as if it were current.
- A decisions.md link in Inputs points to no entry with that title.
- Regression: the sweep finds a reader of a changed or removed symbol (a caller, a scene, another system, a turret or HUD that reads it) that the spec does not name, so the change would break it or leave it reading something that no longer exists.
- Regression: the spec changes a built system that another feature's Done criteria or Documentation rely on (the run flow, a signal another system listens to, a shared component's defaults), and does not say that behavior stays the same.
- Regression: the spec changes a shared component or table (used by more than the new feature) in a way that changes its behavior for its existing users, with no decision behind it.

Check the code to confirm or refute a specific claim the spec makes about existing systems, and to find the readers in the regression sweep. Quote the code line or Documentation line as evidence.

### 5. Question 2 — Scope expansion

Fail the question for each of these, with evidence:

- A Scope in bullet, Design details subsection, or constant traces to no feature bullet, no pick, and no decision — the trace in step 2 shows `none`.
- The spec builds something the feature lists as Scope out.
- The spec invents, without a Planning Session pick: a character name, dungeon name, boss name, story, lore, art, hub, gacha, gear, set, or a new system.
- A pick changed something from the feature or from a decision, and does not say what it replaces.
- Scope in or Design details say something a pick does not allow.
- A thing appears in neither Scope in nor Scope out but the Design details build it — it is ambiguous, and ambiguity is where expansion hides.

- A subsection would produce a task whose work reaches into a system the feature does not touch, beyond what a decision allows — the task would creep feature even if the spec bullet looks small.

Do not fail the question for refinements in Picks — they are the spec's job. The feature document is never a finding: it is not edited after `add-feature`.

### 6. Question 3 — Testability

Every acceptance criterion becomes one behavior, one automated test, written by a task run before the code. Fail the question for each of these, with evidence:

- A Design details subsection has no acceptance criteria.
- A criterion is not observable in code: it names no state, value, signal, count, or node a test can read. Feel belongs in the Playtest checklist, not in acceptance.
- A criterion uses a vague term with no number: fast, slow, responsive, smooth, sufficient, adequate, appropriate, reasonable, quickly, many, few, large, small, soon, about.
- A criterion with a condition is not in Given/When/Then form.
- A criterion restates the behavior in different words instead of stating what is observably true.
- A criterion expects that something stays unchanged and lacks the `(no-change)` marker, or was dropped because it cannot fail before the code exists.
- A number in Design details has no unit, or does not appear in Constants with its value — or appears in two places with two values, so no one can tell which governs.
- An edge case or error state is missing where the behavior has one: missing input, dead target, empty state, full state, a value at its limit.
- A behavior depends on an Input Map action and does not name it in snake_case.
- A Playtest checklist item can be proven by an automated test (a number, a state, a count) — it belongs in acceptance instead.
- A criterion depends on a system, signal, or node that does not exist in the code and that no Design details subsection or Build order step builds.
- Build order lists a subsection before one it depends on.
- A Design details subsection is too large to slice into 1 to 3 tasks.
- A task run would have to invent something to write the test or the code: a name, a signature, how time, randomness, or a reference reaches the code, which property a test reads, or which existing node a new one hooks into.
- A criterion's words cover more than its author meant — for example "every test in a folder passes unchanged" when that folder holds a test the spec's own changes must edit — so the test either cannot pass or cannot be written as stated.
- Regression: built behavior the spec must keep (from the sweep) has no `(no-change)` criterion protecting it, so a task run can break it with every test still green.
- Regression: an existing test file must change because of the spec, and the spec does not say which file or what the new expectation is, so the task run has to decide what the old test now means.
- A criterion depends on a timing boundary the spec does not fix (inclusive or exclusive at exactly the interval, the tick something happens on), so two correct implementations disagree on the test.

### 7. Question 4 — Length

Count the words of prose in `.workflow/spec.md`, excluding tables and code blocks: `grep -v '^|' .workflow/spec.md | wc -w` excludes the table rows; subtract any code blocks by eye. One page is about 500 words.

- Pass: up to 10 pages (about 5,000 words of prose). The target is 3 to 5 pages (about 1,500 to 2,500 words).
- Fail: over 10 pages. The feature is too big for one cycle: the finding is to split the feature, not to trim the spec.
- Over 5 pages but under 10: pass, and add a note naming the sections that carry the bulk.
### 8. Notes — outside the four questions

Run the rest of the spec review checklist once, quickly, and list what fails as notes. Notes do not affect the verdict. Check: the header is Title, Date, and Purpose only; the sections are the eight sections in order, with no added process sections; headings are sentence case; MUST / MUST NOT / MAY are used and SHOULD is avoided; one term per concept; no code; no restated coding conventions; Assumptions state what would decide each and what changes if wrong; no open questions in the spec.

### 9. Filter, then report

Before reporting, drop every finding that cannot be backed with evidence from the files: a spec quote and, for questions 1 and 2, the source it conflicts with or the absence of a source; for a regression, the reader's file and line. A suspected finding that cannot be confirmed goes to Notes as `Check:`, never into a question's failures.

Report each root cause once. If one problem shows in several places (one wrong lock repeated across Constants and Scope in), it is one finding that names every location. If one place has two separate problems, they are two findings.

A well-written spec is the expected outcome, not a failure of the critic. Check each question honestly and report what is wrong; do not hunt for problems to justify the run, do not lower the bar to produce findings, and do not turn a style preference into a finding. Zero findings is a valid, complete result.

Report negative findings only. No praise, no summary of what is good, no list of passing questions, no `none` lines. A question with no findings is left out of the report. Notes appear only if there are notes.

For each finding, give the location (spec section and subsection), a short quote, the evidence (link or file and line), and the smallest change that would fix it. Do not rewrite the spec and do not propose new design: if a fix needs a pick, say the question goes back to the Planning Session.

The verdict is `passed` only if no question has a failure. Report in the shape in Output, then stop. The user copies the report into the Planning Session, which fixes only the failed questions.

## Critic run (one critic in a critic loop)

`scripts/run_critic_loop.py` starts 2 or 3 of these in parallel, each in a fresh context, and names in the prompt the loop, the round, this critic's number, what to check this round, the rejected log, and the findings file to write. A critic run follows the Process above, from the guard on, with these differences:

- **A checklist, not a hunt.** Give every checklist item a verdict, in order: `pass`, or a finding. What was checked must be countable. "No findings" is a valid result; a critic is not expected to find something.
- **This round's feature.** Round 1 checks all of the work. A later round checks only what changed since the round before (the prompt names how to see it) plus every item that failed in the previous triage.
- **Evidence, or it is not a finding.** Each finding names where (file and line, or document and section), what is wrong, and the concrete failure it causes. A finding without evidence is not written.
- **Severity.** Each finding is `blocking` or `minor`. Blocking: a contradiction with a locked decision, scope expansion, an untestable criterion, or a spec over its length limit. Wording and style are `minor`.
- **The rejected log.** Read it first. Do not raise a finding it lists again unless the finding brings evidence the log did not have; say what is new.
- **Change nothing** but the findings file. Never edit the work, the task list, or another critic's file.
- Write the findings file in this format, then print the marker the prompt asks for:

```markdown
# Critic findings — <loop>, round <n>, critic <k>

## Checklist

- pass — <checklist item>
- F1 — <checklist item>

## Findings

### F1 — blocking — <one-line title>

Where: <file:line, or document > section>
What: <what is wrong>
Failure: <the concrete failure it causes>
New evidence (only if the rejected log lists it): <what is new>
```

## Triage run (one per round)

After the critics, `scripts/run_critic_loop.py` starts one triage run in a fresh context, as the writer of the work: the spec's writer, with the Planning Session's picks as the record. The prompt names the findings files, the rejected log, and the open-calls file.

1. Read every findings file of the round. Merge findings that describe the same problem into one, keeping the strongest evidence.
2. Check each merged finding against the work directly. Give it one verdict, with the evidence for it:
   - **accept** — it is right, and it is in this loop's remit;
   - **reject** — it is wrong, out of scope, already handled, or a duplicate of a rejected finding with no new evidence. Rejecting is expected when a finding is wrong: push back on the merits, never accept by default to make the list shorter;
   - **needs the user's call** — it needs a design decision, or a change to a locked decision or the feature. First look in the spec's Picks: when the user already answered it there, it is an accept, and the edit writes that answer into the spec.
3. Apply every accepted finding: edit `.workflow/spec.md` for each, the smallest change that resolves it, without re-litigating a locked decision. When an edit names, changes, or redefines something existing, Grep its readers and tests first, and name the tests that must change: a fix that breaks a test the spec does not list costs another round. A finding that needs a pick the Planning Session did not make is a needs-call, not an accept.
4. Append each rejected finding to the rejected log (`- <title> — rejected: <reason>`), and each needs-call finding to the open-calls file (`- <title> — <the question for the user>`). Never delete a line from either.
5. Write the triage file: one line per merged finding — its title, its severity, its verdict, and the reason. End with `Accepted blocking: <k>`.
6. Print `TRIAGE_DONE accepted_blocking=<k>`, where k counts the accepted `blocking` findings. Accepted `minor` findings are applied but do not count: they do not start another round.

## Rules

- This skill is read-only. It never edits the spec, the feature, the decisions log, Documentation, code, or `.workflow/state.md`, and it never commits.
- It runs in a fresh context, never in the session that produced the spec.
- It checks only the four questions: contradictions with locked decisions, scope expansion, testability, and length. Everything else is a note.
- Every failure carries evidence from the files. No evidence, no failure.
- Every question is read through the task list lens: would this section slice into tasks that a fresh task run can build test-first into good code, without inventing anything and without breaking built code. The lens is never its own question or report section.
- The regression sweep runs on every spec that changes existing code. A change to built behavior that the spec does not name, protect with a `(no-change)` criterion, or back with a decision is a finding.
- The report holds negative findings only. It never praises the spec and never lists what passed. It does not seek findings for their own sake: a spec with nothing wrong gets the no-findings report.
- The report is copy-pastable: one fenced code block, nothing before or after it.
- It does not re-run the Planning Session, re-litigate a decision, or propose a design. A finding that needs a new pick says so and goes back to the Planning Session.
- It does not change the state. The critic loop stays inside the Planning Session, and the state does not change during it.
- The user decides. The verdict is a recommendation the user carries back; the user may accept the spec with findings noted.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.workflow/state.md` and `.workflow/spec.md`.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds. Use the template below. The whole report is one fenced code block (` ``` `) and nothing else — no text before it, no text after it — so the user copies it in one piece into the Planning Session.

If there are findings, use the findings template. List only the questions that failed, in question order, and the Notes block only if there are notes. A report with notes but no failed question is `passed`.

If there are no findings and no notes, use the no-findings template, exactly.

If the skill stopped at the guard, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.workflow/state.md` missing | Stop, report it |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the feature branch | Stop, report it |
| `.workflow/spec.md` missing | Stop. Nothing to check — the Planning Session writes the spec first |
| `.workflow/tasks.md` exists | Stop. The spec is past the critic |
| Feature file or milestone file missing | Stop, tell the user to add the feature (or milestone) first |
| This context ran the Planning Session or wrote the spec | Stop. Tell the user to start a fresh session and invoke this skill there |
| A spec claim about existing code cannot be confirmed from the named files | Put it in Notes as `Check:`, not a failure |
| A fix needs a new pick | Name the question and say it goes back to the Planning Session; do not propose the pick |
| The spec is over 10 pages | Fail question 4. The finding is to split the feature |
| The spec changes or removes an existing symbol | Grep its readers in the game code and `tests/`; an unnamed reader or an unprotected built behavior is a regression finding |
| The spec touches no existing code | Skip the regression sweep; say nothing about it in the report |
| A task run would have to invent a name, signature, or data path to build a subsection | Testability finding: name what it would have to invent |
| A lens problem fits none of the four questions | Put it in Notes, not in a question |
| A re-run after a critic-fail fix | Run all four questions again on the whole spec, not only the previous failures |
| The user asks the critic to fix the spec | Decline. The Planning Session fixes the spec via write-spec; this skill only checks |

## Template

Findings template. Leave out every question with no findings, and the Notes block if there are no notes.

````
```
Spec critic: <passed | failed> — .workflow/spec.md, <feature file>

1. Contradictions with locked decisions: FAIL
   - <spec section / subsection> — "<quote>" — conflicts with <decision title | Documentation file:line | code file:line> — fix: <smallest change>
   - <spec section / subsection> — "<quote>" — regression: breaks <reader file:line | test file> — fix: <name it and say what happens to it | add a (no-change) criterion>
2. Scope expansion: FAIL
   - <spec section / subsection> — "<quote>" — <no source | in Scope out: "<feature quote>"> — fix: <smallest change | back to the Planning Session: <question>>
3. Testability: FAIL
   - <spec section / subsection> — "<quote>" — <why it is not testable> — fix: <smallest change>
4. Length: FAIL
   - about <n> words of prose (<n> pages), over 10 pages — fix: split the feature

Notes (do not affect the verdict):
- <spec section> — <checklist item that fails | Check: <unconfirmed suspicion>>
```
````

No-findings template:

````
```
Spec critic: passed — .workflow/spec.md, <feature file>
No findings.
```
````
