---
name: setup-workflow
description: "Sets up this workflow in a project, or brings a project that has it up to date. Use when the user says set up, install, or update the workflow, or invokes /setup-workflow with a project's folder."
argument-hint: "<the project's folder>"
---

# setup-workflow

Put the workflow into the user's project. They may never have seen it: explain what matters in a sentence, and ask only what you cannot find out. `python workflow` in this repository is the command; every call gets `--root <project>`.

## 1. Look

If the user named no folder, ask for it. Then:

```
python workflow detect --root <project>
```

It gives the kind of project, a proposed `workflow.json`, and a list of what it is unsure about. If `set_up` is true, this is an update: go to step 4.

A project needs git with a first commit, and tests that can write a JUnit report. Nothing else is required: without a linter, leave `lint` empty, and without a remote the work stays on this computer. Say once what they miss, and go on. Without tests, say plainly that the workflow checks everything with them, and offer to add a first one with the usual tool for the language. Do that only after a yes.

## 2. Ask

Look at the project before you ask, and give every question a recommendation. Cover:

- **Each line under `unsure`.** Find the answer in the project when it is there: a script, a CI file, the README.
- **The commands.** "I found pytest and ruff. Shall I use these?" `{junit}` in the test command is where the report's path goes, `{files}` in a lint command the files. `prepare` installs what a new checkout needs, such as packages: it runs only in the clean copies the workflow tests. When a tool takes the path another way, propose a small script in the project that takes it. When commands are not enough, such as for a tool that writes files beside the sources, write the project its own adapter, as `docs/configuration.md` here describes.
- **The conventions.** Every build and review reads them, so they shape the code more than any other file. Ask whether the project has rules for its code and its tests, also when none were found: a wiki page, a contributing guide, a shared style guide. Propose one file with them. When there are none, a short one is started: show it, and ask what they want added.
- **The places and the names.** Look at where the project keeps documents, and at the names of its branches (`git branch -a`). The defaults are `docs/milestones`, `docs/features`, `docs/documentation`, `docs/decisions.md`, and `docs/system-map.md`, and branches such as `feature-01-login`. When the project does it another way, propose `documents` and `branches` for it. A folder that already holds other documents is not used for the workflow's.
- **Paths Claude must never change,** for `protected`: notes, licensed files, anything git does not hold.
- **How thorough,** as `settings.preset`:
  - `light`: one reviewer, no review of the documentation, no release check. For small projects.
  - `standard`: two reviewers for a first look, one for changes. Recommended.
  - `thorough`: three reviewers, and the largest model builds. Slow, and it uses a lot.
- **Usage limits,** as `settings.usage_limit.action`: `wait` until the limit resets and go on, or `stop` and tell them.

Everything else has a default. `docs/configuration.md` here lists it; mention that it exists.

## 3. Prepare

Write the agreed `workflow.json` to a temporary file outside the project.

## 4. Show, then install

```
python workflow install --root <project> --config <file>
```

This changes nothing: it lists what it would do. Say it in plain words, above all what is added to `.claude/settings.json`: Claude may work without asking for every edit, it asks before it changes its own rules or pushes, and hooks refuse what the workflow forbids. Wait for a yes, then run it again with `--apply`. For an update, leave `--config` out: `workflow.json` stays as it is.

If it refuses, explain why, and what to do about it. Never move or delete something of the user's to make room.

## 5. Prove it

```
python workflow doctor --root <project>
```

It runs the tests and the linter for real. Fix each problem with the user and run it again until it says Ready. A warning about old lint problems does not stop anything, but say that every file a task touches must be clean, so clearing them first saves trouble.

## 6. Hand over

Offer to commit what changed, as `chore(workflow): Set up the workflow`. Then tell them:

1. Open Claude Code in the project once, and accept that it is trusted. Until then its permissions do not apply.
2. Write the first milestone in `docs/milestones/milestone-01-<name>.md`. Offer to write it with them. It may have any form: what the milestone is for, and the version it leads to, such as 0.1.0.
3. `/add-milestone`, then a feature document in `docs/features/`, `/add-feature`, and `/plan-feature`.
4. `python .claude/workflow status` says at any time where things are and who is next.
