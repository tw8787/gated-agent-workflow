# Contributing to the workflow

Projects link to `workflow/` and `skills/` in this repository. A change to `main` therefore takes effect in every linked project at once.

## Commands

```
git config core.hooksPath .githooks    # once per clone: enables the commit checks
python tests/run_all.py                # all tests, without dependencies
python tests/test_scenarios.py <name>  # one pipeline scenario
ruff check . && ruff format .          # version pinned in .github/workflows/ci.yml
```

## Constraints

- The workflow does not manage its own development. A run is rejected when workflow files change while it is active, for the same reason `main` must not be updated during unattended work in a linked project.
- `workflow/` and `skills/` name no language, tool, or project, except in `workflow/setup/detect.py`. Project specifics belong in the project's adapter and conventions.
- The wording of a skill affects the quality of the generated code. Verify a change to it on a real feature, not only with the tests, which use a substitute for Claude.
- `tests/test_rules.py` repeats the transition table of `workflow/rules.json` deliberately. Change both.
- `workflow.json`, the status API, and the names of commands and skills are public interfaces.

## Changes

1. Branch from `main`. Direct commits to `main` are rejected.
2. Include tests, documentation, and an entry under `[Unreleased]` in `CHANGELOG.md` for anything a user would notice.
3. Open a pull request. It is merged when all checks pass.

Commits follow the rules the workflow applies to every project, which are defined once, in `workflow/core/commit.py`. The Git hook applies the same code:

- The subject has the form `<type>(<part>): <Summary>`, with `feat`, `fix`, `test`, `docs`, `refactor`, or `chore`. `!` before the colon marks a breaking change.
- Files in `docs/` are committed separately from code. One commit contains one logical change.
- The body explains the reason in a sentence or two, wrapped at 72 characters.

## Measuring

Judge a change to the workflow by `python .claude/workflow report --all` in a project that uses it, before and after. [The status API](docs/status-api.md#report) describes the numbers, and the README takes its own from there.

To analyze a milestone, run it in the project, then `report <feature> --json` for each feature and `report --release-check --json`.

1. Look for causes that repeat: the same `code` in stops and refusals, the same step cut off, findings of one `category`, and findings only one reviewer made. A cause seen once is a hint.
2. Separate what the user had to decide (`needs_input`) from stops that an agent could have resolved.
3. Ask the user what annoyed them and what they had to decide. The log does not hold it.
4. Propose few changes, each with its evidence, and none that weakens a check.

## Releases

Versions follow [Semantic Versioning](https://semver.org/). Before 1.0.0, a breaking change increments the minor version.

Only the maintainer decides on a release. Pushing a tag requires explicit approval.

1. In a pull request, set `VERSION` in `workflow/__init__.py`, and move the `[Unreleased]` entries to a section with the version and date. Commit as `chore(release): Release X.Y.Z`.
2. After the merge, create the annotated tag `vX.Y.Z` on `main` and push it. The checks confirm that tag, version, and changelog agree.

Published tags are never moved. A faulty release is corrected by a new patch version.
