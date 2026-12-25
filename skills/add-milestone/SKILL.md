---
name: add-milestone
model: sonnet
description: "Starts a milestone from the document the user wrote: its branch off main, the document's commit, the -dev version, and the push. Use when the user says add a milestone or invokes /add-milestone. Not for writing the document."
argument-hint: "[milestone-file]"
disable-model-invocation: true
---

# add-milestone

Start one milestone. The user has written its document. Its content is theirs: never change it.

## 1. Find the document

Take the file name the user gave. Otherwise it is the one new file in `docs/milestones/` (`git status --porcelain docs/milestones/`); with none or several, ask. One milestone at a time.

Stop, change nothing, and say what is wrong unless all of this holds:

- The main branch is checked out (`settings main_branch` names it), and nothing but the document is uncommitted.
- The name fits the project's pattern for milestones, which is `milestone-<nn>-<slug>.md` in lower case unless `workflow.json` has another under `branches`, and git does not track it yet.
- Its header has Title, Last modified, Status, and Version, and Version is `X.Y.Z`, with the middle number one higher than the last release. If the user wants another number, that is their choice.
- Its branch does not exist, here or on the remote (`git ls-remote --heads origin <branch>`).

## 2. Start it

The branch is the file name without `.md`, with the prefix of the pattern when it has one: `release/{name}` makes `v2.md` the branch `release/v2`.

```
git checkout -b <branch>
python .claude/workflow commit -m "docs(milestone): Add <branch>" docs/milestones/<file>
```

Set the version to `<Version>-dev` in the version file `workflow.json` names, and in `README.md` where it states the version. If that changed anything, commit those files as `chore(version): Set the version to X.Y.Z-dev`.

```
python .claude/workflow publish push <branch> --set-upstream
python .claude/workflow stage --to "Feature"
```

## 3. Report

The milestone, its branch, and the version. Next: the user writes a feature document, then `/add-feature` in a new session.
