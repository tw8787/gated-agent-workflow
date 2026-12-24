---
name: finish-feature
model: sonnet
description: "Closes a feature: runs the full test suite, merges the feature branch into the milestone branch, deletes the cycle's files in `.workflow/` (the spec, the task list, and the critic loops' files) and the test-run output in `artifacts/`, deletes the feature branch, then pushes the milestone branch. Use when the Documentation is verified, at the Close Feature step. Not for releasing a milestone, or for starting a new feature."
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
  - Bash(python scripts/git_publish.py*)
---

# finish-feature

## Trigger

The user invokes this skill when the Documentation is verified and the feature is done, to close the feature. The user invokes it directly, at the Close Feature step. Claude never invokes it on its own.

## Objective

Run the full test suite, merge the feature branch into the milestone branch, delete the cycle's files in `.workflow/`, delete the feature branch, and push the milestone branch. Nothing else. Nothing is deleted until the merge succeeds, so a failed or conflicted merge can be retried.

## Context

Read these before closing the feature:

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `.workflow/spec.md` — the spec, to confirm it exists before deleting it.
3. `.workflow/tasks.md` — the task list, to confirm it exists before deleting it.
4. The feature file in `docs/features/` and the milestone file in `docs/milestones/` — to confirm the feature and milestone names, and the branch names.

## Process

**Merges and pushes.** Every `git merge` and `git push` in this skill runs through `scripts/git_publish.py`, never git directly: the project settings ask before a direct merge or push, and this script, which allows only the merges and pushes the workflow defines, does not. Run it as `python scripts/git_publish.py <operation> <name>`:

| Written below as | Run as |
|---|---|
| `git merge <branch>` (on the target branch) | `git_publish.py merge <branch>` |
| `git merge --no-ff <branch> -m "<message>"` | `git_publish.py merge <branch> --no-ff --message "<message>"` |
| `git push origin <branch>` | `git_publish.py push <branch>` |
| `git push -u origin <branch>` | `git_publish.py push <branch> --set-upstream` |
| `git push origin vX.Y.Z` | `git_publish.py push-tag vX.Y.Z` |
| `git push origin --delete <branch>` | `git_publish.py delete-remote <branch>` |

A refusal from the script is a stop: report it, never work around it.

### 1. Guard — run first, before deleting or merging

Verify the context, then stop and report if any of these is true:

- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
- The spec does not exist (`.workflow/spec.md`) or the task list does not exist (`.workflow/tasks.md`). Stop and report it.
- A task in the task list is not Done. A feature closes only when all of its spec work is done — nothing carries forward. Stop and report the unfinished tasks, with their IDs and statuses.
- The milestone branch does not exist. There is nothing to merge into. Stop and report it.
- A merge is in progress (`git status` reports unmerged paths, or that a merge is still being concluded). Stop: the user finishes resolving the conflict and commits the merge on the milestone branch, then re-invokes this skill.
- The branch is neither of these, derived from the feature and milestone in `.workflow/state.md`. Stop and report the actual branch:
  - The feature branch — a fresh run.
  - The milestone branch, with the feature branch already merged into it (`git branch --merged` lists the feature branch) — a resume, after the user resolved a merge conflict.
- `git status` shows uncommitted changes. The feature's work must be committed before the feature closes. Stop and report the uncommitted files. (`.workflow/` is gitignored, so the spec and task list do not show.)

### 2. Run the full test suite

Dispatch `run-tests` to run the full suite on the current branch: the feature branch on a fresh run, before merging; the milestone branch on a resume, because the conflict resolution changed the merged code. The suite must be green with a test count above zero. If it is red, or zero tests ran, stop and report it: do not merge, and do not delete anything. The user directs the fix.

### 3. Merge the feature branch into the milestone branch

On a resume, the merge is already done: skip to step 4.

Before merging, check whether the merge is a fast-forward: `git merge-base --is-ancestor <milestone-branch> <feature-branch>`. Exit 0 means the milestone branch has not moved since the feature branch was cut — the normal case, because features run one at a time — so the merged code is exactly the code step 2 just tested. Exit 1 means the milestone branch has commits the feature branch lacks, so the merged code has not been tested yet. Remember which case it is.

