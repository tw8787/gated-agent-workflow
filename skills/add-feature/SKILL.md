---
name: add-feature
model: sonnet
description: Adds a feature to the current milestone. Use when the user says add a feature, create a new feature, or invokes /add-feature with a feature file. Creates the feature branch off the milestone branch, commits the feature file on that branch, and pushes that branch. Not for adding a milestone, writing a feature document, running a Planning Session, or merging a branch.
disable-model-invocation: true
argument-hint: "[feature-file]"
allowed-tools:
  - Read
  - Glob
  - Grep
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

# add-feature

## Trigger

The user invokes `/add-feature`, optionally with a feature filename after it, for example `/add-feature-02-second-dungeon`. Only the user invokes this skill.

## Objective

Add one feature to the current milestone: create its branch off the milestone branch, commit its feature file on that branch, and push that branch. Nothing else.

## Context

Read these files, in this order, before doing any git work:

1. `.workflow/state.md` — the current node, feature, milestone, and last completed node.
2. The milestone file itself, in `docs/milestones/` — read it only to verify it exists and to get the milestone branch name.
3. The feature file itself, in `docs/features/` — read it only to verify its header and filename.

This skill reads only the three files above.

The user writes the feature document before invoking this skill. If the feature file does not exist yet, stop.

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
- The node is not checked here: the state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it. This skill runs only after a milestone is picked, or after a feature finishes.
- The current git branch is not the milestone branch. The feature branch is created off the milestone branch, and only the milestone branch. Derive the expected branch from Milestone: the milestone branch is named after the milestone file.
- `git status` shows uncommitted changes other than the feature file itself. Leave the other changes alone — commit only the feature file.
- The files on disk contradict `.workflow/state.md` — a spec or task list exists, or the milestone file or milestone branch is missing. Files on disk win.

### 2. Find the feature file

Use `$ARGUMENTS` if the user passed a filename. Otherwise detect it:

- Run `git status --porcelain docs/features/`.
- If exactly one new untracked file is there, use it.
- If there are zero, or more than one, stop and ask the user which file to add.

Verify the filename before proceeding:

- It is `feature-[nn]-[slug].md`, lowercase kebab-case, in `docs/features/`.
- The branch name is the filename without `.md`, for example `feature-01-collision-and-switching-prototype`.
- The file header has Title, Last modified, and Purpose, in that order. If the header is missing or wrong, stop and tell the user to fix it.
- The file is untracked, not already committed. Run `git ls-files docs/features/<feature-file>` — if it returns the file, stop. That means it is already added. Tell the user it is already added and to pick a different feature file, or check the state.

### 3. Check the milestone exists and is pushed

Check the milestone file exists in `docs/milestones/` and the milestone branch exists. If either is missing, stop and tell the user to add the milestone first.

Check the milestone branch is pushed (`git ls-remote --heads origin <milestone-branch>`). If it is not on the remote, push it (`git push -u origin <milestone-branch>`) before creating the feature branch, so the milestone file is visible in the feature branch.

### 4. Check the feature branch does not already exist

Run `git branch --list <feature-branch>` and `git ls-remote --heads origin <feature-branch>`.

If the branch already exists locally or on the remote, stop. Tell the user it exists and ask what to do. The branch stays as it is until the user decides.

### 5. Create the feature branch off the milestone branch

```bash
git checkout <milestone-branch>
git checkout -b <feature-branch>
```

Verify after each command before moving on: `git branch --show-current` shows the new branch, and `git log --oneline -1` shows the same commit as the milestone branch before the branch was created. If either check fails, stop and report it.

### 6. Commit the feature file

The file is untracked, written by the user before this skill ran. There is no other case — a file already committed is a stop at step 2, not a case to handle.

```bash
git add docs/features/<feature-file>
git status
```

Verify `git status` shows only that one file staged, and `.workflow/state.md` does not show as a file to commit. Then invoke the `commit` skill to format the message. The message for this commit is:

```
docs(feature): Add <feature-file without .md>
```

Commit only that file, on the feature branch. Let local hooks run; if one blocks, stop.

### 7. Push the feature branch

```bash
git push -u origin <feature-branch>
```

Verify the push succeeded: the command exits 0 and the remote branch exists. This branch-creation push is the only push this skill ever makes, and the only push Claude can do without explicit approval per push.

If the push fails for any reason — including a hook blocking a commit in step 6 — stop. That is a user intervention. A failed commit or push stays failed until the user directs the fix.

### 8. Update the state, then stop

Invoke the `update-state` skill with the argument `Planning Session`. That argument is the destination node — the one piece of information only this skill knows, because it ran the node and knows the outcome.

Then stop. The user starts a fresh session (or runs `/clear`) and invokes the next skill there.

## Rules

- The feature file is committed on its feature branch only.
- One feature per invocation. If the user names two features, stop and ask which one to add first.
- Leave the feature content untouched. Title, Last modified, Purpose, and the body are the user's document, not this skill's job.
- `.workflow/state.md` stays out of every commit. Verify with `git status` that it still shows as ignored.
- This skill is self-contained. It inlines the rules it needs and references only committed files: `docs/milestones/`, `docs/features/`, and the `commit` and `update-state` skills.
- If a step fails, stop and report it, and wait for the user to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Feature added: <feature-file>
Branch: <feature-branch>
Commit: <short hash>
Pushed: yes, git push -u origin <feature-branch>
State: Planning Session, last completed Feature
Next: the user starts a fresh session (or runs `/clear`).
```

If the skill stopped at the guard or at any step, report instead: what the current state is, which check failed, and what to invoke instead. Report only. The report itself does no work.

## Edges

| Scenario | Action |
|---|---|
| `.workflow/state.md` missing | Stop, offer to recreate it from disk with approval, or start at the beginning of the graph |
| Refused by the state hook (`.claude/hooks/enforce-state.py`) | Stop. Report the hook's reason; never work around it |
| Not on the milestone branch | Stop. The feature branch is created off the milestone branch |
| No feature file, or more than one candidate | Stop and ask which file to add |
| Feature file already tracked in git | Stop, tell the user it is already added |
| Feature filename or branch name wrong | Stop, tell the user the expected `feature-[nn]-[slug].md` form |
| Milestone file or milestone branch missing | Stop, tell the user to add the milestone first |
| Feature branch already exists locally or on the remote | Stop, tell the user it exists, ask what to do |
| `git status` shows other uncommitted changes | Stop, leave them alone |
| Commit fails, including a hook blocking it | Stop — user intervention, the user directs the fix |
| Push fails | Stop — user intervention |
| User asks to start a Planning Session in the same invocation | Stop after the feature. The Planning Session is a separate invocation, after this branch is pushed |
