---
name: implementation-critic
model: opus
description: "Runs the Implementation critic on a built feature in a fresh context: reads the task list, the spec, and the code, runs the full test suite and lint, and checks five questions — acceptance coverage, correctness against the spec and locked decisions (including regressions), scope and traceability, code quality, and Documentation drift — and reports only failures, with evidence. Used by the Implementation critic loop (scripts/run_critic_loop.py --loop implementation): 2-3 critic runs in parallel and one triage run per round, which turns accepted findings into fix tasks. The user may also invoke /implementation-critic in a fresh session. Not for fixing code, triaging feedback by hand, or verifying Documentation."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(git diff *)
  - Bash(git merge-base *)
  - Bash(git show *)
  - Bash(git blame *)
  - Bash(wc *)
  - Bash(grep *)
  - Bash(mkdir -p artifacts)
  - Bash(python scripts/run_tests.py*)
  - Bash(python scripts/run_lint.py*)
---

# implementation-critic

## Trigger

The Implementation critic loop (`scripts/run_critic_loop.py --loop implementation`), started by the chain after the task loop has finished every task and the state is at User Review, runs this skill unattended: 2 or 3 critic runs in parallel, then one triage run, each a fresh process (see Critic run and Triage run, below). Accepted findings become fix tasks, which the loop builds before the next round; findings that need the user's call wait for User Review. The user may also invoke `/implementation-critic` in a fresh session; that run reports in the Output format instead of writing a findings file. A session that implemented tasks, ran `implement-tasks`, or ran `user-review` never runs it.

## Objective

Run the Implementation critic on the built feature. Answer five questions: acceptance coverage, correctness, feature and traceability, code quality, and Documentation drift. Each question passes or fails with evidence. Report the findings for the user to carry into `user-review`. Nothing else. This skill checks. It does not fix code, edit the spec or task list, triage, or decide. The user decides.

This is the generator critic pattern. Task runs generated the code from the task list. The critic checks it here, in a context that did not produce it.

The aim is good work: code that does what the spec says, proven by tests that would catch it breaking, with Documentation that matches. The user wants only the criticisms, so the report holds failures and nothing else. That is not a hunt for faults. A feature with nothing wrong gets the no-findings report, and that is the expected outcome.

## Context

Always read the task list, the spec, and the code. Read these, in this order, before checking. Load only what the check needs.

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `.workflow/tasks.md` — every task: Acceptance, Tests, Code files, Status, `- Feedback:` notes, and `- Found:` lines.
3. `.workflow/spec.md` — the plan the code must match. Include the rules that apply to every subsection (time source, boundaries, parents, coordinates), the Constants table, the Existing tests table, and Inputs, including any User Review refinements.
4. The feature file, in `docs/features/` — what was planned before the Planning Session: Scope in, Scope out, Locked decisions, Done criteria. A pick in the spec wins over it, and it is never edited: a stale line there is not a finding.
5. `docs/decisions.md` — the index, then every entry the diff touches: the ones the spec links, and what a search for the name of each changed system, constant, and behavior finds. A rule an old entry sets for all projectiles binds a new one.
6. The conventions file `workflow.json` names under `conventions` — how the code is written, and its review checklist.
7. The feature diff: `git diff --stat <base>..HEAD` and `git log --oneline <base>..HEAD`. `<base>` is the milestone branch, named after the milestone file. Then read the code: every new or changed game file in full, and every changed test file. This is not optional. A green suite proves only that the tests pass, not that they test the spec.
8. `docs/system-map.md` and the Documentation files in `docs/documentation/` that the task list's "Documentation to update" lines name, plus any Documentation file that mentions a symbol the scope changed or removed.
9. For the sweeps (steps 4 and 6): the readers of every symbol the feature added, changed, or removed, found with Grep across the game code, `tests/`, and `docs/`. Read only the matching lines and enough around them to judge.

Never load `docs/brainstorm.md`. Never load all features or all Documentation at once. Read the code that the diff and the sweeps point to. Do not read unrelated systems.

## Process

### 1. Guard — run first, before checking

Run `git status`, `git branch --show-current`, and `git log --oneline -3`. Stop, check nothing, and report the current state and what to invoke instead, if any of these is true:

