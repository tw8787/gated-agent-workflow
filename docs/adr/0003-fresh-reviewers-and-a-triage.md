# 3. Reviewers get a fresh context, and a triage

Status: accepted, 2026-12-02

## Context

Asked to review its own work, a model mostly defends it: the reasoning that produced a mistake is still in its context. Asked to find problems, it finds some whether or not they exist.

## Decision

Several reviewers check the same work in parallel, each in a fresh context, against a written checklist. Each finding needs evidence, and "no findings" is a valid answer. A separate fresh run then triages: it accepts a finding, rejects it with a reason, or holds it for the user. A rejected finding is not raised again without new evidence. A later round checks only what changed. There are at most three rounds.

## Alternatives

- **One reviewer.** Faster, but misses vary between runs, and two catch more than one.
- **Apply every finding.** Endless churn: each round invents something new to fix.
- **Send every finding to the user.** Then the person does the filtering the workflow is for.

## Consequences

- Checking takes nearly as many runs as building: 56 reviewer and triage runs beside 64 task runs in the period measured, on a larger model.
- The limit of three rounds means a feature can reach review with a known problem. It is listed when it does.
- A triage can wrongly reject a real finding. Rejections keep their reasons, so a person can overrule one.
