# 11. Settings in layers, and safety outside them

Status: accepted, 2026-12-24

## Context

The workflow fitted one person: the models, the number of reviewers, three rounds, and six waits for a usage limit were in the code. Someone with a small project, or without usage limits, wants other values, and two people on one project may differ.

## Decision

Values come from the defaults, then a preset, then the project's `workflow.json`, then a person's own file that git ignores. `settings` shows each value and where it came from. An unknown name or a wrong type is an error.

What makes the workflow safe is not a setting: the check before a commit, the protected tests, the guards, and the gates.

## Alternatives

- **Switches for the guards too,** for people who know what they do. A guard that can be turned off is turned off on the day it is needed.
- **Environment variables.** Quick, and invisible to everyone else on the project.

## Consequences

- Most people choose one of three words and nothing else.
- Every setting is a combination someone can run and nobody has tried. The list is kept short for that reason.
