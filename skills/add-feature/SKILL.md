---
name: add-feature
model: sonnet
description: "Starts a feature from the document the user wrote: its branch off the milestone branch, the document's commit, and the push. Use when the user says add a feature or invokes /add-feature. Not for writing the document or planning the feature."
argument-hint: "[feature-file]"
disable-model-invocation: true
---

# add-feature

Start one feature of the current milestone. The user has written its document.

## 1. Find the document

Take the file name the user gave. Otherwise it is the one new file in `docs/features/` (`git status --porcelain docs/features/`); with none or several, ask. One feature at a time.

Stop, change nothing, and say what is wrong unless all of this holds:

- The milestone branch is checked out (`stage` names the milestone), and nothing but the document is uncommitted.
- The name fits the project's pattern for features, which is `feature-<nn>-<slug>.md` in lower case unless `workflow.json` has another under `branches`, and git does not track it yet.
- Its branch does not exist, here or on the remote.
- `.workflow/spec.md` and `.workflow/tasks.md` do not exist: they would belong to a feature that is not closed.

**The document may have any form:** a user story, a ticket, a page of notes, a few lines. Never ask the user to rewrite it. It has to say what someone can do when the feature is there. When it does not, ask, and offer to add that in their words. The rest is what planning is for.

When the name does not fit, or the file is not Markdown, propose a name or a copy that does, and make it after a yes. When there is no document at all, but the user says or pastes what they want, write it down in their words, and show it to them before you go on. When it describes several features, say so, and propose where to split it.

Read the document through once. Tell the user about anything that will make planning hard, such as two rules that contradict each other or a goal nobody could check, and offer to wait. Do not edit it yourself. This is the last moment to edit it: from here on the spec replaces it.

## 2. Start it

The branch is the file name without `.md`, with the prefix of the pattern when it has one: `feature/{name}` makes `login.md` the branch `feature/login`.

```
git checkout -b <branch>
python .claude/workflow commit -m "docs(feature): Add <branch>" docs/features/<file>
python .claude/workflow publish push <branch> --set-upstream
python .claude/workflow stage --to "Planning"
```

If the milestone branch is not on the remote yet, push it first (`publish push <milestone-branch>`).

## 3. Report

The feature and its branch. Next: `/plan-feature` in a new session.
