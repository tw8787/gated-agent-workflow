---
name: add-milestone
model: sonnet
description: Adds a milestone to the project. Use when the user says add a milestone, create a new milestone, or invokes /add-milestone with a milestone file. Creates the milestone branch off main, commits the milestone file on that branch, sets the version to the milestone's Version plus -dev, and pushes that branch. Not for adding a feature, writing a milestone document, running a Planning Session, or merging a branch.
disable-model-invocation: true
argument-hint: "[milestone-file]"
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git checkout *)
  - Bash(git log *)
  - Bash(git ls-files *)
  - Bash(git ls-remote *)
  - Bash(git add *)
  - Bash(git commit *)
  - Bash(git push *)
  - Bash(python scripts/git_publish.py*)
---

# add-milestone

## Trigger

The user invokes `/add-milestone`, optionally with a milestone filename after it, for example `/add-milestone milestone-02-second-dungeon`. Only the user invokes this skill.

## Objective

Add one milestone to the project: create its branch off main, commit its milestone file on that branch, set the version to the milestone's Version plus `-dev`, and push that branch. Nothing else.

## Context

Read these files, in this order, before doing any git work:

1. `.workflow/state.md` — the current node, feature, milestone, and last completed node.
2. The milestone file itself, in `docs/milestones/` — read it to verify its header and filename, and to read its Version field, the release version this milestone ships as.
3. the version file — `workflow.json`'s `version.file`, which holds the current version.
4. `README.md` — the version line.

This skill reads only the four files above.

The user writes the milestone document before invoking this skill. If the milestone file does not exist yet, stop.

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

### 1. State guard — run first, before any git work

Read `.workflow/state.md`, then verify it against disk:

- Run `git status` and `git branch --show-current`.
- Run `git log --oneline -3`.

Stop, do no work, and report the current state and what to invoke instead, if any of these is true:

- `.workflow/state.md` is missing. Offer to recreate it from disk with user approval, or start at the beginning of the graph. Recreate it only with the user's approval.
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. This skill runs only at the beginning of a cycle, on `main`, with no feature or milestone picked yet.
- The current git branch is not `main`. The milestone branch is created off `main`, and only `main`.
- `git status` shows uncommitted changes other than the milestone file itself. Leave the other changes alone — commit only the milestone file.
- The files on disk contradict `.workflow/state.md` — a spec or task list exists, or a feature or milestone is already named. Files on disk win.

### 2. Find the milestone file

Use `$ARGUMENTS` if the user passed a filename. Otherwise detect it:

- Run `git status --porcelain docs/milestones/`.
- If exactly one new untracked file is there, use it.
- If there are zero, or more than one, stop and ask the user which file to add.

Verify the filename before proceeding:

- It is `milestone-[nn]-[slug].md`, lowercase kebab-case, in `docs/milestones/`.
- The branch name is the filename without `.md`, for example `milestone-01-first-prototype`.
- The file header has Title, Last modified, Status, and Version, in that order. If the header is missing or wrong, stop and tell the user to fix it.
- The Version field is a valid SemVer version, for example `0.1.0`. That is the release version; the code carries it plus `-dev` while the milestone is in progress. If the Version field is missing or not a valid SemVer version, stop and tell the user to fix it.
- The file is untracked, not already committed on `main`. Run `git ls-files docs/milestones/<milestone-file>` — if it returns the file, stop. That means `main` is not in the correct state: milestone files live on their branches, never on `main`. Tell the user to delete the file from `main` first, then invoke this skill again.

### 3. Check the branch does not already exist

Run `git branch --list <milestone-branch>` and `git ls-remote --heads origin <milestone-branch>`.

If the branch already exists locally or on the remote, stop. Tell the user it exists and ask what to do. The branch stays as it is until the user decides.

### 4. Create the milestone branch off main

```bash
git checkout main
git checkout -b <milestone-branch>
```

Verify after each command before moving on: `git branch --show-current` shows the new branch, and `git log --oneline -1` shows the same commit as `main` before the branch was created. If either check fails, stop and report it.

