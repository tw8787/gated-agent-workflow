---
name: release-milestone
model: sonnet
description: "Release a finished milestone: merge the milestone branch into main, bump the version to the release version, and tag the release. Use when release-check dispatches it, after the release check is recorded on the milestone branch and the user confirmed the release. Never invoked directly by the user. Not for closing a scope, starting a new milestone, or bumping the version outside a release."
user-invocable: false
allowed-tools: Read, Glob, Grep, Write, Bash(git status *), Bash(git branch *), Bash(git log *), Bash(git checkout *), Bash(git merge *), Bash(git merge-base *), Bash(git rev-parse *), Bash(git ls-remote *), Bash(git push *), Bash(git tag *)
  - Bash(powershell -ExecutionPolicy Bypass -File scripts/git-publish.ps1*)
---

# release-milestone

## Trigger

`release-check` dispatches this skill as its last step: the milestone's last scope is closed, the release check is recorded on the milestone branch, and the user answered yes to the release confirmation. The milestone branch merges into `main`, the version bumps to the release version, and the release is tagged. The user never invokes it directly (`user-invocable: false`), so no release skips the check. To resume a release that stopped, the user invokes `/release-check` again, which finds the record commit in git and dispatches this skill again.

The release confirmation the user gave in `release-check` is the approval for every merge and push this skill makes.

## Objective

Release the milestone: mark it complete, merge its branch into `main`, bump the version to the release version, and tag the release. Nothing else.

## Context

Read these, in order:

1. `.state.md` — the milestone (the Milestone field names it), and the Current node (Implementation Done).
2. The milestone file in `docs/milestones/` — the milestone's title, its Version field (the release version, for example `0.1.0`), and its Status.
3. `project.godot` — the current version, in `application/config/version` (it carries the `-dev` version, for example `0.1.0-dev`).
4. `README.md` — the version line, to update it with the release version.

The milestone's Version field is the release version. During development the code carries the `-dev` pre-release of that version. The milestone's Version field does not change at release — the code version changes to match it.

After the release, `main` stays at the release version. The next `-dev` version is set when the next milestone is added, by `add-milestone`, from that milestone's Version field — the release does not bump to a next version.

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

1. **Guard.** Stop and report it if any of these is true:
   - The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.
   - The current branch is neither the milestone branch (the branch named after the milestone file) nor `main`. The milestone branch is where a release starts; `main` is where a release that stopped after its merge resumes.
   - The milestone file does not exist in `docs/milestones/`.
   - A scope branch still exists. Every scope is closed and its branch deleted before the release. Stop and report the scope branches.
   - A merge is in progress (`git status` reports unmerged paths, or that a merge is still being concluded). The user finishes resolving the conflict and commits the merge on `main`, then re-invokes this skill.
   - `git status` shows uncommitted changes, other than the files of one release step whose commit failed on a previous run: the milestone file (step 3), or `project.godot` and `README.md` (step 6). Those are a pending commit, finished in step 1b. Any other uncommitted change is a stop: the milestone's work must be committed before the release.
   - The milestone file has no Version field, or the Version is not a valid SemVer version.
   - `project.godot` carries neither the `-dev` version of the milestone's Version (for example `0.1.0-dev`) nor, on a resume past step 6, the release version itself (`0.1.0`). Report the version it carries.
   - The milestone Status is Completed, but the git log has no `docs(milestone): Mark Milestone [nn] complete` commit. The Status was set early, by hand, not by this skill.
   - The milestone branch (or `main`, on a resume past step 5) has no commit `docs(milestone): Record the release check` for this milestone, or a file other than the milestone file changed after it (`git diff --name-only <that commit>..HEAD`; on `main`, `project.godot` and `README.md` may also have changed). The milestone was not checked, or changed after its check: stop, and report that `/release-check` runs first.
1b. **Find where to start.** A release can stop partway — a merge conflict, a red test run, a failed push, a hook blocking a commit. Re-invoking the skill resumes it. Judge each step from git, never from memory, and start at the first step not yet done. Report which steps were found done.

   | Step | Done when |
   |---|---|
   | 3. Mark complete | The log has `docs(milestone): Mark Milestone [nn] complete` |
   | 5. Merge into main | `main` contains the step 3 commit (`git merge-base --is-ancestor <step 3 commit> main`) |
   | 6. Release commit | `main` has `chore(game): Set game version to X.Y.Z`, and `project.godot` on `main` reads `X.Y.Z` |
   | 7. Tag and push | Tag `vX.Y.Z` exists and points at the step 6 commit; `git ls-remote --tags origin vX.Y.Z` lists it; `git ls-remote --heads origin main` matches `git rev-parse main` |
   | 8. Branch cleanup | `git branch --list <milestone-branch>` and `git ls-remote --heads origin <milestone-branch>` are both empty |

   - A pending commit comes first. If the first step not done has its edit already in the working tree (its commit failed last time), review the diff, then make only that step's commit with its exact subject — do not redo the edit.
   - If step 3 is not done, the release has not merged yet: be on the milestone branch (stop if on `main`), run step 2, then continue at the first step not done.
   - If step 5 is done but step 6 is not, be on `main` (check it out if needed). Run the full suite on `main` before going further — the merge, or a conflict resolution, may have changed the code. Then continue at step 6.
   - If step 6 is done, only the tag, the pushes, and the remote branch can be left: continue at step 7, skipping any part already done. If tag `vX.Y.Z` exists but points at a different commit, stop and report it — never move a tag.
   - If every step is done, go straight to step 9.
