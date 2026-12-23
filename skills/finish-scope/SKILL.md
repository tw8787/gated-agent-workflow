---
name: finish-scope
model: sonnet
description: "Closes a scope: runs the full test suite, merges the scope branch into the milestone branch, deletes the cycle's files in `current/` (the PRD, the kanban, and the critic loops' files) and the test-run output in `artifacts/`, deletes the scope branch, then pushes the milestone branch. Use when the Documentation is verified, at the Delete PRD + Kanban step. Not for releasing a milestone, or for starting a new scope."
disable-model-invocation: true
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(git checkout *)
  - Bash(git merge *)
  - Bash(git merge-base *)
  - Bash(git ls-remote *)
  - Bash(git push origin --delete *)
  - Bash(git push origin milestone-*)
  - Bash(rm *)
  - Bash(powershell -ExecutionPolicy Bypass -File scripts/git-publish.ps1*)
---

# finish-scope

## Trigger

The user invokes this skill when the Documentation is verified and the scope is done, to close the scope. The user invokes it directly, at the Delete PRD + Kanban step. Claude never invokes it on its own.

## Objective

Run the full test suite, merge the scope branch into the milestone branch, delete the cycle's files in `current/`, delete the scope branch, and push the milestone branch. Nothing else. Nothing is deleted until the merge succeeds, so a failed or conflicted merge can be retried.

## Context

Read these before closing the scope:

1. `.state.md` — the current node, scope, and milestone.
2. `current/prd.md` — the PRD, to confirm it exists before deleting it.
3. `current/kanban.md` — the kanban, to confirm it exists before deleting it.
4. The scope file in `docs/scopes/` and the milestone file in `docs/milestones/` — to confirm the scope and milestone names, and the branch names.

## Process

**Merges and pushes.** Every `git merge` and `git push` in this skill runs through `scripts/git-publish.ps1`, never git directly: the project settings ask before a direct merge or push, and this script, which allows only the merges and pushes the workflow defines, does not. Run it as `powershell -ExecutionPolicy Bypass -File scripts/git-publish.ps1 <operation> <name>`:

| Written below as | Run as |
|---|---|
| `git merge <branch>` (on the target branch) | `git-publish.ps1 merge <branch>` |
| `git merge --no-ff <branch> -m "<message>"` | `git-publish.ps1 merge <branch> -NoFastForward -Message "<message>"` |
| `git push origin <branch>` | `git-publish.ps1 push <branch>` |
| `git push -u origin <branch>` | `git-publish.ps1 push <branch> -SetUpstream` |
| `git push origin vX.Y.Z` | `git-publish.ps1 push-tag vX.Y.Z` |
| `git push origin --delete <branch>` | `git-publish.ps1 delete-remote <branch>` |

A refusal from the script is a stop: report it, never work around it.

### 1. Guard — run first, before deleting or merging

Verify the context, then stop and report if any of these is true:

- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
- The PRD does not exist (`current/prd.md`) or the kanban does not exist (`current/kanban.md`). Stop and report it.
- A card in the kanban is not Done. A scope closes only when all of its PRD work is done — nothing carries forward. Stop and report the unfinished cards, with their IDs and statuses.
- The milestone branch does not exist. There is nothing to merge into. Stop and report it.
- A merge is in progress (`git status` reports unmerged paths, or that a merge is still being concluded). Stop: the user finishes resolving the conflict and commits the merge on the milestone branch, then re-invokes this skill.
- The branch is neither of these, derived from the scope and milestone in `.state.md`. Stop and report the actual branch:
  - The scope branch — a fresh run.
  - The milestone branch, with the scope branch already merged into it (`git branch --merged` lists the scope branch) — a resume, after the user resolved a merge conflict.
- `git status` shows uncommitted changes. The scope's work must be committed before the scope closes. Stop and report the uncommitted files. (`current/` is gitignored, so the PRD and kanban do not show.)

### 2. Run the full test suite

Dispatch `test-godot` to run the full suite on the current branch: the scope branch on a fresh run, before merging; the milestone branch on a resume, because the conflict resolution changed the merged code. The suite must be green with a test count above zero. If it is red, or zero tests ran, stop and report it: do not merge, and do not delete anything. The user directs the fix.

### 3. Merge the scope branch into the milestone branch

On a resume, the merge is already done: skip to step 4.

