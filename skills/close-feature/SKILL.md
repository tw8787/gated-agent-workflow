---
name: close-feature
model: sonnet
description: "Closes a finished feature: tests it, merges it into the milestone branch, clears its working files, deletes its branch, and pushes. Use when the user invokes /close-feature at the Close stage. Not for releasing a milestone."
disable-model-invocation: true
---

# close-feature

The user's invocation is the approval for the merge and both pushes. Do not ask again. The order matters: nothing is deleted before the merge has succeeded.

`stage` names the feature and the milestone. Their branches have the documents' names, without `.md`, with the prefix of the project's pattern when it has one.

## 1. Check

Stop and say what is wrong unless every task is Done, nothing is uncommitted, and the feature branch is checked out. If the milestone branch is checked out and already holds the feature, the user has resolved a conflict: run the whole suite, and go on at step 3.

Run the whole suite: `python .claude/workflow test`. Red, or no tests, is a stop.

## 2. Merge

```
git merge-base --is-ancestor <milestone-branch> <feature-branch>
git checkout <milestone-branch>
python .claude/workflow publish merge <feature-branch>
```

If the first command failed, the milestone branch had commits the feature did not: run the whole suite again on the merged code, and stop if it is red. Leave the merge as it is, and name the commits the milestone branch had that the feature did not. The merge is only here, so the user can direct the fix.

A conflict is the user's to resolve. Stop, say which files, and tell them to commit the merge and invoke this again.

## 3. Clear and delete

```
python .claude/workflow clear-feature
git branch --unset-upstream <feature-branch>
git branch -d <feature-branch>
python .claude/workflow publish delete-remote <feature-branch>
python .claude/workflow publish push <milestone-branch>
```

Without a remote, the branch has no upstream to unset, and `publish` skips its two lines. The upstream is unset because git would compare the branch with its first push, and refuse. Never use `-D`. If a push fails, go on, and give the user the command for later.

## 4. Finish

`python .claude/workflow stage --to "Feature Closed"`

Report the tests, the merge, and any push that failed. Next, in a new session: `/add-feature` for the next one, or `/release-check` when the milestone is complete.
