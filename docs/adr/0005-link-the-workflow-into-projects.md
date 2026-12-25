# 5. Link the workflow into projects

Status: accepted, 2026-12-23

## Context

The workflow lived inside the repository of the project it was built for. Improving it meant a commit on `main`, a merge into the milestone branch, and another into the feature branch: 30 merges of the first kind and 20 of the second.

## Decision

The workflow is its own repository. Its folders are linked into a project, which ignores them. One checkout serves every branch, and an edit is live at once.

git cannot see a change made through a link, so two guards make up for it. The hooks treat this repository's real path as the project's own protected folders. The runner hashes the workflow's files before and after every unattended run, and a run during which any changed is not accepted.

## Alternatives

- **A Claude Code plugin.** The best way to install someone else's skills. But a plugin's skills are renamed `/plugin:skill`, which the state hook lets through, and this is a system with hooks, rules, and scripts, not a set of separate skills.
- **A git submodule.** Pins a version, and brings the merging back as pointer updates on every branch.
- **Copies with a sync script.** No links, but edits are made in a copy and lost.

## Consequences

- A project's commit does not say which version of the workflow built it. Tagging this repository at each milestone narrows that down.
- Editing the workflow by hand while it is running stops the current task.
- Checking out an old branch that still holds the folders writes its files through the links into this repository. That happened in the first trial move. The installation now refuses while any local branch still tracks them, but it cannot check old tags.