- `.workflow/state.md` is missing.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
- The current git branch is not the feature branch, which is named after the feature file.
- `.workflow/spec.md` or `.workflow/tasks.md` does not exist.
- A task on the task list is not `Done`. The loop is not finished, so the critic would check half-built work.
- The working tree has uncommitted changes to game code or tests. The critic checks committed work. Name the files.
- The feature file, the milestone file, or the milestone branch is missing. Files on disk win.
- This context implemented a task, ran `implement-tasks`, or ran `user-review`. The session that produced the work never critiques it. Tell the user to start a fresh session (or run `/clear`) and invoke this skill there.

### 2. Run the suite and lint

Run these before reading closely. Their output is evidence, and a red suite reframes everything else.

- Run the full suite: `python scripts/run_tests.py`. It can take several minutes, so give the call a long timeout.
- Read its last line, `TESTS_RESULT`. `setup-failure` means no test ran: report it as a failure, not a pass. Any failed or errored test is a Question 1 failure.
- Collect the `SCRIPT ERROR`, `ERROR:`, and `WARNING:` lines from the run output. For each, find the file and line, and check with `git blame` and `git merge-base --is-ancestor <commit> <base>` whether it came from this feature. Report only warnings and errors this feature introduced. An `ERROR:` that a test provokes on purpose (a `push_error` path under test) is expected, not a finding.
- Run `python scripts/run_lint.py <files>` on every source file the feature diff changed. Any problem is a Question 4 failure.

### 3. Build the trace

Map each piece of the plan to the code and tests. Keep the trace in context. Do not write it to disk.

