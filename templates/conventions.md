# Coding conventions

How code is written here. Every build and every review reads this file, so keep it short and only hold rules that matter to you. What the linter checks does not need a line.

## Code

- A function does one thing, and its name says what.
- Handle the failure where it can be handled. Never hide one.
- A comment says why, not what. Where a rule comes from a decision, end it with `(decided)`.
- A number a person may want to tune is a named constant, in one place.

## Tests

- One behavior per test, named `test_<behavior>_<condition>`.
- Arrange, act, assert, with a blank line between them.
- No test depends on another, on the network, or on the time of day.

## Before a task is done

- [ ] No dead code, no debug output, no commented-out lines.
- [ ] Every new branch has a test that fails without it.
- [ ] Names match the ones the documentation uses.
