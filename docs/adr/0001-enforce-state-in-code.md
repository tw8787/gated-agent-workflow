# 1. Enforce the workflow state in code

Status: accepted, 2026-12-23

## Context

Each skill makes sense only at certain steps: closing a feature before its review would merge unreviewed work. Every skill used to carry that rule in its own text. A rule in a prompt holds only as long as the model follows it, and 19 copies drift apart.

## Decision

`workflow/state-rules.json` is the only list of where each skill and loop may run, which moves between steps are allowed, and what must be true on disk first. A hook checks it before a skill starts. The scripts check it before they move the state. Anything the file does not list is refused, including a skill with no entry and a rule the code does not know.

## Alternatives

- **Keep the rules in the skills.** Simpler, but nothing enforces them.
- **Let scripts drive everything.** Stronger, but a person needs to enter at any step, and to resume after a shutdown.

## Consequences

- No skill's wording can widen what it may do.
- A new skill does nothing until it has an entry, which is easy to forget and obvious when it happens.
- The tests spell the whole table out again by hand, so a rule never changes by accident. Every change is made twice.
- It covers this workflow's skills only. A plugin's skills pass through.
