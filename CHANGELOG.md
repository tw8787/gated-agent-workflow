# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- `affected-tests` also names the other test files that use a helper or a shared value, directly or through other helpers. Before, it reported that no test uses a helper that only other files use.
- The reviewers of the build are told of a changed helper that other test files reach only through another helper.
- A commit says `Found by playing` only for a fault the user found, and no longer for one that a build run noted.

## [0.2.0] - 2026-12-26

### Added

- The full suite runs in a clean copy of the last commit before the build is reviewed. What fails only there becomes a fix task. `doctor` runs the same check.
- `command.prepare` in `workflow.json` holds the commands that make a new checkout ready, such as installing packages.
- The reviewers of the build are told of changed helpers that other test files use, replaced imports, and new files that tests share.
- `affected-tests <file> <name>` lists the tests that a change to a helper or a shared value of a test file affects. The skills use it to name these tests in a task.
- `report` summarizes a feature or a release check: the time worked, tokens, stops and their causes, findings, tests, and commits. `report --all` compares the finished features, by version of the workflow.
- `/user-review` records how many defects, gaps, and change requests the user found.
- The status shows the parts of reviews, the documentation, and the release check, the time each usually takes, every agent at work, and the time left of a release check.
- Work that ended without reporting it, for example after a restart, is shown as cut off, with the command that continues it.
- New events for test runs, commits, refused actions, and the looks of the release check. Finished runs report the memory of the computer and each kind of token.
- The event `task.refused` reports work that the check refused and another run repairs.
- `judged_by` in `workflow.json` lists further files that unattended runs cannot change because their work is judged by them.

### Changed

- **Breaking:** the status API has format 2. Fields that repeated each other are gone, each state has one name, and the schema describes the data of every event. The log of format 1 is not read. See [the documentation](docs/status-api.md).
- A task that fails the check is repaired by another run, up to three attempts in total, before the user is asked. Every attempt is checked in full. Changes to protected files or to the plan still block the task at once.
- A task is blocked when a test that passed before no longer runs, or when a decorator, a fixture, or a shared value of a protected test changes. The full suite runs once more at the start of a build.
- A task is blocked when its run changes the spec or the tasks, apart from noting a fault. The plan is put back.
- A review holds only for what it saw. When the spec or the code changes after it, the stage does not advance until the change is reviewed.
- Unattended runs cannot change the settings of common linters, formatters, and test tools. Changes to files that also hold other things, such as `pyproject.toml`, are named to the reviewers of the build.
- A test run in which every test is skipped is a failure.

## [0.1.0] - 2026-12-25

### Added

- Unattended pipeline that reviews the spec, writes and builds the tasks, and reviews the build and the documentation.
- Verification before every commit: protected files, protected tests, lint, and the full test suite.
- Guardrails that restrict skills and stage transitions to the rules in `rules.json`.
- Release check for faults between features.
- Setup for Python, JavaScript, TypeScript, and Go projects, and adapters for all others.
- Configurable models, reviews, folders, and branch names.
- Status API with versioned schemas, and an optional status window.

[Unreleased]: https://github.com/tw8787/gated-agent-workflow/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/tw8787/gated-agent-workflow/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/tw8787/gated-agent-workflow/releases/tag/v0.1.0
