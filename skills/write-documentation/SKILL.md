---
name: write-documentation
model: sonnet
description: "Writes or updates the Documentation file for one system in docs/documentation/ after a task is built. Use when implement-tasks dispatches it after a task is built, to record what was built. Not for writing a spec, planning a feature, verifying Documentation, or recording a decision."
user-invocable: false
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Bash(git status *)
  - Bash(git branch *)
---

# write-documentation

## Trigger

The `implement-tasks` skill dispatches this skill after a task is built, to write or update the Documentation for the system that task changed. Only `implement-tasks` dispatches it. Claude never invokes it on its own. The user never invokes it directly.

## Objective

Write or update the Documentation file for one system in `docs/documentation/`, recording what the task built. A new system gets a new file; a changed system gets an updated file. Nothing else.

## Context

The task is in the session context: the task just built, the code it changed, and the Documentation file it names. This skill reads the context, not a separate handoff. Read these files before writing:

1. The task's Documentation to update field — the system (and the file, if it exists).
2. The existing Documentation file for that system, if it exists. Read it before updating it.
3. The code the task changed. Read the code, not just the spec — the spec says what was planned, the code says what was built.
4. The spec section the task implements — for what was planned. If what was built differs from the spec, the Documentation records what was built.
5. `docs/system-map.md` — for the system's relationships, and to add a new file to the Systems list.
6. `docs/decisions.md` — for the why behind a behavior. Link to it; do not restate it.
7. `.workflow/state.md` — the current node, feature, and milestone. This skill runs inside a task run (dispatched by implement-tasks), at the nodes the state rules allow task runs.

## Process

### 1. Guard — run first, before writing

Verify the context, then stop and report if any of these is true:

- `.workflow/state.md` is missing.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
- No task in context — implement-tasks did not just build a task. A Documentation file without a built task is a guess, not a record. Stop and report it.
- The task has no Documentation to update field. Every task names the Documentation to update. Stop and report it.
- The code files the task changed do not exist. The code was not built yet. Stop and report it.
- The current git branch is not the feature branch. Derive the expected branch from Feature: the feature branch is named after the feature file. Documentation is written on the feature branch.

### 2. Identify the system

The task's Documentation to update field names it. A system is a set of rules, variables, and behaviors that work together to produce gameplay (for example: Switching, Character HP, Projectiles, the Vault). If the task built a new system, there is no existing file; if it changed an existing system, there is.

### 3. Read the existing file and the code

Read the existing Documentation file, if it exists. Read the code the task changed. Do not write from the spec alone — the spec says what was planned, the code says what was built. If what was built differs from the spec, the Documentation records what was built.

### 4. Create or update the file

Create a new file if the system has no Documentation file yet (the first task for that system). Update the existing file if the system already has one. Edit the file in place. Do not regenerate it. Do not create a new file for a new version of the same system.

Write the file using the template below. The sections, in this order: Summary, Behavior, Constants, Files, Dependencies, Limitations and placeholders, Stubs and fakes, Tests. Every section is present, even if it is short; a section with nothing to say says `None.`

- Summary: one paragraph, first. What the system does, in observable terms — what a player sees it do, or what another system sees it do. Write it so a developer who has never seen the system understands what it is for.
- Behavior: the observable rules, with numbers. Each rule is one bullet: what happens, under what condition, with what value. Numbers carry units every time. If a behavior's rationale is governed by a decision, link to its entry in `docs/decisions.md` in that bullet, as `[decision](../decisions.md#its-title)`; do not restate the why.
- Constants: the tunable values, their current values with units, and where they live in code. A constant that is a guess is marked PLACEHOLDER, with what would decide the final value.
- Files: the code files that implement this system, one line each: the file path, and one sentence saying what that file does for this system. Point to the files; do not restate the code.
- Dependencies: what this system depends on (the systems it calls, reads, or requires), each entry a link to that system's Documentation file. If a dependency has no Documentation file yet, name it in plain text and note that its file does not exist yet. Record each dependency once, here, in the depending system's file. Do not record what depends on this system — that is derived in the System Map.
- Limitations and placeholders: what the system does NOT do yet. Each entry is one bullet: the missing behavior or the placeholder value, and what would decide it or when it is expected. A limitation is never a way to record a fault: before writing one, search the spec and `docs/decisions.md` for what it names. When either rules the behavior out, it is a bug: fix the code when this task built it, or record it as a `- Found:` line when it did not.
- Stubs and fakes: what is not real yet: a stub function, a fake data source, a hardcoded value standing in for a system that does not exist. Each entry names the stub and what it stands in for. If there are none, write `None.`
- Tests: the test files that cover this system, one line each (for example `tests/test_character.py`). Do not list individual test names: the test file is the source of truth for them, and a copied list goes stale. Do not include the test code.

