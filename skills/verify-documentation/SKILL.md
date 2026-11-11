---
name: verify-documentation
model: sonnet
description: "Verifies the Documentation is complete and correct, rebuilds the System Map, and gets approval before the PRD and kanban are deleted. Use when all cards are done and user-reviewed, at the Verify Documentation step. Not for writing Documentation per card, or for deleting the PRD and kanban."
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

The user invokes this skill when all cards are done and user-reviewed, to verify the Documentation before it is finalized. The user invokes it directly, at the Verify Documentation step. Claude never invokes it on its own.

## Objective

Verify the Documentation is complete, correct, and consistent; rebuild the System Map from all Depends on lists; and get the user's approval. Nothing else.

## Context

Read these, in this order, before verifying:

1. `.state.md` — the current node, scope, and milestone.
2. `current/kanban.md` — every card's Documentation to update field, for the coverage check.
3. `current/prd.md` — the scope's systems, for the coverage check.
4. `docs/documentation/*.md` — all Documentation files.
5. `docs/system-map.md` — the System Map, to rebuild.
6. The code files named in each Documentation file's Files list — verify the Files lists point to files that exist.
7. The milestone file and the scope file — only for the link check (step 3b).

## Process

### 1. Guard — run first, before verifying

Verify the context, then stop and report if any of these is true:

- The current node is not `Verify Documentation`. The guard checks the current node and the files on disk only. Stop and report the current state and the skill that state expects.
- Not on the scope branch. Derive the expected branch from the scope and milestone in `.state.md` and compare it to the actual git branch.
- No Documentation files exist in `docs/documentation/`. Nothing to verify. Stop and report it.
- The System Map does not exist (`docs/system-map.md`). Stop and report it.
- The kanban does not exist (`current/kanban.md`). Coverage cannot be checked without it. Stop and report it.

### 2. Check each Documentation file

Run the review checklist against every file in `docs/documentation/`:

- The file is for one system, and the title is the system name.
- The Summary is one paragraph, first, and stands alone.
- The Behavior states the observable rules, with numbers and units, one rule per bullet.
- The Constants list the tunable values, their current values with units, and where they live in code. Guesses are marked PLACEHOLDER.
- The Files list the code files that implement this system, one line each, pointing to the files, not restating the code. Every file named exists.
- The Dependencies list what the system depends on, each a link to that system's Documentation file (or named in plain text if its file does not exist yet). The file does not record what depends on it — that is derived in the System Map.
- The Limitations and placeholders state what the system does NOT do yet, and every limitation is still true. A limitation that the code now handles, or that a later card built (for example "no caller yet", "later cards add X", "only the active character for now"), is a stale limitation.
- The Stubs and fakes state what is not real yet, or say `None.`
- The Tests section lists the test files covering this system (not individual test names), and every file named exists. Every test file for the system's code is listed.
- Nothing in the file restates the code, records a decision (that is `docs/decisions.md`), or documents story or lore.
- The file is short (under 150 lines). If it is over 150 lines, it is two systems — report it for splitting.
- A new file is linked from the System Map.
- If a system was deleted, its entry is removed from the System Map and no other file's Depends on list references it.

If a file fails a checklist item, record the failure and continue checking the other files. Do not fix the file — this skill verifies, it does not write Documentation. Report all failures at the approval step.

Exception — stale limitations. Earlier cards write limitations that later cards in the same scope make untrue, so they are expected at the end of every scope. Fix them all here, in one pass, before presenting: for each stale limitation, check the code to confirm it is really done, then remove it or reword it to what is still not done, with the Edit tool. If a file's Limitations section ends up empty, write `None.` Change nothing else in the file. List every change at the approval step (file, old line, new line). Nothing is committed until the user approves.

### 3. Check coverage

- Every card's Documentation to update field (from the kanban) has a corresponding Documentation file. If a card names a file that does not exist, record it.
- Every system the PRD specified has a Documentation file. If a system was built but has no Documentation file, record it.

### 3b. Check the links

Check every relative Markdown link in the Documentation files, `docs/system-map.md`, and the current milestone and scope files. Each link must point to a file that exists on the current branch (the scope branch, where the milestone and scope files live), and a link with an anchor (`file.md#heading`) must match a heading in that file. Do not check external `http` links.

Record each broken link as a failure, with the file, the link, and why it is broken (no such file, or no such heading). Links in the System Map are fixed in step 4, because this skill rebuilds it. Links in other files are not fixed here: report them at the approval step.

### 4. Rebuild the System Map

Rebuild `docs/system-map.md` from the Documentation files on disk. Do not edit the Relationships or Build order by hand per card — this step is the only place they are rebuilt.

- **Systems list:** every Documentation file is linked, with a one-line summary. A system with no file yet is listed by name, marked "Not yet built, no file." Remove an entry for a system whose file was deleted.
- **Relationships:** rebuild the dependency graph from all Depends on lists. For each system, list the systems it depends on (the inverse is derived, never recorded in the Documentation files).
- **Build order:** add the systems built in this cycle, in the order they were built, under the current milestone and scope. Keep the systems from earlier cycles.
- **Orphaned references:** check for a Depends on link to a file that does not exist, a System Map entry with no file, and a Documentation file not linked from the Systems list. Fix the Systems list and the Relationships to match the files on disk; record any Depends on link to a missing file as a failure (the missing system needs a Documentation file, or the link needs removing).

