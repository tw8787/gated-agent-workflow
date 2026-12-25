---
name: add-milestone
model: sonnet
description: "Starts a milestone from the document the user wrote: its branch off main, the document's commit, the -dev version, and the push. Use when the user says add a milestone or invokes /add-milestone. Not for writing the document."
argument-hint: "[milestone-file]"
disable-model-invocation: true
---

# add-milestone

Start one milestone. The user has written its document. Its content is theirs: change nothing in it that they did not ask for.

## 1. Find the document

Take the file name the user gave. Otherwise it is the one new file in `docs/milestones/` (`git status --porcelain docs/milestones/`); with none or several, ask. One milestone at a time.

Stop, change nothing, and say what is wrong unless all of this holds:

- The main branch is checked out (`settings main_branch` names it), and nothing but the document is uncommitted.
- The name fits the project's pattern for milestones, which is `milestone-<nn>-<slug>.md` in lower case unless `workflow.json` has another under `branches`, and git does not track it yet.
- Its branch does not exist, here or on the remote (`git ls-remote --heads origin <branch>`, when there is a remote).

**The document may have any form.** What the workflow needs from it is little, so never ask the user to rewrite it:

- **What the milestone is for.** When the document is empty or does not say, ask, and offer to add it in their words.
- **Its version, `X.Y.Z`.** Take it from wherever the document gives one. When it gives none, propose the last release with the middle number one higher (`git tag --list`, or the version file), and ask. The version file keeps the answer.

When the name does not fit, or the file is not Markdown, propose a name or a copy that does, and make it after a yes. When there is no document at all, but the user says or pastes what they want, write it down in their words, and show it to them before you go on.

## 2. Start it

The branch is the file name without `.md`, with the prefix of the pattern when it has one: `release/{name}` makes `v2.md` the branch `release/v2`.

```
git checkout -b <branch>
python .claude/workflow commit -m "docs(milestone): Add <branch>" docs/milestones/<file>
```

Set the version to `<X.Y.Z>-dev` in the version file `workflow.json` names (when that file does not exist, make it, if it is one that holds only the version; otherwise ask), and in `README.md` where it states the version. If that changed anything, commit those files as `chore(version): Set the version to X.Y.Z-dev`.

```
python .claude/workflow publish push <branch> --set-upstream
python .claude/workflow stage --to "Feature"
```

## 3. Report

The milestone, its branch, and the version. Next: the user writes a feature document, then `/add-feature` in a new session.
