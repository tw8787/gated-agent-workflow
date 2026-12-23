---
name: test-godot
model: sonnet
description: "Runs the GUT test suite headless in Godot and reports the result — which tests ran, which passed or failed, and whether the run is valid. Use when implement-cards dispatches it to check a test run: to see red after a failing test is written, to see green after code is written, or to run the full suite before a commit. Not for writing tests, writing game code, or judging playtest feel."
user-invocable: false
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(tools/godot/Godot_console.exe *)
  - Bash(git status *)
  - Bash(git branch *)
---

# test-godot

## Trigger

The `implement-cards` card runs dispatch this skill whenever a test run is needed: to see red after a failing test is written, to see green after code is written, or to run the full suite before a commit. Two other skills dispatch it, for full-suite runs around a merge, and nothing else: `finish-scope` (before the scope merges into the milestone branch, and again after the merge if it was not a fast-forward) and `release-milestone` (before the milestone merges into `main`, and again after the merge if it was not a fast-forward). Only these three dispatch it. Claude never invokes it on its own. The user never invokes it directly.

## Objective

Run the GUT test suite headless in Godot and report the result: which tests ran, which passed or failed, and whether the run is valid. Nothing else.

## Context

The run to make is in the session context: which tests to run (the card's test files, one test, or the full suite) and what result is expected (red or green). This skill reads the context, not a separate handoff. Read these files before running:

1. `.gutconfig.json` — the GUT configuration (test directories, JUnit XML output). If it is missing, the setup is wrong.
2. The test file(s) to run, in `res://tests/` — confirm they exist and extend `GutTest`.
3. `.state.md` — the current node, scope, and milestone. This skill runs inside a card run (dispatched by implement-cards), or under the merge-check exception below. The state hook (`.claude/hooks/enforce-state.py`) refuses this skill, before it starts, at any node `.claude/workflow/state-rules.json` does not allow for it.

## Process

### 1. Guard — run first, before running tests

Verify the context, then stop and report if any of these is true:

- `.state.md` is missing.
- The Current node and branch do not match one of these three dispatch cases. Card runs are the general case; the other two are a narrow merge-check exception — full suite only, expected green, no single file or single test:

  | Dispatched by | Current node | Branch | Runs allowed |
  |---|---|---|---|
  | implement-cards (a card run, or a critic fix card) | any node the state rules allow a card run (the hook checks it) | the scope branch | full suite, the card's test files, or one test |
  | finish-scope (merge check) | `Delete PRD + Kanban` | the scope branch before the merge; the milestone branch after a merge that was not a fast-forward, or on a resume after a resolved merge conflict | full suite only |
  | release-milestone (merge check) | `Implementation Done` | the milestone branch before the merge; `main` after a merge that was not a fast-forward, or on a resume after the merge | full suite only |

  Derive the branches from `.state.md`: the scope branch is named after the scope file, the milestone branch after the milestone file. Any other combination: stop and report it.
- GUT is not installed (`addons/gut/` is missing) or not enabled. The test setup is wrong. Stop and report it.
- `.gutconfig.json` is missing, or the test directory is not configured as `res://tests/`. The test setup is wrong. Stop and report it.
- The test file(s) to run do not exist. Stop and report it.
- The Godot executable is not found at `tools/godot/Godot_console.exe` (repo-relative, from the project root). Stop and report it. Do not guess another path.

### 2. Run the tests

Ensure `artifacts/` exists before the run, or the JUnit export fails: `New-Item -ItemType Directory -Path artifacts -Force` (no-op if it already exists).

Run headless from the project root, with the Godot executable at `tools/godot/Godot_console.exe`. Always use `-gexit`, so Godot exits after the run. Add `--path <project dir>` if not run from the project root.

- Full suite:
  `tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gdir=res://tests -gexit`
- Test files (one, or several comma-separated in one `-gtest=`):
  `tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gconfig= -gtest=res://tests/<path>/test_<script>.gd -gjunit_xml_file=artifacts/gut-junit.xml -gexit`
- One test:
  `tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gconfig= -gdir=res://tests -ginclude_subdirs -gunit_test_name=test_<behavior>_<condition> -gjunit_xml_file=artifacts/gut-junit.xml -gexit`

Every run passes `--fixed-fps 60`. It gives every frame exactly 1/60 s of engine time and stops the engine waiting on the real clock between frames, so frame-based tests run as fast as the machine allows (the full suite takes seconds, not minutes). The game never depends on the frame rate, so the results match a real-time run. Never add `-d`: debug mode stops the run at the first script error and waits for a debugger that never attaches.

The frame-rate check, run only by the release check's script, runs the full suite twice more with `--fixed-fps 30` and `--fixed-fps 144` in place of `--fixed-fps 60`. A test that passes at 60 and fails at another rate has found a real defect, in the game or in the test: report it, never mask it.

A targeted run (files or one test) must pass `-gconfig=`. Without it GUT also loads the `dirs` in `.gutconfig.json` and runs the full suite: a "one file" run then reports every test and takes as long as the full suite. `-gconfig=` skips the config file, so the JUnit path is passed with `-gjunit_xml_file`. Check that the test count matches the targeted tests: a full-suite count on a targeted run means `-gconfig=` was left out.

Option values use `option=value` (no spaces around `=`). A space instead of `=` after, for example, `-gselect` produces `ERROR: No loader found for resource` errors.

### 3. Parse the result

Read the JUnit XML (`artifacts/gut-junit.xml`) — the source of truth for pass/fail. A Godot crash mid-run can give exit 0 in some configurations, so do not trust the exit code alone. Exit 0 means all pass and exit 1 means any fail, but the JUnit XML decides.

Count the tests run. If zero tests ran, the run is a SETUP FAILURE, not a pass. Stop and report it. A run that reports zero tests means the test directory is misconfigured, the plugin is not enabled, or a test file has a parse error and was silently skipped (GUT 9.7.x silently skips test files with parse errors). Do not proceed to write code.

List which tests passed and which failed. GUT 9.7+ omits the "Failing Tests" line from its summary output when all tests pass — a missing line means zero failures, not a broken run.

### 4. Report the result

Report the result to the dispatching skill, then stop. Do not fix the code or the test. Do not commit.

If the context states an expected outcome (red or green), compare the result against it and report whether it matches:

- Expected red, got red: the failing test fails the way expected. The test is ready for code.
- Expected red, got green: the test is wrong, or the code already exists. Report it.
- Expected green, got green: the code passes. Proceed.
- Expected green, got red: the code does not pass yet. Report the failures.

If no expected outcome is in context, report the raw result (test count, pass count, fail count, which tests failed).

## Rules

- Run tests headless. Always use `-gexit`, so Godot exits after the run.
- The JUnit XML is the source of truth for pass/fail, not the exit code alone. A crash can give exit 0.
- A run that reports zero tests is a setup failure, not a pass. Stop and report it. Check the test count, not just the pass/fail color.
- This skill runs tests. It does not write tests, write game code, or fix failures. It reports the result; the dispatching skill decides what to do.
- This skill is self-contained. It inlines the rules it needs and references only `.gutconfig.json`, `res://tests/`, `addons/gut/`, and `.state.md`.
- If a step fails, stop and report it, and wait for the dispatching skill to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Tests run: <count> (<passed> passed, <failed> failed)
Expected: <red | green | not stated>
Result: <matches expected | does not match expected | setup failure>
Failed tests: <names, or none>
```

## Edges

| Scenario | Action |
| --- | --- |
| `.state.md` missing | Stop, report it |
| Current node and branch match none of the three dispatch cases | Stop. Report the node, the branch, and the dispatcher |
| Merge-check dispatch (finish-scope or release-milestone) asks for one file or one test | Stop. The merge-check exception runs the full suite only |
| GUT not installed or not enabled | Stop. The test setup is wrong — report it |
| `.gutconfig.json` missing, or test directory misconfigured | Stop. The test setup is wrong — report it |
| Test file to run does not exist | Stop, report it |
| Godot executable not found at `tools/godot/Godot_console.exe` | Stop, report it. Do not guess another path |
| Zero tests ran | Stop. Setup failure, not a pass — report it |
| Expected red, got green | Report it. The test is wrong, or the code already exists |
| Expected green, got red | Report the failures. The code does not pass yet |
| Godot crash mid-run | Parse the JUnit XML (source of truth). Do not trust the exit code alone |
| GUT summary has no "Failing Tests" line | Zero failures, not a broken run |

## Template

```bash
# Full suite (from the project root):
tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gdir=res://tests -gexit
# Test files only (one, or several comma-separated); -gconfig= is required:
tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gconfig= -gtest=res://tests/<path>/test_<script>.gd -gjunit_xml_file=artifacts/gut-junit.xml -gexit
# One test only; -gconfig= is required:
tools/godot/Godot_console.exe --headless --fixed-fps 60 -s addons/gut/gut_cmdln.gd -gconfig= -gdir=res://tests -ginclude_subdirs -gunit_test_name=test_<behavior>_<condition> -gjunit_xml_file=artifacts/gut-junit.xml -gexit
# Add --path <project dir> if not run from the project root.
```