Before merging, check whether the merge is a fast-forward: `git merge-base --is-ancestor <milestone-branch> <scope-branch>`. Exit 0 means the milestone branch has not moved since the scope branch was cut — the normal case, because scopes run one at a time — so the merged code is exactly the code step 2 just tested. Exit 1 means the milestone branch has commits the scope branch lacks, so the merged code has not been tested yet. Remember which case it is.

Check out the milestone branch, then merge the scope branch into it. The user's invocation of this skill is the approval for the merge. If the merge conflicts, stop and report the conflict — do not resolve it, do not force it. Nothing has been deleted yet: the scope branch, PRD, and kanban are all still there. The user resolves the conflict and commits the merge on the milestone branch, then re-invokes this skill; the guard recognizes the resume, and step 2 re-runs the suite on the merged code.

If the merge was not a fast-forward (exit 1 above), dispatch `test-godot` again to run the full suite on the milestone branch, now holding the merged code. If it is red, or zero tests ran, stop and report it, naming the milestone-branch commits the scope branch lacked (`git log --oneline <scope-branch>..<milestone-branch>` from before the merge). Do not undo the merge, and do not delete anything: the merge is local and unpushed, and the user directs the fix. After the fix, the user re-invokes this skill; the guard recognizes the resume, and step 2 re-runs the suite.

Do not push yet. The milestone branch is pushed in step 5, after the PRD, kanban, and scope branch are deleted.

### 4. Delete the cycle's files

Only now, after the merge succeeded, delete the cycle's files in `current/`. First confirm the scope branch is fully merged into the milestone branch (`git branch --merged <milestone-branch>` lists it); if it is not, stop and report it — nothing is deleted. They are temporary and were never committed, so this is a filesystem delete, not a git delete. Delete each of these that exists:

