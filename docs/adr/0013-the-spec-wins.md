# 13. The spec wins, and few decisions are kept

Status: accepted, 2026-12-24

## Context

The feature document is written before planning, and planning changes it. Each change of mind had to become a permanent decision, because only a decision could tell a reviewer that the change was meant. The decisions grew with every feature, nobody took any out, and every step read all of them. Meanwhile the feature document still said the opposite.

## Decision

- **Answers live in the spec,** in a section called Picks, as they stand and not as they came about. A pick wins over the feature document, which is never edited after planning starts.
- **A decision is recorded only when someone who reads the documentation and the code, and nothing else, would undo it by mistake.** It is written once, after the user approves the spec.
- **A decision is known by its title.** Numbers had gaps, and an old mention could point at the wrong one after any tidying.
- **The release check prunes them** without asking: they are for agents, and git keeps what goes.
- Agents read the index, then search the file for the names their work touches.

## Alternatives

- **Correct the feature document.** One more text to keep true, for no reader.
- **Keep everything.** Safe, and it hides what matters.

## Consequences

- A feature document in the history can be wrong about what was built. The documentation is right.
- A decision can be missed when a search uses other words than its text. Reviewers search by every name that changed.
- "Why was it built this way" has no answer for what passed neither test.