Check out the milestone branch, then merge the feature branch into it. The user's invocation of this skill is the approval for the merge. If the merge conflicts, stop and report the conflict — do not resolve it, do not force it. Nothing has been deleted yet: the feature branch, spec, and task list are all still there. The user resolves the conflict and commits the merge on the milestone branch, then re-invokes this skill; the guard recognizes the resume, and step 2 re-runs the suite on the merged code.

If the merge was not a fast-forward (exit 1 above), dispatch `run-tests` again to run the full suite on the milestone branch, now holding the merged code. If it is red, or zero tests ran, stop and report it, naming the milestone-branch commits the feature branch lacked (`git log --oneline <feature-branch>..<milestone-branch>` from before the merge). Do not undo the merge, and do not delete anything: the merge is local and unpushed, and the user directs the fix. After the fix, the user re-invokes this skill; the guard recognizes the resume, and step 2 re-runs the suite.

Do not push yet. The milestone branch is pushed in step 5, after the spec, task list, and feature branch are deleted.

### 4. Delete the cycle's files

Only now, after the merge succeeded, delete the cycle's files in `.workflow/`. First confirm the feature branch is fully merged into the milestone branch (`git branch --merged <milestone-branch>` lists it); if it is not, stop and report it — nothing is deleted. They are temporary and were never committed, so this is a filesystem delete, not a git delete. Delete each of these that exists:

