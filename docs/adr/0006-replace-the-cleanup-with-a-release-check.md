# 6. Replace the milestone cleanup with a release check

Status: accepted, 2026-12-18

## Context

Before a release, a cleanup went over every system four times: code, documentation, tests, and whether they agreed. It was thorough. It took 176 runs, against 64 to build the tasks of the feature that followed. It used up a week of usage limits and found one bug a player could hit.

## Decision

The release check looks only where problems between features hide: duplication, documents that contradict each other, and bugs in the riskiest systems. It breaks the code on purpose, in a clone, to prove the tests notice. A finding must name the harm it does, or it is dropped. Then scripts run lint, the suite in several ways, and the suite in a clean clone. The user gives one yes.

## Alternatives

- **Keep the cleanup and make it smaller.** Its size came from looking everywhere, which was its whole idea.
- **Drop it.** Each feature is already checked, but nothing else looks *across* features.

## Consequences

- Small untidiness that harms nobody stays in the code.
- "Which systems are riskiest" is a judgment, and a bug in a system judged safe will be missed.
