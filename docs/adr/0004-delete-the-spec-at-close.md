# 4. Delete the spec when a feature closes

Status: accepted, 2026-11-09

## Context

A spec describes an intention. Once the feature is built, the code and its documentation describe what exists, and they keep changing. A spec left beside them turns into a second, wrong description, and an agent that finds it will believe it.

## Decision

The spec, the tasks, and the critics' files live in `.workflow/`, which git ignores, and are deleted when the feature closes. What lasts is the feature document, the decisions, the documentation, and the tests. No lasting document may link to the spec.

## Alternatives

- **Keep every spec in the repository**, as several spec-driven tools do. It gives a full record of intent, and leaves stale text for agents to read.
- **Commit the spec on the feature branch and delete it at close.** It would stay in the history without lying around in the tree. This may be better than what is done now.

## Consequences

- An agent never finds a stale spec.
- There is no record of the spec afterwards. "Why was it built this way" is answered only as far as the decisions log goes.