2. **Run the full test suite.** Dispatch `test-godot` to run the full suite on the milestone branch, before any release commit or merge. The suite must be green with a test count above zero. If it is red, or zero tests ran, stop and report it: commit nothing, merge nothing. The user directs the fix. On a resume after the merge, this run happens on `main` instead (step 1b).
3. **Mark the milestone complete.** Edit the milestone file in place, in the milestone document format (header fields Title, Last modified, Status, Version only — add no new header field):
   - Status: `Completed — shipped as vX.Y.Z on YYYY-MM-DD`, one line.
   - The `## Release` section (the last section; it reads `Not released.` until now): the scopes the milestone shipped (from the `Add scope-` commits on the milestone branch; a scope usually merges as a fast-forward, with no merge commit), the final test count (from step 2), what the release check fixed in one line (from its commits, and the body of `docs(milestone): Record the release check`), and which Documentation was updated. Add the section if the file predates it. The milestone document is the record of the release; the decisions log does not record releases.
   - Last modified: today.
   - Do not touch the Open items and risks section: the release check already carried its open items there.

   Commit it by invoking the `commit` skill, as `docs(milestone): Mark Milestone [nn] complete`.
4. **No decision entry.** A release is not a game decision: the milestone document (step 3) is its record. Go to step 5.
5. **Merge the milestone branch into main.** First check whether the merge is a fast-forward: `git merge-base --is-ancestor main <milestone-branch>`. Exit 0 means `main` has not moved since the milestone branch was cut, so the merged code is exactly the code step 2 tested. Exit 1 means `main` has commits the milestone branch lacks (for example docs commits made directly on `main`), so the merged code has not been tested yet. Check out `main`, then merge the milestone branch. The release confirmation is the approval for the merge. A conflict is a stop — do not resolve it, do not force it. The user resolves it, commits the merge on `main`, and re-invokes this skill; step 1b finds the merge done and runs the suite on `main` before continuing. If the merge was not a fast-forward, dispatch `test-godot` to run the full suite on `main` before going further; if it is red, or zero tests ran, stop and report it, naming the `main` commits the milestone branch lacked — do not undo the merge, make no release commit, create no tag, push nothing. The user directs the fix and re-invokes this skill; step 1b resumes on `main`. Do not delete the milestone branch yet, locally or on the remote — branch cleanup happens last, in step 8, after `main` and the tag are pushed.
6. **Release commit on main.** Edit `project.godot` in place: set `application/config/version` to the release version (drop the `-dev`, for example `0.1.0`). Edit `README.md` in place: set the version line to the release version. Commit both by invoking the `commit` skill, as `chore(game): Set game version to X.Y.Z`.
7. **Tag and push the release.** Create an annotated tag on the release commit: `git tag -a vX.Y.Z -m "Milestone [nn]: [Title]"`. Push the tag: `git push origin vX.Y.Z`. Then push `main`: `git push origin main`. Verify both pushes succeeded. The tag still points at the release commit. If either push fails, stop and report it — keep the milestone branch, locally and on the remote; re-invoking resumes here.
8. **Delete the milestone branch, locally and on the remote.** Only after `main` and the tag are on the remote. The release confirmation is the approval for the remote delete; do not ask again. Locally, first unset its upstream: `git branch --unset-upstream <milestone-branch>` (if it has none, git reports that; continue). The milestone branch tracks its remote copy from the branch-creation push, and that copy was never pushed again, so it lacks the milestone's commits. With an upstream set, `git branch -d` checks the branch against its upstream, not against `main`, and refuses. Unsetting the upstream changes no commits and no remote. Then, on `main`: `git branch -d <milestone-branch>` (it now checks against `main`, which holds the merge; if it still refuses, stop and report it — never use `-D`). Then on the remote: `git push origin --delete <milestone-branch>`.
9. **Update the state.** Invoke the `update-state` skill with the argument `Milestone`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome. Then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.
10. **Report the outcome.** The test result, the milestone released, the tag, and the state.

## Rules