The header is `# [System name]`, then `Last modified: YYYY-MM-DD` (today's date). The file name is the system name, lowercase, hyphenated (for example `switching.md`).

If the file exceeds 150 lines, split it — the system has become two systems. Split the file at the boundary between them, name the new file for the system it documents, and update the System Map and the Dependencies in both files.

If two systems merged into one, merge the files — keep the name of the surviving system, delete the other file, and update the System Map.

### 5. Add a new file to the System Map

If a new Documentation file was created, add the system to the Systems list in `docs/system-map.md`: a link to its file and a one-line summary. Do not update the Relationships or the Build order per task — the Relationships are rebuilt and the Build order is updated at Verify Documentation.

If a file was split, update the Systems list for both systems. If files were merged, update the Systems list for the surviving system only, remove the merged-away system, and update any Depends on link to the merged-away system to point to the surviving system. If a file was deleted (the system was removed), remove its entry from the Systems list and purge its references: remove it from any other system's Depends on list (search `docs/documentation/` for references to it and remove them).

### 6. Self-check

Check the file against the review checklist, and fix anything that fails before handing it back:

- The file is for one system, and the title is the system name.
- The Summary is one paragraph, first, and stands alone.
- The Behavior states the observable rules, with numbers and units, one rule per bullet.
- The Constants list the tunable values, their current values with units, and where they live in code. Guesses are marked PLACEHOLDER.
- The Files list the code files that implement this system, one line each, pointing to the files, not restating the code.
- The Dependencies list what the system depends on, each a link to that system's Documentation file (or named in plain text if its file does not exist yet). The file does not record what depends on it.
- The Limitations and placeholders state what the system does NOT do yet.
- The Stubs and fakes state what is not real yet, or say `None.`
- The Tests section lists the test files covering this system, not individual test names, and every file named exists.
- Nothing in the file restates the code, records a decision (that is `docs/decisions.md`), or documents story or lore.
- The file is short (under 150 lines). If it is over 150 lines, it is two systems — split it.
- A new file is linked from the System Map.

### 7. Hand back

Report the Documentation file written or updated to the dispatching skill, then stop.

## Rules

- One file per system, in `docs/documentation/`. The file name is the system as a concept, not a code folder. A system may span folders; the Files section lists the code files, wherever they live.
- One file per invocation. If the task names more than one Documentation file, the dispatching skill invokes this skill once per file.
- Summary first, file-pointing. The file says what the system does, its tunable values, where its code lives, what it depends on, and what it does not do yet.
- Link, do not duplicate. If the same fact appears in two files, one of them is wrong. The fact lives in one file; the other links to it.
- Do not restate the code. The code shows what the code does. The Documentation points to the files; it does not copy them.
- Do not record the why. The rationale for a decision lives in `docs/decisions.md`. If a behavior needs a why to be understood, link to the decision; do not restate it.
- Do not document story or lore. The Documentation is technical. Story, world, and narrative live in the brainstorm, not in `docs/documentation/`.
- Do not write a tutorial or a how-to guide in a system file. The Documentation is reference: facts about what a system does, looked up, not read.
- A Documentation file is never locked. It changes as the system changes, per task, for the life of the game.
- One word per concept, used consistently. Numbers carry units every time.
- This skill is self-contained. It inlines the rules it needs and references only `docs/documentation/`, `docs/system-map.md`, `docs/decisions.md`, and `.workflow/state.md`.
- If a step fails, stop and report it, and wait for the dispatching skill to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Documentation: <created | updated> — docs/documentation/[system].md
System Map: <updated | unchanged>
```

## Edges

| Scenario | Action |
| --- | --- |
| `.workflow/state.md` missing | Stop, report it |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| No task in context | Stop. A Documentation file without a built task is a guess — report it |
| Task has no Documentation to update field | Stop. Every task names the Documentation to update — report it |
| Code files do not exist | Stop. The code was not built yet — report it |
| Not on the feature branch | Stop. Documentation is written on the feature branch |
| File exceeds 150 lines | Split it — the system has become two systems. Update the System Map and the Dependencies in both files |
| Two systems merged into one | Merge the files — keep the surviving system's file, delete the other file, update the System Map, and update any Depends on link to the merged-away system to point to the surviving system |
| System removed | Delete the file. Purge its references: remove its System Map entry and remove it from any other system's Depends on list |
| New file created | Add it to the System Map Systems list (link + one-line summary). Do not update Relationships or Build order — that is Verify Documentation |

## Template

```markdown
# [System name]

Last modified: YYYY-MM-DD

## Summary

[One paragraph. What the system does, in observable terms.]

## Behavior

- [Rule: what happens, under what condition, with what value.]
- [Rule.]

## Constants

- `[CONSTANT_NAME]` = [value] [unit], in `[path/to/file]`. [PLACEHOLDER: what it is — what would decide the final value.]
- `[CONSTANT_NAME]` = [value] [unit], in `[path/to/file]`.

## Files

- `[path/to/file]` — [One sentence: what this file does for this system.]
- `[path/to/file]` — [One sentence.]

## Dependencies

- [System name](system-name.md) — [One sentence: what this system needs from it.]
- [System name](system-name.md) — [One sentence.]

## Limitations and placeholders

- [What the system does NOT do yet, and what would decide it or when it is expected.]
- [Placeholder value, and what would decide the final value.]

## Stubs and fakes

- [Stub or fake, and what it stands in for.]
- None.

## Tests

- `tests/[path/to/test_file]`
```
