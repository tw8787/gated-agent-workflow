# 12. One package, one command, and one link for each skill

Status: accepted, 2026-12-24. Refines [record 5](0005-link-the-workflow-into-projects.md).

## Context

A project got four links: its whole skills folder, its hooks, the rules, and a `scripts` folder at its top level. A project with skills or scripts of its own could not use the workflow at all. Twenty scripts lay side by side, and nothing said which were meant to be run.

## Decision

The code is one package behind one command, `python .claude/workflow <command>`. A project links that folder, and each skill by itself, beside its own. An installer makes the links, adds to the project's Claude settings without taking anything away, and says what it would do before it does it. Running it again is the update.

The hooks are one process with one module of guards, instead of three processes for each tool call. A guard that crashes refuses.

## Alternatives

- **A Claude Code plugin.** Still the best way to hand out separate skills. This is hooks, rules, and a pipeline that must agree on one version, and it needs the skills' plain names.
- **A package on PyPI.** The skills and the code would be installed in two places, and could differ.

## Consequences

- A new or renamed skill needs `install` to be run again. `doctor` says so.
- The settings are copied into the project, not linked, so an improvement there also needs `install`.
- A project's own skill cannot have the name of one of these.