- `current/prd.md` and `current/kanban.md`;
- `current/critic/`, the whole folder: every critic loop's rounds, triages, `done` and `verified` markers, and archived `-pass-<n>` folders;
- `current/handoff-note.md`, `current/commit-plan.json`, and `current/chain-handoff.md`;
- every file in `artifacts/`, keeping the folder: test-run output (the JUnit XML, the loop's suite logs, and the logs runs write there), which the next run writes again. Left alone it only grows.

Keep `current/release-check/` (the release check's, deleted at its end) and `current/loop.lock` (the loop's own). Left behind, the critic folders' `done` and `verified` markers would make the next scope's chain skip its critic loops. Verify every listed path is gone.

### 5. Delete the scope branch

First unset the scope branch's upstream: `git branch --unset-upstream <scope-branch>` (if it has none, git reports that; continue). The scope branch tracks its remote copy from the branch-creation push, and that copy was never pushed again, so it lacks the scope's commits. With an upstream set, `git branch -d` checks the branch against its upstream, not against the milestone branch, and refuses. Unsetting the upstream changes no commits and no remote; `-d` then checks against the current branch, the milestone branch, which step 4 confirmed holds the scope's work.

Then delete the scope branch (`git branch -d`). It succeeds; if it refuses anyway, stop and report it, with the command for the user to run (the PRD and kanban are already gone, so this skill cannot be re-invoked for it). Never use `-D`. Verify it is gone. The scope's work now lives on the milestone branch.

Then delete the scope branch on the remote, before exiting. It was pushed when the scope was added, so it is normally there: check with `git ls-remote --heads origin <scope-branch>`. If it exists, run `git push origin --delete <scope-branch>`. The user's invocation of this skill is the approval for this push; do not ask again. Verify the remote branch is gone. If the push fails, do not stop: report that the remote branch remains (and the command to delete it later), and continue. Nothing is lost — the scope's work is merged into the milestone branch.

Then push the milestone branch: `git push origin <milestone-branch>`. The user's invocation of this skill is the approval for this push; do not ask again. Never force-push. Verify it: `git status` reports the branch up to date with `origin/<milestone-branch>`. If the push fails, do not stop: report that the milestone branch is unpushed (and the command to push it later), and continue.

### 6. Update the state

Invoke the `update-state` skill with the argument `Implementation Done`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome. Then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.

### 7. Report the outcome

Report what was done: the test result, the scope merged, the files deleted, and the state. The user reads this to confirm the scope is closed.

## Rules

- This skill closes a scope. It does not release a milestone, and it does not start a new scope.
- The full suite is green before any merge. Red or zero tests is a stop. If the merge is not a fast-forward, the suite runs again on the merged code before anything is deleted.
- Order: test, merge, delete the cycle's files, then delete the scope branch (local, then remote). Nothing is deleted before the merge succeeds.
- The PRD, the kanban, and the critic loops' files are deleted. They are temporary, and they belong to this scope only. A scope closes only when all of its PRD work is done — nothing carries forward. Unfinished work is finished, or formally descoped via a Major update, before the scope closes.
- The scope branch merges into the milestone branch, and only into the milestone branch. It never merges directly to `main`.
- The scope branch is deleted right after it merges: its upstream unset, then `git branch -d` (never `-D`), then on the remote with `git push origin --delete <scope-branch>`. A merged branch is not kept, locally or on the remote.
- This skill makes two pushes: the remote scope-branch delete, then the milestone branch (never forced). The user's invocation of this skill is the approval for both; do not ask again. Nothing is pushed if the suite is red or the merge did not complete.
- If the merge conflicts, stop and report it. Do not resolve a conflict on the user's behalf.
- The scope's work must be committed before the scope closes. Uncommitted changes are a stop.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.state.md` and the cycle's files in `current/`, and the `test-godot` and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Tests: <count> passed, full suite, on <branch>
Scope: <scope name> merged into <milestone branch>
Scope branch: deleted locally; remote <deleted | kept — push failed | was not on the remote>
Milestone branch: <pushed to origin | unpushed — push failed>
Cycle files: deleted — PRD, kanban, critic/, and any handoff or commit-plan file
State: Implementation Done, last completed Delete PRD + Kanban
Next: the user starts a fresh session (or runs `/clear`).
```

From Implementation Done, the user chooses more scopes, or releasing the milestone.

## Edges

| Scenario | Action |
| --- | --- |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| On neither the scope branch nor a milestone branch that already contains the scope merge | Stop, report the branch |
| On the milestone branch, scope branch already merged | Resume: run the suite on the milestone branch, skip the merge, then delete the cycle's files, then the branch |
| A merge is in progress | Stop. The user finishes the merge commit, then re-invokes |
| Full suite red, or zero tests ran | Stop. Do not merge, do not delete anything — report it |
| Milestone branch is an ancestor of the scope branch | Fast-forward merge. The pre-merge suite covers the merged code |
| Milestone branch is not an ancestor (it moved) | Merge, then run the suite again on the milestone branch before deleting anything |
| Post-merge suite red, or zero tests ran | Stop. Do not undo the merge, do not delete anything, do not push — report it and the commits the scope branch lacked |
| PRD or kanban does not exist | Stop, report it |
| A card in the kanban is not Done | Stop. Report the unfinished cards, with their IDs and statuses. The scope is not done |
| Milestone branch does not exist | Stop. There is nothing to merge into — report it |
| Uncommitted changes | Stop. The scope's work must be committed first — report the files |
| The merge conflicts | Stop and report the conflict. Do not resolve it. Nothing is deleted. The user resolves it and commits the merge, then re-invokes this skill |
| `git branch -d` refuses: not fully merged | Prevented by unsetting the upstream first. If it still refuses, stop and report it with the command; never `-D` |
| Scope branch exists on the remote | `git push origin --delete <scope-branch>`. The invocation is the approval |
| The remote delete push fails | Do not stop. Report that the remote branch remains, with the command to delete it later, and continue |
| The milestone branch push fails | Do not stop. Report that the milestone branch is unpushed, with the command to push it later, and continue |
| The milestone branch push is rejected (remote moved) | Do not force. Report it as unpushed and continue; the user directs the fix |
| Asked to merge to `main` | Stop. The scope branch merges into the milestone branch only |

## Template

After the suite is green, in this order:

```
git checkout <milestone-branch>
git merge <scope-branch>
git branch --merged <milestone-branch>    # must list <scope-branch>
# delete current/prd.md, current/kanban.md, current/critic/, and any handoff or commit-plan file
git branch --unset-upstream <scope-branch>
git branch -d <scope-branch>
git ls-remote --heads origin <scope-branch>
git push origin --delete <scope-branch>   # the invocation is the approval
git push origin <milestone-branch>        # the invocation is the approval
```
