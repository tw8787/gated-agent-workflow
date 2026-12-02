---
name: update-state
model: sonnet
description: Writes the workflow state file (.state.md) at a node boundary. Use when a workflow skill finishes a node, or when the user moves the work to a different node. Takes one argument, the destination node. Not for guarding a skill, reading the state, or deciding where the work goes — the invoking skill decides the destination.
user-invocable: false
argument-hint: "[destination-node]"
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(git check-ignore *)
---

# update-state

## Trigger

Claude invokes this skill (`user-invocable: false` — it is hidden from the `/` menu). A workflow skill invokes it at a node boundary with one argument, the destination node. The user moves the work to a different node by telling Claude the node, and Claude invokes it with that node.

## Objective

Record the next node in `.state.md`: read the destination from the argument, verify the current node against disk, verify the destination is a valid exit, fill the remaining fields from disk, write the file, verify the write. Nothing else.

## Context

Read these files, in this order, before writing:

1. `.state.md` — the current state. If it is missing, see the Edges table.
2. The files on disk that verify the current node: kanban (`current/kanban.md`), the PRD (`current/prd.md`), git branch and git log, and the milestone and scope files in `docs/milestones/` and `docs/scopes/`.

This skill reads only the files above and the exit table and format below. It inlines the exit table and the format.

## Process

### 1. Read the destination from the argument

The argument is `$ARGUMENTS`, the whole argument string. It is one node name: Milestone, Scope, Planning Session, Kanban, Implement Cards, User Review, Verify Documentation, Delete PRD + Kanban, or Implementation Done. Do not declare a named argument in the frontmatter: named arguments split on spaces, so a multi-word node such as User Review would arrive as User.

If the argument is missing or empty, stop and report that the destination is required. `$ARGUMENTS` with no argument expands to an empty string.

The destination is the next node to run. It is the one piece of information only the invoking skill knows, because it ran the node and knows the outcome.

### 2. Read the current state and verify it against disk

Read `.state.md`. Then verify:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.
- Check the files on disk: whether the PRD exists (`current/prd.md`), whether kanban exists (`current/kanban.md`) and its card statuses, whether the milestone file exists in `docs/milestones/` and the scope file in `docs/scopes/`, and whether the milestone branch exists.
- The expected branch is derived from Scope and Milestone: the scope branch is named after the scope file, the milestone branch is named after the milestone file, and main is the branch at the beginning. Compare it to the actual git branch.
- If the state file and disk disagree, stop and report the current state and the disagreement. Files on disk win.
- If `.state.md` is missing, see the Edges table. A missing file is a reconstruction, not a normal update.

### 3. Decide the path: normal exit or manual move

If the user directed the move in the invocation (not a skill finishing a node), it is a manual move: set Current node to the destination, keep the existing Last completed, read the new Scope and Milestone from the invocation (ask if they are not stated), and go to step 5.

Otherwise it is a normal exit. Look up the current node in the exit table below:

- The destination must be one of the valid exits for the current node. If it is not, stop and report the valid exits for the current node.
- Verify the exit's required outputs are on disk (the last column of the table). If a required output is missing, stop and report that the node is not finished and which output is missing.

### 4. Fill the fields

For a normal exit:

- Current node: the destination (the argument).
- Last completed: the current node from the state file before this update (the node that just finished).
- Last completed sub-line: from the exit table below (what was done, in one line).
- Scope and Milestone: from the files on disk (the scope and milestone files; the branch names confirm them).
- PRD and Kanban: from disk. Copy the Kanban list from `current/kanban.md` (one line per card: id, status) while kanban exists. After the PRD and kanban are deleted, the list goes with them.
- For the reset (destination Milestone from Implementation Done): Scope and Milestone return to not yet picked, PRD not yet written, Kanban not yet created, Last completed Implementation Done.

For a manual move: Current node is the destination, Last completed is the existing value from the state file (unchanged), Scope and Milestone are the new ones from the invocation.

### 5. Write the file and verify

Write a new `.state.md`, overwriting the old one, with the fields in the Format section below. Verify the file exists and Current node reads the destination. Verify `.state.md` is ignored: `git check-ignore .state.md` exits 0. If it exits 1, stop and report that the gitignore entry is missing.

Stop. Exception: inside the implementation loop script, the script starts the next card after this update.

## Exit table

Valid exits from each current node, with what to write and what must be on disk. Last completed is the node that just finished; the sub-line is what was done, in one line.

