---
name: update-state
model: sonnet
description: Moves the workflow state (.workflow/state.md) to the next node by running scripts/set_state.py, which refuses any move the state rules do not allow. Use when a workflow skill finishes a node, or when the user moves the work to a different node. Takes one argument, the destination node. Not for guarding a skill, reading the state, or deciding where the work goes — the invoking skill decides the destination.
user-invocable: false
argument-hint: "[destination-node]"
allowed-tools:
  - Read
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
---

# update-state

## Trigger

Claude invokes this skill (`user-invocable: false` — it is hidden from the `/` menu). A workflow skill invokes it at a node boundary with one argument, the destination node. The user moves the work to a different node by telling Claude the node, and Claude invokes it with that node.

## Objective

Move `.workflow/state.md` to the destination node through `scripts/set_state.py`, and report the result. Nothing else. The script decides whether the move is allowed; this skill never writes `.workflow/state.md` itself, and a hook refuses any attempt to.

## What enforces the state

- `.claude/workflow/state-rules.json` is the only list of the allowed moves (`moves`: from, to, who makes it, the checks that must hold on disk, the Last completed sub-line), of where each project skill may run (`skills`), and of where each loop may run (`loops`).
- `scripts/set_state.py` is the only way a skill moves the state. It refuses, writing nothing, a move the rules do not list for a skill, a move the chain makes, and a move whose checks fail on disk. It sets Feature and Milestone from the checked-out branch where the move says so, and writes the file in its fixed format (the spec, Task list, and task list read from disk).
- `.claude/hooks/enforce-state.py` refuses every direct write to `.workflow/state.md` (an edit, or a shell command that names it and would write), in every session, and refuses the script to an unattended run. It also refuses a project skill at a node its rules do not allow.
- The chain makes its own three moves through the same code (`move()` in `scripts/state.py`).

## Process

### 1. Read the destination from the argument

The argument is `$ARGUMENTS`, the whole argument string: one node name from the rules' `nodes` list. Do not declare a named argument in the frontmatter: named arguments split on spaces, so a multi-word node such as User Review would arrive as User.

If the argument is missing or empty, stop and report that the destination is required.

### 2. Run the script

- **A workflow skill finished a node** (the normal case):

  ```
  python scripts/set_state.py --to "<destination>"
  ```

- **The user directed the move** (a manual move: Last completed is kept; Feature and Milestone change only when given):

  ```
  python scripts/set_state.py --to "<destination>" --manual [--feature "<file>"] [--milestone "<file>"]
  ```

  The project settings ask the user to confirm every `--manual` run. Never use `--manual` for a move a skill makes: a skill's move that the script refuses is a stop, never a manual move.

### 3. Read the result

The script's last line is `STATE_RESULT: moved` or `STATE_RESULT: refused`.

- `moved`: report the lines the script printed (see Output). Stop.
- `refused`: report the script's reason as it printed it, and stop. Do not retry, do not edit `.workflow/state.md`, and do not switch to `--manual`. The reason names what is missing on disk (a check that failed) or the moves the rules allow from the current node; the invoking skill or the user fixes that first.

## Rules

- This skill moves the state and nothing else, and only through `scripts/set_state.py`.
- The destination comes from the argument, nowhere else. If it is missing, stop.
- A refusal is a stop, reported with the script's reason. Files on disk win.
- `.workflow/state.md` is gitignored and stays out of every commit.
- This skill is self-contained. It references only `scripts/set_state.py`, `.claude/workflow/state-rules.json`, and the state file.

## Output

Report exactly what the script printed when it moved the state:

```
State updated: <old Current node> -> <destination>
Current node: <destination>
Last completed: <node> — <sub-line>
Feature: <feature filename or not yet picked>
Milestone: <milestone filename or not yet picked>
```

If the script refused, report instead: the current node, the script's reason, and what to do instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| Destination argument missing or empty | Stop, report that the destination is required |
| The script refuses: no such move from the current node | Stop. Report the moves the script lists from the current node |
| The script refuses: a check failed | Stop. The node is not finished: report the check and its reason |
| The script refuses: the move is the chain's | Stop. The chain makes that move; relaunch the chain |
| The user directs a move the rules do not list | `--manual`, which the settings ask the user to confirm |
| `.workflow/state.md` missing | Reconstruct it from disk (git branch and log, `docs/system-map.md`, `docs/documentation/`, `docs/decisions.md`, spec and task list existence), show the proposed node, Feature, Milestone, and Last completed to the user, and only after they approve run `set_state.py --to "<node>" --manual --feature "<file or not yet picked>" --milestone "<file or not yet picked>" --last-completed "<node or none>"`. If the user declines, start a fresh cycle: `-To Milestone --manual --feature "not yet picked" --milestone "not yet picked" --last-completed none` |
| A direct edit of `.workflow/state.md` is refused by the hook | Expected: only the script writes it. Run the script |
