---
name: verify-documentation
model: sonnet
description: "Verifies the Documentation is complete and correct, fixes stale limitations, rebuilds the System Map, and commits them, before the Documentation critic loop checks the cycle's Documentation against the code and tests. Run by the chain (scripts/run_chain.py) at Verify Documentation, after User Review is accepted; there is no separate user approval of the Documentation - the Documentation critic replaces it, and invoking finish-feature is the approval. Not for writing a system's Documentation from scratch, the critic itself, or deleting the spec and task list."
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
---

# verify-documentation

## Trigger

The chain (`scripts/run_chain.py`) runs this skill unattended at the Verify Documentation step, after the user accepts User Review. The user may also invoke it to resume, at the same step.

## Objective

Verify the Documentation is complete, correct, and consistent; fix stale limitations; rebuild the System Map from all Depends on lists; and commit them. Nothing else. The Documentation critic loop then checks the cycle's Documentation against the code and the tests (missing, wrong, and untested behavior), and its accepted findings become fix tasks. There is no separate user approval: the critic replaces it, and the user's invocation of finish-feature is the approval.

## Context

Read these, in this order, before verifying:

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `.workflow/tasks.md` — every task's Documentation to update field, for the coverage check.
3. `.workflow/spec.md` — the feature's systems, for the coverage check.
4. `docs/documentation/*.md` — all Documentation files.
5. `docs/system-map.md` — the System Map, to rebuild.
6. The code files named in each Documentation file's Files list — verify the Files lists point to files that exist.
7. The milestone file and the feature file — only for the link check (step 3b).

## Process

### 1. Guard — run first, before verifying

Verify the context, then stop and report if any of these is true:

- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
- Not on the feature branch. Derive the expected branch from the feature and milestone in `.workflow/state.md` and compare it to the actual git branch.
- No Documentation files exist in `docs/documentation/`. Nothing to verify. Stop and report it.
- The System Map does not exist (`docs/system-map.md`). Stop and report it.
- The task list does not exist (`.workflow/tasks.md`). Coverage cannot be checked without it. Stop and report it.

### 2. Check each Documentation file

Run the review checklist against every file in `docs/documentation/`:

- The file is for one system, and the title is the system name.
- The Summary is one paragraph, first, and stands alone.
- The Behavior states the observable rules, with numbers and units, one rule per bullet.
- The Constants list the tunable values, their current values with units, and where they live in code. Guesses are marked PLACEHOLDER.
- The Files list the code files that implement this system, one line each, pointing to the files, not restating the code. Every file named exists.
- The Dependencies list what the system depends on, each a link to that system's Documentation file (or named in plain text if its file does not exist yet). The file does not record what depends on it — that is derived in the System Map.
- The Limitations and placeholders state what the system does NOT do yet, and every limitation is still true. A limitation that the code now handles, or that a later task built (for example "no caller yet", "later tasks add X", "only the active character for now"), is a stale limitation.
- The Stubs and fakes state what is not real yet, or say `None.`
- The Tests section lists the test files covering this system (not individual test names), and every file named exists. Every test file for the system's code is listed.
- Nothing in the file restates the code, records a decision (that is `docs/decisions.md`), or documents story or lore.
- The file is short (under 150 lines). If it is over 150 lines, it is two systems — report it for splitting.
- A new file is linked from the System Map.
- If a system was deleted, its entry is removed from the System Map and no other file's Depends on list references it.

If a file fails a checklist item, record the failure and continue checking the other files. Do not fix the file — this skill verifies, it does not write Documentation. Write all failures to `.workflow/critic/documentation/verify-findings.md` (step 5).

Exception — stale limitations. Earlier tasks write limitations that later tasks in the same feature make untrue, so they are expected at the end of every feature. Fix them all here, in one pass, before committing: for each stale limitation, check the code to confirm it is really done, then remove it or reword it to what is still not done, with the Edit tool. If a file's Limitations section ends up empty, write `None.` Change nothing else in the file. List every change in the report (file, old line, new line); they are committed at step 5.

### 3. Check coverage

- Every task's Documentation to update field (from the task list) has a corresponding Documentation file. If a task names a file that does not exist, record it.
- Every system the specified has a Documentation file. If a system was built but has no Documentation file, record it.

### 3b. Check the links

Check every relative Markdown link in the Documentation files, `docs/system-map.md`, and the current milestone and feature files. Each link must point to a file that exists on the current branch (the feature branch, where the milestone and feature files live), and a link with an anchor (`file.md#heading`) must match a heading in that file. Do not check external `http` links.

Record each broken link as a failure, with the file, the link, and why it is broken (no such file, or no such heading). Links in the System Map are fixed in step 4, because this skill rebuilds it. Links in other files are not fixed here: write them to `.workflow/critic/documentation/verify-findings.md` (step 5).

### 4. Rebuild the System Map

Rebuild `docs/system-map.md` from the Documentation files on disk. Do not edit the Relationships or Build order by hand per task — this step is the only place they are rebuilt.

