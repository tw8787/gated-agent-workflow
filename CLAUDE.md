# Working on this repository

This repository contains the workflow itself. Projects link to `workflow/` and `skills/`, so a change on `main` takes effect in them immediately. [Architecture](docs/architecture.md) describes the code.

## Changing it

- Work on the branch `develop` or on a branch of its own, never directly on `main`.
- Never merge into `main` while a project that links to it is running unattended work. The run would be rejected.
- This repository is not developed with its own workflow: a run is rejected when workflow files change while it works.
- Add or adjust a test for every change of behavior. `tests/scenarios.py` describes situations, and `tests/expected/` holds the required result of each.
- A change to the wording of a skill can change the quality of the results. Try it on a real feature before a release.
- Name no language, tool, or project in `workflow/` and `skills/`, except where setup detects them. What is specific to a project belongs in its adapter and its conventions.
- Keep the documentation current in the same change, and write it in a neutral, professional tone.
- Commit messages have the form `<type>(<part>): <summary>`, with feat, fix, test, docs, refactor, or chore.

## Checking it

```
python tests/run_all.py
ruff check .
ruff format --check .
```

The tests need only Python. [Ruff](https://docs.astral.sh/ruff/) lints and formats the code. GitHub runs all of this on Windows, macOS, and Linux for every push to `main`.

## Releasing it

Versions follow [Semantic Versioning](https://semver.org/). The version is in `workflow/__init__.py`.

| Change | Version |
|---|---|
| A correction that requires nothing from users | Patch: 0.1.0 to 0.1.1 |
| A new skill, setting, or ability | Minor: 0.1.1 to 0.2.0 |
| A change that requires action from users: a renamed skill or command, a changed `workflow.json`, or a removed field of the status API | Minor before 1.0.0, major afterwards |

Every change that users notice gets a line under Unreleased in `CHANGELOG.md`, and one that requires action says what to do.

A release is made when the maintainer decides so, and after the changes have been used in a real project:

1. On `develop`, set the version, and give the Unreleased section its number and date. Commit as `chore(release): Release X.Y.Z`.
2. Merge into `main` and push, after the maintainer's approval.
3. When the checks on GitHub have passed, create the annotated tag `vX.Y.Z` on that commit and push it. A tag is never moved.