- `.workflow/spec.md`, `.workflow/picks.md`, and `.workflow/tasks.md`;
- `.workflow/critic/`, the whole folder: every critic loop's rounds, triages, `done` and `verified` markers, and archived `-pass-<n>` folders;
- `.workflow/handoff-note.md`, `.workflow/commit-plan.json`, and `.workflow/chain-handoff.md`;
- every file in `artifacts/`, keeping the folder: test-run output (the test reports, the loop's suite logs, and the logs runs write there), which the next run writes again. Left alone it only grows.

Keep `.workflow/release-check/` (the release check's, deleted at its end) and `.workflow/loop.lock` (the loop's own). Left behind, the critic folders' `done` and `verified` markers would make the next feature's chain skip its critic loops. Verify every listed path is gone.

### 5. Delete the feature branch

First unset the feature branch's upstream: `git branch --unset-upstream <feature-branch>` (if it has none, git reports that; continue). The feature branch tracks its remote copy from the branch-creation push, and that copy was never pushed again, so it lacks the feature's commits. With an upstream set, `git branch -d` checks the branch against its upstream, not against the milestone branch, and refuses. Unsetting the upstream changes no commits and no remote; `-d` then checks against the current branch, the milestone branch, which step 4 confirmed holds the feature's work.

Then delete the feature branch (`git branch -d`). It succeeds; if it refuses anyway, stop and report it, with the command for the user to run (the spec and task list are already gone, so this skill cannot be re-invoked for it). Never use `-D`. Verify it is gone. The feature's work now lives on the milestone branch.

Then delete the feature branch on the remote, before exiting. It was pushed when the feature was added, so it is normally there: check with `git ls-remote --heads origin <feature-branch>`. If it exists, run `git push origin --delete <feature-branch>`. The user's invocation of this skill is the approval for this push; do not ask again. Verify the remote branch is gone. If the push fails, do not stop: report that the remote branch remains (and the command to delete it later), and continue. Nothing is lost — the feature's work is merged into the milestone branch.

Then push the milestone branch: `git push origin <milestone-branch>`. The user's invocation of this skill is the approval for this push; do not ask again. Never force-push. Verify it: `git status` reports the branch up to date with `origin/<milestone-branch>`. If the push fails, do not stop: report that the milestone branch is unpushed (and the command to push it later), and continue.

### 6. Update the state

Invoke the `update-state` skill with the argument `Implementation Done`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome. Then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.

### 7. Report the outcome

Report what was done: the test result, the feature merged, the files deleted, and the state. The user reads this to confirm the feature is closed.

## Rules

- This skill closes a feature. It does not release a milestone, and it does not start a new feature.
- The full suite is green before any merge. Red or zero tests is a stop. If the merge is not a fast-forward, the suite runs again on the merged code before anything is deleted.
- Order: test, merge, delete the cycle's files, then delete the feature branch (local, then remote). Nothing is deleted before the merge succeeds.
- The spec, the task list, and the critic loops' files are deleted. They are temporary, and they belong to this feature only. A feature closes only when all of its spec work is done — nothing carries forward. Unfinished work is finished, or formally descoped via a Major update, before the feature closes.
- The feature branch merges into the milestone branch, and only into the milestone branch. It never merges directly to `main`.
- The feature branch is deleted right after it merges: its upstream unset, then `git branch -d` (never `-D`), then on the remote with `git push origin --delete <feature-branch>`. A merged branch is not kept, locally or on the remote.
- This skill makes two pushes: the remote feature-branch delete, then the milestone branch (never forced). The user's invocation of this skill is the approval for both; do not ask again. Nothing is pushed if the suite is red or the merge did not complete.
- If the merge conflicts, stop and report it. Do not resolve a conflict on the user's behalf.
- The feature's work must be committed before the feature closes. Uncommitted changes are a stop.
- This skill is self-contained. It inlines the rules it needs and references only committed files plus `.workflow/state.md` and the cycle's files in `.workflow/`, and the `run-tests` and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Tests: <count> passed, full suite, on <branch>
Feature: <feature name> merged into <milestone branch>
Feature branch: deleted locally; remote <deleted | kept — push failed | was not on the remote>
Milestone branch: <pushed to origin | unpushed — push failed>
Cycle files: deleted — spec, task list, critic/, and any handoff or commit-plan file
State: Implementation Done, last completed Close Feature
Next: the user starts a fresh session (or runs `/clear`).
```

From Implementation Done, the user chooses more features, or releasing the milestone.

## Edges

| Scenario | Action |
| --- | --- |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| On neither the feature branch nor a milestone branch that already contains the feature merge | Stop, report the branch |
| On the milestone branch, feature branch already merged | Resume: run the suite on the milestone branch, skip the merge, then delete the cycle's files, then the branch |
| A merge is in progress | Stop. The user finishes the merge commit, then re-invokes |
| Full suite red, or zero tests ran | Stop. Do not merge, do not delete anything — report it |
| Milestone branch is an ancestor of the feature branch | Fast-forward merge. The pre-merge suite covers the merged code |
| Milestone branch is not an ancestor (it moved) | Merge, then run the suite again on the milestone branch before deleting anything |
| Post-merge suite red, or zero tests ran | Stop. Do not undo the merge, do not delete anything, do not push — report it and the commits the feature branch lacked |
| Spec or task list does not exist | Stop, report it |
| A task in the task list is not Done | Stop. Report the unfinished tasks, with their IDs and statuses. The feature is not done |
| Milestone branch does not exist | Stop. There is nothing to merge into — report it |
| Uncommitted changes | Stop. The feature's work must be committed first — report the files |
| The merge conflicts | Stop and report the conflict. Do not resolve it. Nothing is deleted. The user resolves it and commits the merge, then re-invokes this skill |
| `git branch -d` refuses: not fully merged | Prevented by unsetting the upstream first. If it still refuses, stop and report it with the command; never `-D` |
| Feature branch exists on the remote | `git push origin --delete <feature-branch>`. The invocation is the approval |
| The remote delete push fails | Do not stop. Report that the remote branch remains, with the command to delete it later, and continue |
| The milestone branch push fails | Do not stop. Report that the milestone branch is unpushed, with the command to push it later, and continue |
| The milestone branch push is rejected (remote moved) | Do not force. Report it as unpushed and continue; the user directs the fix |
| Asked to merge to `main` | Stop. The feature branch merges into the milestone branch only |

## Template

After the suite is green, in this order:

```
git checkout <milestone-branch>
git merge <feature-branch>
git branch --merged <milestone-branch>    # must list <feature-branch>
# delete .workflow/spec.md, .workflow/tasks.md, .workflow/critic/, and any handoff or commit-plan file
git branch --unset-upstream <feature-branch>
git branch -d <feature-branch>
git ls-remote --heads origin <feature-branch>
git push origin --delete <feature-branch>   # the invocation is the approval
git push origin <milestone-branch>        # the invocation is the approval
```
