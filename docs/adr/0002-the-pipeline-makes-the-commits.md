# 2. The pipeline makes the commits, not the agent

Status: accepted, 2026-12-02

## Context

At first each run committed its own work and reported success. "Done" was then only the agent's word, and the commits were already in the history when a problem showed. The failure to fear is an agent that makes a test pass by weakening it.

## Decision

A run writes code, tests, documentation, and names the commits it wants. The pipeline then checks the result itself, in order: the branch, protected files, tests the task did not list, lint, the full suite, and whether those commits account for every changed file. Only then does it commit. The first failure blocks the task, with the reason written down for a person.

A task may change only the tests it lists. The pipeline compares every other test function with its last committed version, and any helper those tests call.

## Alternatives

- **Trust the run, review later.** Faster, but a weakened test looks like a green suite.
- **Have a second agent check it.** Useful for judgment, and the reviewers do that. For facts a script can establish, a script is faster and never persuaded.

## Consequences

- The history holds only work that passed.
- A task that needs a test nobody listed stops and waits, even when the change is right. That is friction, and it is deliberate.
- Comparing functions needs to know the language. Where it cannot, the whole test file is protected.