- This skill releases a milestone — it does not close a scope and does not start a new milestone.
- The milestone branch merges into `main` only, never into another branch.
- The full suite is green on the milestone branch before any release commit or merge. Red or zero tests is a stop. If the merge into `main` is not a fast-forward, the suite runs again on `main` before the release commit, the tag, or any push.
- The milestone branch is deleted last, locally and on the remote, only after `main` and the tag are pushed.
- The version bump and tag happen only at milestone completion, never per scope or per card.
- The tag points at the release commit. After the release, `main` stays at the release version. The next `-dev` version is set when the next milestone is added, by `add-milestone`, from that milestone's Version field.
- Tags do not auto-push. Push the tag explicitly. Never move a pushed tag.
- A merge conflict is a stop, never resolved on the user's behalf.
- The milestone's work must be committed before the release.
- The release is resumable. Re-invoking after any stop picks up at the first step not yet done, judged from git (step 1b). Use the commit subjects exactly as written in steps 3, 4, and 6 — step 1b finds the done steps by them.
- Every step is safe to re-check: a step found done is skipped, never redone. No commit is made twice, and a tag is never recreated or moved.
- Reached only through `release-check`, after its record commit and the user's release confirmation. That confirmation is the approval for every merge and push here.
- Self-contained: it inlines the rules it needs and references only committed files plus `.state.md`, and the `test-godot`, `commit`, and `update-state` skills.

## Output

```
Resumed: <no | yes — steps already done: <list>>
Tests: <count> passed, full suite, on <branch>
Milestone: <milestone name> released as vX.Y.Z
Tag: vX.Y.Z (points at the release commit)
Version on main: X.Y.Z
State: Milestone, last completed Implementation Done
Next: the user starts a fresh session (or runs `/clear`).
```

The next milestone's `-dev` version is set when that milestone is added, by `add-milestone`, from its Version field.

From Milestone, the user picks the next milestone.

## Edges

| Situation | Action |
|-----------|--------|
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| On neither the milestone branch nor `main` | Stop. Report the current branch |
| On `main`, but steps 3–4 are not all done | Stop. The release has not merged yet; it continues on the milestone branch |
| Milestone file does not exist | Stop. Report it |
| A scope branch still exists | Stop. Report the scope branches. The scope is not closed |
| A merge is in progress | Stop. The user finishes the merge commit on `main`, then re-invokes |
| Uncommitted changes | Stop. Report them. Commit the work first |
| Milestone has no Version field, or the Version is not valid SemVer | Stop. Report it |
| `project.godot` carries neither the `-dev` version nor the release version | Stop. Report the version it carries |
| Status Completed with no `Mark Milestone [nn] complete` commit | Stop. The Status was set by hand, not by this skill |
| No release check record commit, or other files changed after it | Stop. `/release-check` runs first |
| The user invokes `/release-milestone` directly | Not possible (`user-invocable: false`). The user invokes `/release-check`, which dispatches this skill |
| Re-invoked after a stop | Resume at the first step not done (step 1b); report which steps were already done |
| A step's commit failed last time; its edit is still uncommitted | Review the diff and make that commit only — do not redo the edit |
| Resumed after the merge, before the release commit | Run the full suite on `main` first |
| Tag `vX.Y.Z` exists but points at a different commit | Stop. Never move a tag |
| Every step already done | Go straight to update-state |
| Full suite red, or zero tests ran | Stop. Commit nothing, merge nothing — report it |
| `main` is an ancestor of the milestone branch | Fast-forward merge. The pre-merge suite covers the merged code |
| `main` is not an ancestor (it has its own commits) | Merge, then run the suite again on `main` before the release commit, tag, or push |
| Post-merge suite on `main` red, or zero tests ran | Stop. Do not undo the merge; no release commit, no tag, no push — report it and the `main` commits the milestone branch lacked |
| The merge conflicts | Stop. Do not resolve it. The user resolves it, commits the merge, and re-invokes this skill |
| Pushing `main` or the tag fails | Stop, report it. Keep the milestone branch, locally and on the remote |
| `git branch -d` refuses the milestone branch: not fully merged | Prevented by unsetting the upstream first. If it still refuses, stop and report it; never `-D` |
| Asked to merge to a branch other than `main` | Stop. The milestone branch merges into `main` only |
| Asked to move a pushed tag | Stop. Never move a pushed tag |

## Template

The merge:

```
git checkout main
git merge <milestone-branch>
```

The tag, the pushes, then the branch cleanup, locally and on the remote:

```
git tag -a vX.Y.Z -m "Milestone [nn]: [Title]"
git push origin vX.Y.Z
git push origin main
git branch --unset-upstream <milestone-branch>
git branch -d <milestone-branch>
git push origin --delete <milestone-branch>
```

The version bump commits (via the `commit` skill):

```
chore(game): Set game version to X.Y.Z
```