- **Criterion → test.** For each task, take each Acceptance criterion and its test from the task's Tests line. Grep the test function by name. Read it and confirm three things: it sets up the Given, it performs the When, and it asserts the Then with the numbers the criterion states. A `(no-change)` criterion needs an assertion that would fail if the thing changed.
- **Spec → code.** For each Design details subsection, find the code that implements it. Do the same for each rule that applies to every subsection, each edge case, each missing-input rule, and each constant (name and value in the project's constants file).
- **Diff → task.** For each file in the feature diff, find the task whose Code files list names it. Also find each task Code file that the diff does not contain.
- **Feedback → change.** For each `- Feedback:` note, confirm the change it names is in the code, the tests, the spec, and the task's Acceptance.

### 4. Question 1 — Acceptance coverage

Every criterion is proven by a test that would fail if the behavior broke. Fail the question for each of these, with evidence:

- The suite has a failed or errored test, or zero tests ran.
- Behavior the feature added beyond the criteria has no test: a guard, a refusal, a second class that needs the same rule. Read each new branch in the diff, and each Behavior line the Documentation gained, and find the test that fails without it. Rank it as `.claude/skills/documentation-critic/SKILL.md` step 5 does: blocking when a break would cost the player something, change a combat number, or leave them stuck; minor when it would only look different.
- A criterion has no test: the task's named test does not exist, or no test checks that criterion.
- A test exists but does not prove its criterion. It asserts something weaker (a count but not the value, "less than" where the criterion says "exactly"). Or it never reaches the When. Or it only passes because of its setup (it asserts a value the test set itself).
- A `(no-change)` criterion has no assertion that could fail.
- A timed criterion is checked on the wrong side of its boundary. For example, it asserts at the exact interval instead of the spec's offset past the event, so the result depends on tick rounding.
- An existing test was edited, but the spec's Existing tests table does not list it, or the edit does not match the table's new expectation. Find these from the diff of test files that existed at `<base>`, comparing the removed and added `func test_` lines and asserts.
- A test the table says to delete or rewrite is still in its old form.

### 5. Question 2 — Correctness against the spec and locked decisions

The code does what the spec and the locked decisions say, on every path. A locked decision is one in `docs/decisions.md` that is not superseded, a feature lock, or built behavior recorded in Documentation. Fail the question for each of these, with evidence:

- The code differs from a Design details rule, an edge case, or a missing-input rule. Quote the spec line and the code line.
- A constant in the project's constants file has a value that differs from the spec Constants table, or the code uses a literal where the spec names a constant.
- A rule that applies to every subsection is broken somewhere: a `Timer` node where the spec says to add up `delta`, a node added to the wrong parent, local coordinates where global ones are required. Grep for it across all the new code, not only where it was expected.
- A side path breaks a rule. Grep every caller that reaches the changed behavior, not only the main entry point. For example, if a rule says "takes no damage" or "no energy", find every path that deals damage or grants energy because of a hit (projectiles, abilities, area effects, signals emitted on hit). Then check that each one respects the rule. A rule enforced on the main method but bypassed by a sibling path is a finding.
- Regression: built behavior from an earlier feature changed with no decision behind it, or a reader of a changed or removed symbol (a caller, scene, signal listener, or test) was left reading something that no longer exists or now means something else.
- A state-machine or loop path can reach a state it cannot leave under conditions the spec defines as possible: a missing input, a value at its limit, or geometry the spec names. The path and the conditions must be concrete and reachable today. A risk under conditions that do not exist yet is a note (`Check:`), not a failure.
- The code calls a method, reads a property, or listens to a signal whose real shape (arguments, type, timing) differs from what the calling code assumes.

### 6. Question 3 — Feature and traceability

What was built traces to the feature, the decisions, and the spec. The plan documents agree with each other. Fail the question for each of these, with evidence:

- The code builds something that no spec subsection or task asks for, or something the feature lists as Scope out.
- The spec (often its User Review refinements) contradicts a lock in the feature document, a decision, or Scope out, and no pick in the spec says it replaces it. Quote the lock and the spec line.
- The code invents something without a Planning Session pick: a character name, dungeon name, boss name, story, lore, art, hub, gacha, gear, set, or a new system.
- A Done task's Acceptance contradicts the current spec, or contradicts a later task that superseded it. Example: a later task rewrote the counts and the earlier task still states the old ones.
- A `- Feedback:` note's change is missing from the code, the spec, or the task's Acceptance.
- A `- Found:` line has no recorded outcome (accepted, fixed, or parked).
- A file in the feature diff belongs to no task's Code files, or a task's Code files names a file the diff never touched. Report only real gaps, not a generated file that sits next to a listed one.
- A Done criterion in the feature has no spec subsection and no task that builds it. Or the code meets it only through a tuned number that differs from the feature's number. In that case, if the feature's Numbers section makes that number a placeholder, it is a note, not a failure.

### 7. Question 4 — Code quality

The code follows the coding conventions and holds up when the next feature builds on it. Fail the question for each of these, with evidence:

- `run_lint.py` reports a problem on a changed file.
- A warning or error in the test run was introduced by this feature (step 2).
- The code breaks a rule in the coding conventions inlined in `.claude/skills/implement-tasks/SKILL.md`. Quote the rule.
- A number that is a gameplay value is written inline instead of coming from the project's constants file. A safety bound the spec marks as "not a tuning value" is fine.
- The same logic exists in two places where the spec names one shared component. Example: a second firing path beside the shared spawner, or a second hit check beside the shared component.
- A class or method doc comment describes behavior the code no longer has: a stale value, a removed step, or a dependency that is gone.
- Dead code: a function, constant, signal, or node that nothing reads, left by a removal the spec asked for.

Do not fail the question for a style preference that no convention, lint rule, or spec rule states.

### 8. Question 5 — Documentation drift

The Documentation and the System Map describe the code as it is now. Fail the question for each of these, with evidence:

- A Documentation file states a value, behavior, or count the code no longer has. Grep `docs/` for every symbol the feature removed or renamed, every old value named in a `- Feedback:` note (the "X → Y" pairs), and every class whose base type changed.
- A "Limitations", "Stubs", or "not yet" line describes something this feature has since built.
- A "Limitations" line this feature added describes behavior that the spec or a decision in `docs/decisions.md` rules out. Read every added line, and search both for the thing it names (for example, an arrow that "keeps the angle it was fired at" against a decision on how arrows are drawn). The fault is in the code, not the line: report it under Question 2.
- A Documentation file's Files list or Tests list leaves out a file the feature added for that system, or lists one that is gone.
- `docs/system-map.md` leaves out a Documentation file that exists, describes a system in terms this feature made false, or has Relationships that leave out a dependency the code now has.
- A Documentation file says a system has no Documentation, or points to the wrong file, when the system's Documentation exists.
- A Documentation file claims a rule holds that a Question 2 finding shows is broken. Report the code finding under Question 2, and the Documentation claim here only if fixing the code would not make it true.

`verify-documentation` rebuilds the System Map's Build order line for the feature later. Its absence is not a finding here.

### 9. Notes — outside the five questions

List as notes, without affecting the verdict:

- `Check:` items: a suspicion not confirmed from the files, or a risk that needs conditions that do not exist today.
- A feature Done criterion whose number differs from the code only because the feature's Numbers section made it a placeholder and playtest tuned it.
- An older warning that this feature's tests make louder, but did not introduce.

### 10. Filter, then report

Before reporting, drop every finding that cannot be backed with evidence from the files: a file and line, a quote, a test name, or a command's output. A suspicion goes to Notes as `Check:`, never into a question's failures.

For each finding, ask: is this failure real today, with the code, numbers, and room geometry on disk? If it needs a future change to fail, it is a note.

Report each root cause once. If one problem shows in several places (one stale value in three Documentation files), it is one finding that names every location. If one place has two separate problems, they are two findings.

For each finding, give:

- the location: file and line, or the spec or task list section;
- what is wrong, in observable terms;
- the evidence;
- the smallest change that would fix it, or, for a bug, the observable check that will show it is fixed (the shape `user-review` takes).

Do not write the fix. Do not propose new design. If a fix needs a new pick or a decision, say it goes back to the Planning Session or to a decision through `user-review`.

Within each question, order the findings most severe first. A wrong behavior a player can hit comes before a stale comment.

Report negative findings only. No praise, no summary of what is good, no list of passing questions, no `none` lines. Leave a question with no findings out of the report. Include Notes only if there are notes.

The verdict is `passed` only if no question has a failure. Report in the shape in Output, then stop. The user copies the report into `user-review`.

## Critic run (one critic in a critic loop)

`scripts/run_critic_loop.py` starts 2 or 3 of these in parallel, each in a fresh context, and names in the prompt the loop, the round, this critic's number, what to check this round, the rejected log, and the findings file to write. A critic run follows the Process above, from the guard on, with these differences:

- **A checklist, not a hunt.** Give every checklist item a verdict, in order: `pass`, or a finding. What was checked must be countable. "No findings" is a valid result; a critic is not expected to find something.
- **This round's feature.** Round 1 checks all of the work. A later round checks only what changed since the round before (the prompt names how to see it) plus every item that failed in the previous triage.
- **Evidence, or it is not a finding.** Each finding names where (file and line, or document and section), what is wrong, and the concrete failure it causes. A finding without evidence is not written.
- **Severity.** Each finding is `blocking` or `minor`. Blocking: code that does not match the spec or a task, an acceptance criterion with no test, invention, scope creep, docs drift, or a coding convention the code breaks. Wording and style are `minor`.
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

After the critics, `scripts/run_critic_loop.py` starts one triage run in a fresh context, as the writer of the work: a fresh session standing in for the task runs that built the feature. The prompt names the findings files, the rejected log, and the open-calls file.

1. Read every findings file of the round. Merge findings that describe the same problem into one, keeping the strongest evidence.
2. Check each merged finding against the work directly. Give it one verdict, with the evidence for it:
   - **accept** — it is right, and it is in this loop's remit;
   - **reject** — it is wrong, out of scope, already handled, or a duplicate of a rejected finding with no new evidence. Rejecting is expected when a finding is wrong: push back on the merits, never accept by default to make the list shorter;
   - **needs the user's call** — it needs a design decision, or a change to a locked decision or the feature.
3. Apply every accepted finding: add one fix task per accepted finding (or per group of findings in one system; every finding that changes only documents goes in one task together) to `.workflow/tasks.md`, at the end, with the next task number, Status `To do`, Depends on `none` unless it needs another fix task, an Acceptance that states the observable fix, the Tests that prove it, and a `- Feedback (1): critic, round <n>: <finding title>` line. A fix task is a Minor change: it never changes a spec section. A minor finding that only asks for a test gets no task: its line in the triage file is the record.
4. Append each rejected finding to the rejected log (`- <title> — rejected: <reason>`), and each needs-call finding to the open-calls file (`- <title> — <the question for the user>`). Never delete a line from either.
5. Write the triage file: one line per merged finding — its title, its severity, its verdict, and the reason. End with `Accepted blocking: <k>`.
6. Print `TRIAGE_DONE accepted_blocking=<k>`, where k counts the accepted `blocking` findings. Accepted `minor` findings are applied but do not count: they do not start another round.

## Rules

- Always read the task list, the spec, and the code. A review that skips one of them is not this skill.
- This skill is read-only. It never edits code, tests, the spec, the task list, the feature, the decisions log, Documentation, or `.workflow/state.md`, and it never commits, merges, or pushes. Its only writes are the test run's output in `artifacts/`.
- It runs in a fresh context, never in a session that implemented tasks or ran `user-review`.
- It runs the full suite and lint itself. It never trusts "tests green" from the state, the task list, or a commit message.
- It checks only the five questions: acceptance coverage, correctness, feature and traceability, code quality, and Documentation drift. Everything else is a note.
- Every failure carries evidence from the files or the run output. No evidence, no failure. A risk that is not real today is a note.
- A rule is checked on every path that can break it, not only the path the task built.
- The report holds negative findings only. It never praises the work and never lists what passed. It does not seek findings for their own sake. Good work gets the no-findings report.
- The report is copy-pastable: one fenced code block, with nothing before or after it.
- It does not triage. Minor or Major is decided by `user-review` with the user. It does not re-litigate a decision or propose a design.
- It does not change the state. The state stays at User Review.
- The user decides. The verdict is a recommendation that the user carries into `user-review`. The user may accept the work with findings noted.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.workflow/state.md`, `.workflow/spec.md`, `.workflow/tasks.md`, and the coding conventions inlined in the `implement-tasks` skill.
- If a step fails (the suite cannot start, or a file is missing), stop, report it, and wait for the user to direct the fix.

## Output

Report exactly this shape when the skill succeeds, using the templates below. The whole report is one fenced code block (` ``` `) and nothing else: no text before it and no text after it. The user copies it in one piece into `user-review`.