The invariant after the rebuild: every Documentation file is linked from the System Map, and every system in the System Map has a Documentation file (or is marked as not yet built, with no file). If the invariant is broken, the System Map is out of date — fix it here.

Update `Last modified` to today. Edit the System Map in place; do not regenerate the whole file if only the Relationships and Build order changed.

### 5. Present for approval

Present the verification result to the user: the Documentation files checked, the stale limitations fixed (file, old line, new line), the checklist failures (if any), the coverage gaps (if any), the broken links (if any), and the rebuilt System Map. The user approves the Documentation. This is the gate — no approval, no state change.

### 6. Finish

- **If the user asks for specific Documentation changes** (a wording fix, a missing rule, an inconsistent example): make exactly those changes with the Edit tool, nothing more, then re-run steps 2–4 on the changed files and present again (step 5). A requested change that would document behavior the code does not have, or that would document a bug as intended, is not a Documentation change: report it as a code issue for User Review, and do not write it. Nothing is committed until the user approves.
- **If the user approves:** commit in this order, by invoking the `commit` skill once per commit. First, every Documentation file this skill changed (stale limitations and changes the user asked for), together in one commit, as `docs(documentation): <what changed>` (for example `docs(documentation): Remove stale limitations and reword Party summary`); if only one file changed, use that system instead, as `docs(<system>): <what changed>`. Then the System Map, as `docs(system-map): Update System Map`. Never fold a Documentation fix into the System Map commit. Then invoke the `update-state` skill with the argument `Delete PRD + Kanban`, then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.
- **If the user does not approve and gives no specific change:** report what needs changing (the checklist failures and coverage gaps), then stop. Do not commit anything. Do not update the state — it stays Current Verify Documentation, Last completed User Review, for changes and re-verification. The user re-invokes this skill after the fixes.

## Rules

- This skill verifies. It does not write Documentation on its own: a file that fails the checklist is reported, not fixed. The only Documentation edits it makes are stale-limitation fixes (step 2) and the specific changes the user asks for at the approval gate.
- Commits name exactly what they contain. All Documentation fixes go in one commit, separate from the System Map update.
- The System Map Relationships and Build order are rebuilt here, at Verify Documentation, and nowhere else. Per card, only the Systems list is updated.
- Dependencies are recorded once, in the depending system's Depends on list. The System Map carries the full graph, rebuilt from those lists.
- The user approves the Documentation. No approval, no commit, no state change.
- The PRD and kanban are not deleted here. They are deleted at the next step (Delete PRD + Kanban), after approval.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.state.md`, `current/prd.md`, and `current/kanban.md`.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds (the user approved):

```
Documentation: verified — <count> files; changed at the user's request: <files, or none>
Commits: <hash> — <message>, one line per commit
System Map: rebuilt
State: Delete PRD + Kanban, last completed Verify Documentation
Next: the user starts a fresh session (or runs `/clear`).
```

If the user does not approve, report the failures and gaps, and the state that stays:

```
Documentation: needs changes — <count> files checked, <count> failures
System Map: rebuilt, not committed
State: unchanged (Current Verify Documentation, last completed User Review)
```

## Edges

| Scenario | Action |
| --- | --- |
| Current node is not Verify Documentation | Stop. Report the current state and the skill that state expects |
| Not on the scope branch | Stop, report it |
| No Documentation files exist | Stop. Nothing to verify — report it |
| System Map does not exist | Stop, report it |
| Kanban does not exist | Stop. Coverage cannot be checked — report it |
| A Documentation file fails the review checklist | Record the failure, continue checking the other files, report all failures at the approval step |
| A Documentation file is over 150 lines | Record it for splitting — the system has become two systems |
| A card names a Documentation file that does not exist | Record it as a coverage gap |
| A system was built but has no Documentation file | Record it as a coverage gap |
| A Depends on link names a file that does not exist | Record it as a failure — the missing system needs a file, or the link needs removing |
| A link in the milestone, scope, or a Documentation file is broken | Record it as a failure and report it. Do not fix it here (the System Map's own links are fixed in its rebuild) |
| The user asks for specific Documentation changes | Make exactly those, re-verify the changed files, present again. Commit nothing until approval |
| A requested change would document a bug or behavior the code does not have | Do not write it. Report it as a code issue for User Review |
| A limitation is stale (the code or a later card now does it) | Confirm in the code, remove or reword it, list the change at the approval step |
| The user approves after Documentation changes | One `docs(documentation)` commit for all changed Documentation files, then the `docs(system-map)` commit |
| The user does not approve and gives no specific change | Report what needs changing and stop. Do not commit anything, do not update the state |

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

[The dependency graph, rebuilt at step 12 (Verify Documentation) from all Depends on lists. Do not edit by hand per card.]

- [System A] depends on [System B], [System C].
- [System B] depends on [System D].

## Build order

- [Milestone 01 / Scope 01]: [System name], [System name] — Built.
- [Milestone 01 / Scope 02]: [System name] — Planned.
```