- **Systems list:** every Documentation file is linked, with a one-line summary. A system with no file yet is listed by name, marked "Not yet built, no file." Remove an entry for a system whose file was deleted.
- **Relationships:** rebuild the dependency graph from all Depends on lists. For each system, list the systems it depends on (the inverse is derived, never recorded in the Documentation files).
- **Build order:** add the systems built in this cycle, in the order they were built, under the current milestone and feature. Keep the systems from earlier cycles.
- **Orphaned references:** check for a Depends on link to a file that does not exist, a System Map entry with no file, and a Documentation file not linked from the Systems list. Fix the Systems list and the Relationships to match the files on disk; record any Depends on link to a missing file as a failure (the missing system needs a Documentation file, or the link needs removing).

The invariant after the rebuild: every Documentation file is linked from the System Map, and every system in the System Map has a Documentation file (or is marked as not yet built, with no file). If the invariant is broken, the System Map is out of date — fix it here.

Update `Last modified` to today. Edit the System Map in place; do not regenerate the whole file if only the Relationships and Build order changed.

### 5. Commit, then hand over to the Documentation critic

Commit in this order, by invoking the `commit` skill once per commit. First, every Documentation file this skill changed (stale limitations), together in one commit, as `docs(documentation): <what changed>` (for example `docs(documentation): Remove stale limitations from Party and Energy`); if only one file changed, use that system instead, as `docs(<system>): <what changed>`. Then the System Map, as `docs(system-map): Update System Map`. Never fold a Documentation fix into the System Map commit. Nothing to commit is fine: say so.

Checklist failures, coverage gaps, and broken links that this skill does not fix itself go to `.workflow/critic/documentation/verify-findings.md`, one line each, for the Documentation critic's triage to turn into fix tasks; they are not fixed here.

Then write `.workflow/critic/documentation/verified` (one line: the date and the commits), so the chain knows this step is done and runs the Documentation critic loop. Do not move the state: the chain moves it to `Close Feature` when the critic loop is clean and nothing needs the user's call.

## Rules

- This skill verifies. It does not write Documentation on its own: a file that fails the checklist is reported (step 5), not fixed. The only Documentation edits it makes are stale-limitation fixes (step 2).
- Commits name exactly what they contain. All Documentation fixes go in one commit, separate from the System Map update.
- The System Map Relationships and Build order are rebuilt here, at Verify Documentation, and nowhere else. Per task, only the Systems list is updated.
- Dependencies are recorded once, in the depending system's Depends on list. The System Map carries the full graph, rebuilt from those lists.
- There is no user approval here. The Documentation critic loop checks the Documentation next; the user's invocation of finish-feature is the approval.
- This skill never moves the state; the chain does.
- The spec and task list are not deleted here. They are deleted at the next step (Close Feature), when the user invokes finish-feature.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.workflow/state.md`, `.workflow/spec.md`, and `.workflow/tasks.md`.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape:

```
Documentation: verified — <count> files; stale limitations fixed: <files, or none>
Reported for the critic's triage: <count> (.workflow/critic/documentation/verify-findings.md)
Commits: <hash> — <message>, one line per commit, or none
System Map: rebuilt
Next: the Documentation critic loop (the chain runs it)
```

## Edges

| Scenario | Action |
| --- | --- |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the feature branch | Stop, report it |
| No Documentation files exist | Stop. Nothing to verify — report it |
| System Map does not exist | Stop, report it |
| Task list does not exist | Stop. Coverage cannot be checked — report it |
| A Documentation file fails the review checklist | Record the failure, continue checking the other files, write all failures to `.workflow/critic/documentation/verify-findings.md` |
| A Documentation file is over 150 lines | Record it for splitting — the system has become two systems |
| A task names a Documentation file that does not exist | Record it as a coverage gap |
| A system was built but has no Documentation file | Record it as a coverage gap |
| A Depends on link names a file that does not exist | Record it as a failure — the missing system needs a file, or the link needs removing |
| A link in the milestone, feature, or a Documentation file is broken | Record it as a failure and report it. Do not fix it here (the System Map's own links are fixed in its rebuild) |
| A limitation is stale (the code or a later task now does it) | Confirm in the code, remove or reword it, and list it in the report |
| Stale limitations fixed | One `docs(documentation)` commit for all changed Documentation files, then the `docs(system-map)` commit |
| Verification done | Write `.workflow/critic/documentation/verified`; never move the state (the chain does) |

## Template

The System Map (`docs/system-map.md`):

```markdown
# System Map

Last modified: YYYY-MM-DD

## Systems

- [System name](documentation/system-name.md) — [One-line summary.]
- [System name](documentation/system-name.md) — [One-line summary.]
- [System name] — Not yet built, no file.

## Relationships

[The dependency graph, rebuilt at step 12 (Verify Documentation) from all Depends on lists. Do not edit by hand per task.]

- [System A] depends on [System B], [System C].
- [System B] depends on [System D].

## Build order

- [Milestone 01 / Feature 01]: [System name], [System name] — Built.
- [Milestone 01 / Feature 02]: [System name] — Planned.
```