| Current node | Destination | Last completed | Sub-line | Required outputs on disk |
|---|---|---|---|---|
| Milestone | Scope | Milestone | milestone added, committed on the milestone branch, branch pushed | milestone file in `docs/milestones/`, milestone branch exists |
| Scope | Planning Session | Scope | scope added, committed on the scope branch, branch pushed | scope file in `docs/scopes/`, scope branch exists off the milestone branch |
| Planning Session | Kanban | Planning Session | PRD written, PRD critic loop done, user approved the PRD, decisions committed in `docs/decisions.md` | PRD exists in `current/prd.md`, `docs/decisions.md` has no uncommitted changes |
| Kanban | Implement Cards | Kanban | kanban created | kanban exists in `current/kanban.md` |
| Implement Cards | User Review | Implement Cards | last card done, committed; Documentation updated; tests green | kanban shows all cards done |
| User Review | Implement Cards | User Review | feedback recorded in kanban card (and PRD + constants file if a tuning value) | edited card(s) in kanban |
| User Review | Kanban | User Review | PRD updated via write-prd for a Major update | PRD exists in `current/prd.md`, updated |
| User Review | Verify Documentation | User Review | accepted unchanged | nothing changed since Implement Cards finished |
| Verify Documentation | Delete PRD + Kanban | Verify Documentation | Documentation verified, Documentation critic loop done with no open calls, System Map updated | Documentation exists for the systems, System Map updated |
| Delete PRD + Kanban | Implementation Done | Delete PRD + Kanban | PRD and kanban deleted, scope merged, scope branch deleted | PRD and kanban deleted, scope branch merged (git log shows the merge) |
| Implementation Done | Planning Session | Scope | scope added, committed on the scope branch, branch pushed | new scope file exists, scope branch exists |
| Implementation Done | Milestone | Implementation Done | milestone released, merged into main, version set to the release version and tagged | milestone branch merged into main, tag exists |

For User Review, the destination must match the outcome recorded in kanban and PRD. If the argument names Implement Cards (a Minor update) but the kanban shows no edited card for the feedback, stop and report it. If the argument names Kanban (a Major update) but the PRD shows no updated acceptance criteria, stop and report it.

## Format

The state file uses exactly these fields, in this order:

```
# State — where we are in the workflow graph

Current node: <state name, from the list below>
Scope: <scope filename or not yet picked>
Milestone: <milestone filename or not yet picked>

PRD: <exists — current/prd.md | not yet written | deleted after Documentation>
Kanban: <exists — current/kanban.md | not yet created | deleted after Documentation>
  - <one line per card: card id, status, e.g. card-01 done, committed; card-02 next unblocked; card-03 blocked on card-02>
  - Include this list while kanban exists.

Last completed: <workflow node just finished>
  - <one line: what was committed or written, e.g. Committed, Documentation updated for that system; Tests green>
```

- State names: Milestone, Scope, Planning Session, Kanban, Implement Cards, User Review, Verify Documentation, Delete PRD + Kanban, Implementation Done.
- Scope and Milestone use filenames. The file is found by name.
- The branch is derived from Scope and Milestone. Git itself is the source of truth for which branch is checked out.
- Last completed takes a state name from the list above. The description goes in the sub-line under it: what was committed or written, in one line.
- A field waiting for its value reads `not yet written`, `not yet created`, or `none`.
- Every field holds a pointer: a node name, a filename, or a status. Reasons for changes live in `docs/decisions.md`.

## Rules

- This skill writes `.state.md` and nothing else.
- The implementation loop script updates the Kanban list after each card. This skill writes the state only at node boundaries (and, for a manual move, when the user directs it).
- The destination argument is required. The destination comes from the argument, nowhere else. If it is missing, stop.
- Files on disk win. If the state file and disk disagree, stop.
- `.state.md` stays out of every commit. Verify with `git check-ignore .state.md`.
- This skill is self-contained. It inlines the exit table and the format above and references only committed files and the state file.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
State updated: <old Current node> -> <destination>
Current node: <destination>
Last completed: <node> — <sub-line>
Scope: <scope filename or not yet picked>
Milestone: <milestone filename or not yet picked>
```

If the skill stopped at any step, report instead: what the current state is, which check failed, and what to do instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| Destination argument missing or empty | Stop, report that the destination is required |
| Destination is not a valid exit (skill-invoked) | Stop, report the valid exits for the current node |
| Destination is not a valid exit (user-directed move) | Manual move: Current node is the destination, Last completed unchanged, new Scope and Milestone from the invocation (ask if not stated) |
| Required outputs not on disk | Stop, report the node is not finished and which output is missing |
| `.state.md` missing | Reconstruct from disk (see below), show the proposed file, write it only after the user approves; if the user declines, start a fresh cycle |
| State file and disk disagree | Stop, report the disagreement; files on disk win |
| `.state.md` is not ignored (`git check-ignore` exits 1) | Stop, report that the gitignore entry is missing |
| Write fails | Stop, report the failure |

If `.state.md` is missing, reconstruct it from disk: git branch and git log, `docs/system-map.md`, `docs/documentation/`, `docs/decisions.md`, and kanban and PRD existence. Show the proposed `.state.md` to the user. Write it only after the user approves. If the user declines, start a fresh cycle: Current node Milestone, Scope and Milestone not yet picked, PRD not yet written, Kanban not yet created, Last completed none. The destination argument is not used for a reconstruction.