### 5. Commit the milestone file

The file is untracked, written by the user before this skill ran. There is no other case — a file already committed on `main` is a stop at step 2, not a case to handle.

```bash
git add docs/milestones/<milestone-file>
git status
```

Verify `git status` shows only that one file staged, and `.workflow/state.md` does not show as a file to commit. Then invoke the `commit` skill to format the message. The message for this commit is:

```
docs(milestone): Add <milestone-file without .md>
```

Commit only that file, on the milestone branch. Let local hooks run; if one blocks, stop.

### 6. Set the version to the milestone's Version plus `-dev`

The version is set when the milestone is added, from the milestone document's Version field — that field is the authority for what this milestone ships as. Nothing else sets the next `-dev` version; the release does not bump to a next version.

- Read the Version field from the milestone file (verified in step 2), for example `0.1.0`. The dev version is `<Version>-dev`, for example `0.1.0-dev`.
- Edit the version file (`workflow.json`'s `version.file`) in place: set the version to the dev version. Edit `README.md` in place: set the version line to the dev version.
- If the version file and `README.md` already carry the dev version, there is nothing to change — skip the commit in this step and report that the version was already set.
- Otherwise, stage only those two files and verify `git status` shows only them, then invoke the `commit` skill to format the message. The message for this commit is:

```
chore(game): Set game version to X.Y.Z-dev
```

This commit is on the milestone branch, not on `main`. Main stays at the last shipped version until this milestone ships.

### 7. Push the milestone branch

```bash
git push -u origin <milestone-branch>
```

Verify the push succeeded: the command exits 0 and the remote branch exists. This branch-creation push is the only push this skill ever makes, and the only push Claude can do without explicit approval per push.

If the push fails for any reason — including a hook blocking a commit in step 5 or 6 — stop. That is a user intervention. A failed commit or push stays failed until the user directs the fix.

### 8. Update the state, then stop

Invoke the `update-state` skill with the argument `Feature`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome.

Then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.

## Rules

- The milestone file is committed on its milestone branch only.
- One milestone per invocation. If the user names two milestones, stop and ask which one to add first.
- Leave the milestone content untouched. Header, Goal, Deliverables, Acceptance criteria, Feature, and Design details are the user's document, not this skill's job.
- `.workflow/state.md` stays out of every commit. Verify with `git status` that it still shows as ignored.
- The version is set here, when the milestone is added, from the milestone's Version field plus `-dev`. The release never bumps to a next version.
- This skill is self-contained. It inlines the rules it needs and references only committed files: `docs/milestones/`, the version file, `README.md`, and the `commit` and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Milestone added: <milestone-file>
Branch: <milestone-branch>
Version: <Version>-dev
Commits: <milestone-file commit hash>, <version commit hash>
Pushed: yes, git push -u origin <milestone-branch>
State: Feature, last completed Milestone
Next: the user starts a fresh session (or runs `/clear`).
```

If the version was already set in step 6, the Commits line shows only the milestone-file commit hash, and the report says the version was already set.

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.workflow/state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on `main` | Stop. The milestone branch is created off `main` |
| No milestone file, or more than one candidate | Stop and ask which file to add |
| Milestone file already tracked on `main` | Stop, tell the user to delete it from `main` first, then invoke this skill again |
| Milestone filename or branch name wrong | Stop, tell the user the expected `milestone-[nn]-[slug].md` form |
| Branch already exists locally or on the remote | Stop, tell the user it exists, ask what to do |
| `git status` shows other uncommitted changes | Stop, leave them alone |
| Commit fails, including a hook blocking it | Stop — user intervention, the user directs the fix |
| Push fails | Stop — user intervention |
| User asks to add a feature in the same invocation | Stop after the milestone. A feature is added separately, after this branch is pushed |
| Milestone Version field missing or not a valid SemVer version | Stop, tell the user to fix the header |
| Version already set (the version file and `README.md` already carry `<Version>-dev`) | Skip the version commit, report it, continue to push |
