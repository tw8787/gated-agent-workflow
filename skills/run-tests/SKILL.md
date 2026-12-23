---
name: run-tests
model: sonnet
description: "Runs the project's tests and reports the result: how many ran, which failed, and whether the run is valid. Use when implement-tasks dispatches it to see red after a failing test is written, to see green after code is written, or to run the full suite before a commit; or when finish-feature or release-milestone checks a merge. Not for writing tests, writing code, or judging playtest feel."
user-invocable: false
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(python scripts/run_tests.py*)
  - Bash(git status *)
  - Bash(git branch *)
---

# run-tests

## Trigger

A task run dispatches this skill whenever it needs a test run. `finish-feature` and `release-milestone` dispatch it for the full suite around a merge. Nothing else does, and the user never invokes it directly.

## Objective

Run the tests the context asks for and report the result. Nothing else.

## Process

### 1. Guard — run first

Read `.workflow/state.md` and run `git branch --show-current`. The state hook (`.claude/hooks/enforce-state.py`) already refused this skill at a node the rules do not allow. Stop and report it if the dispatch matches none of these:

| Dispatched by | Branch | Runs allowed |
|---|---|---|
| implement-tasks (a task run, or a critic fix task) | the feature branch | full suite, the task's test files, or one test |
| finish-feature (merge check) | the feature branch before the merge; the milestone branch after a merge that was not a fast-forward, or on a resume after a resolved conflict | full suite only |
| release-milestone (merge check) | the milestone branch before the merge; `main` after a merge that was not a fast-forward, or on a resume after the merge | full suite only |

The feature branch is named after the feature file in `.workflow/state.md`, the milestone branch after the milestone file.

### 2. Run

From the project root:

```bash
python scripts/run_tests.py                     # the full suite
python scripts/run_tests.py <file> [<file> ...]  # only these test files
python scripts/run_tests.py --name <test>        # only this test
```

The script knows how this project runs its tests (`workflow.json`, through its adapter). Never call the test tool directly, and never work around a setup failure.

### 3. Read the result

The last line is `TESTS_RESULT: <green | red | setup-failure> tests=<n>`; the failed tests are named above it, and the whole output is in `artifacts/tests.log`.

- **setup-failure** is not a pass and not red: no test ran. A test file that does not parse can be skipped silently, so read the log for the reason. Stop and report it.
- **Check the count.** A targeted run that reports the full suite's count did not run what was asked. A count lower than the tests in the file means some were skipped.

### 4. Report

Report the result to the dispatching skill, then stop. Do not fix the code or the test. Do not commit.

| Expected | Got | Meaning |
|---|---|---|
| red | red | The test fails the way expected, or it fails for another reason: say which. |
| red | green | The test proves nothing, or the code already exists. |
| green | green | The code passes. |
| green | red | The code does not pass yet. Name the failures. |

## Output

```
Tests run: <count> (<passed> passed, <failed> failed)
Expected: <red | green | not stated>
Result: <matches expected | does not match expected | setup failure>
Failed tests: <names, or none>
```
