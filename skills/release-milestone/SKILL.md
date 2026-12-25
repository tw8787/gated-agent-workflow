---
name: release-milestone
model: sonnet
description: "Releases a checked milestone: marks it complete, merges it into the main branch, sets the version, tags, pushes, and deletes the branch. Use when release-check dispatches it after the user said yes. Not for checking a milestone or closing a feature."
user-invocable: false
---

# release-milestone

The user's yes in `release-check` is the approval for every merge and push here. A release can stop halfway, so look at git first, and begin at the first step that is not done. Never judge that from memory. When the edit of a step is already in the working tree because its commit failed, check the diff, and make only that commit. Any other uncommitted change is a stop.

`<main>` is `settings main_branch`. The version `X.Y.Z` is the one in the version file, without its `-dev`; when you resume, it may already be without. Stop if there is none, or if the milestone document names another version as its own. If the document already says Completed but no commit marked it so, stop and ask. All commits go through `python .claude/workflow commit`, all merges and pushes through `python .claude/workflow publish`.

**1. Checked.** The log has `docs(milestone): Record the release check`, with no change after it to anything but the milestone document, the version file, and `README.md`. If not, stop: `/release-check` comes first. When `settings release_check.enabled` is false, this step is skipped.

**2. Tested.** Until the merge is done, on the milestone branch: `python .claude/workflow test`. Red, or no tests, is a stop.

**3. Marked complete.** The milestone document has the form its author gave it. Where it has a status or a date of the last change, update them, the status to `Completed: shipped as vX.Y.Z on <today>`. Then fill in `## Release`, which begins with that same line, and add the section at the end when there is none: the features (the `docs(feature): Add` commits in the log, since most merges leave no commit of their own), the number of tests, what the release check fixed, and which documents changed. Commit as `docs(milestone): Mark <milestone> complete`.

When you resume and the merge is done but the version is not set, run the whole suite on `<main>` first, and stop if it is red: resolving a conflict may have changed the code.

**4. Merged.** Check out `<main>`, and `publish merge <milestone-branch>`. If `<main>` had commits the milestone did not (`git merge-base --is-ancestor <main> <milestone-branch>` failed before the merge), run the whole suite again, and stop if it is red: leave the merge as it is, and name the commits `<main>` had that the milestone did not. A conflict is the user's to resolve: stop, name the files, and tell them to commit the merge on `<main>` and invoke `/release-check` again.

**5. Versioned.** Set the version file and the version line of `README.md` to `X.Y.Z`. Commit as `chore(version): Release X.Y.Z`.

**6. Tagged and pushed.** `publish tag vX.Y.Z --message "<milestone title>"` on that commit. Then `publish push-tag vX.Y.Z` and `publish push <main>`. If the tag exists on another commit, stop: a tag never moves. If a push fails, stop, and keep the branch.

**7. Cleaned up.** `git branch --unset-upstream <milestone-branch>` (not needed when the branch has no upstream), `git branch -d <milestone-branch>`, and `publish delete-remote <milestone-branch>`. Never `-D`.

**8.** `python .claude/workflow stage --to "Milestone"`

Report the version, the tests, and the tag. Next: the user writes the next milestone document, then `/add-milestone` in a new session. The version stays as it is until then.