If there are findings, use the findings template. List only the questions that failed, in question order. Include the Notes block only if there are notes. A report with notes but no failed question is `passed`.

If there are no findings and no notes, use the no-findings template, exactly.

If the skill stopped at the guard, report instead: the current state, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.workflow/state.md` missing | Stop, report it |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the feature branch | Stop, report it |
| `.workflow/spec.md` or `.workflow/tasks.md` missing | Stop, report it |
| A task is not `Done` | Stop. The loop is not finished. Name the task |
| Uncommitted game code or test changes | Stop. Name the files. The critic checks committed work |
| This context implemented tasks or ran user-review | Stop. Tell the user to start a fresh session and invoke this skill there |
| The suite runs zero tests | Fail Question 1: setup failure, not a pass |
| The suite cannot start (`run_tests.py` reports a setup failure) | Stop, report it |
| A warning or error in the run predates the feature | Not a finding. Leave it out, or put it in a note if this feature's tests make it louder |
| An `ERROR:` comes from a test that provokes it on purpose | Expected. Not a finding |
| A rule holds on the main path but a sibling path bypasses it | Question 2 finding. Name the sibling path's file and line |
| A risk needs conditions that do not exist today | Note, as `Check:` |
| A User Review change contradicts a feature lock, and no pick says so | Question 3 finding. It goes back through `user-review` as a pick |
| A Done task's Acceptance was superseded by a later task | Question 3 finding: the task and the later task disagree |
| A Documentation file is stale | Question 5 finding. Grep for the stale value across all of `docs/` and report every location once |
| A fix needs a new pick | Name the question and say it goes back through `user-review` to the Planning Session or a decision. Do not propose the pick |
| A re-run after fixes | Run all five questions again on the whole feature, not only the earlier failures |
| The user asks the critic to fix something | Decline. `user-review` triages, and the loop fixes. This skill only checks |

## Template

Findings template. Leave out every question with no findings, and the Notes block if there are no notes.

````
```
Implementation critic: <passed | failed> — <feature file>, branch <feature branch> @ <short sha>
Suite: <n> tests, <n> failed | Lint: <clean | n problems>

1. Acceptance coverage: FAIL
   - <task id> — "<criterion quote>" — <no test | test <name> asserts <what> instead> — fix: <smallest change>
2. Correctness: FAIL
   - <file:line> — <what is wrong, observable> — evidence: <spec quote | decision title | code line | run output> — known fixed: <observable check>
3. Feature and traceability: FAIL
   - <spec / task list / feature location> — "<quote>" — <conflicts with "<feature or decision quote>" | no task | not applied> — fix: <smallest change | back through user-review: <question>>
4. Code quality: FAIL
   - <file:line> — <what is wrong> — <convention quote | lint output> — fix: <smallest change>
5. Documentation drift: FAIL
   - <doc file:line[, file:line]> — "<stale quote>" — code: <file:line or value> — fix: <smallest change>

Notes (do not affect the verdict):
- <location> — <note | Check: <unconfirmed suspicion or future risk>>
```
````

No-findings template:

````
```
Implementation critic: passed — <feature file>, branch <feature branch> @ <short sha>
Suite: <n> tests, 0 failed | Lint: clean
No findings.
```
````
