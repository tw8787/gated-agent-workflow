# Contributing to the workflow

Projects link to `workflow/` and `skills/` in this repository. A change to `main` therefore takes effect in every linked project at once.

## Commands

```
git config core.hooksPath .githooks    # once per clone: enables the commit checks
python tests/run_all.py                # all tests, without dependencies
python tests/test_scenarios.py <name>  # one pipeline scenario
ruff check . && ruff format .          # version pinned in .github/workflows/test.yml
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

Commits follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `<type>(<scope>): <Summary>`, with the summary in the imperative and at most 72 characters in the subject. The types are `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `ci`, and `chore`. A breaking change is marked with `!`. The body explains the reason, not the diff.

## Releases

Versions follow [Semantic Versioning](https://semver.org/). Before 1.0.0, a breaking change increments the minor version.

Only the maintainer decides on a release. Pushing a tag requires explicit approval.

1. In a pull request, set `VERSION` in `workflow/__init__.py`, and move the `[Unreleased]` entries to a section with the version and date. Commit as `chore(release): Release X.Y.Z`.
2. After the merge, create the annotated tag `vX.Y.Z` on `main` and push it. The checks confirm that tag, version, and changelog agree.

Published tags are never moved. A faulty release is corrected by a new patch version.
