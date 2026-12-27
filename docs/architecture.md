# Architecture

## State

`.workflow/state.json` contains the current stage. [`rules.json`](../workflow/rules.json) lists every permitted transition, who may make it, and the conditions that must hold on disk. It also defines the stages at which each skill may run. Anything not listed is rejected.

The stages are Milestone, Feature, Planning, Tasks, Build, User Review, Documentation, Close, and Feature Closed. The [workflow graph](../README.md#how-it-works) shows the paths between them. After a feature is closed, `/add-feature` starts the next one, and a release starts the next milestone.

## Pipeline

The command `run` performs the unattended work between two gates. It determines the next step from the files on disk, so it can be stopped at any time and resumed.

**Context engineering.** Each agent run is a new Claude Code process with an empty context. It receives only a prompt, a skill to follow, the tools it requires, and a turn limit. A task run reads its own section of the spec, not the whole project.

**Structured outputs.** Each run returns an object that must conform to a [JSON schema](../workflow/schemas/). No result is parsed from prose.

| Condition | Handling |
|---|---|
| The run is interrupted | It is restarted and informed that partial work may exist |
| A usage limit is reached | The pipeline waits for the reset, or stops, according to the settings |
| The turn limit is reached | The run is not restarted. The task is passed to the user |

## Task verification

A task run writes the tests, the code, and the documentation, and proposes commits. The pipeline then performs these checks in order and refuses the work at the first failure. Before them, it compares the spec and the tasks with their state before the run: a run may only note faults there, and any other change is undone and blocks the task.

1. The feature branch is checked out, and the run made no commits.
2. Files were changed, and none of them is protected.
3. No test was changed that the task does not list. Each test function, with its decorators and each helper and value it uses in its file, is compared with the committed version.
4. Lint and format checks pass.
5. The full test suite passes and contains at least one test. Every test that passed before the task still runs, unless the task lists it.
6. The proposed commits contain every changed file exactly once, have the required format, and separate documentation from code.

A refused task goes to another run together with the reason, and all checks are performed again. After three refused attempts the task is blocked and the user is asked. The checks do not change between attempts, and a run cannot extend the list of tests its task may change. The following block a task at once: a change to the spec, the tasks, or a protected file, commits made by the run, another branch, and a task with nothing to build. When a failing suite passes in the next attempt although no file changed, the pipeline records this for the user's review.

The pipeline makes the commits only after every check has passed. The project's own Git hooks run as usual. The reason for a blocked task is recorded in `.workflow/handoff-note.md`.

The fixes of a release check are an exception: the run commits them itself. They are covered by lint, the full suite, and the final checks, but not by the comparison of tests.

When every task is complete, the suite also runs in a clean copy of the last commit, which contains only what Git contains. A failure there becomes a fix task. If that does not resolve it, the user is asked.

## Reviews

The spec, the build, and the documentation are each reviewed in an evaluator-optimizer loop: independent agents evaluate the work, accepted findings are applied, and the changes are evaluated again.

1. **Reviewers** work independently from a checklist, without editing tools. The pipeline also compares the files before and after each run.
2. **Triage** follows when there are findings. A separate run verifies each finding and accepts it, rejects it with a reason, or refers it to the user. Accepted findings are applied to the spec or become new tasks.
3. **A further round** follows when a serious finding was accepted. It covers only what changed.

The check of a task compares one test file at a time. The reviewers of the build are therefore told of changes that can weaken an unchanged test from another file: a changed helper with the files that use it, directly or through other helpers, a replaced import, and a new file without tests. These changes are not blocked, because legitimate work makes them often.

A finished review records what it saw: the text of the spec, or the commit. When either changes afterwards, the stage does not advance until a recheck has covered the change. Fixes that the pipeline builds and checks itself, and recorded decisions, do not require one.

## Guardrails

| Guardrail | Function | Implementation |
|---|---|---|
| Rules | Restrict skills to their stages and transitions to their conditions | `core/rules.py`, `core/state.py` |
| Hooks | Reject changes to the workflow, the state, and protected paths, commits by runs that may not commit, and deletions that Git cannot reverse | `hooks/guardrails.py` |
| Permissions | Require confirmation before changes to the workflow settings, direct pushes and merges, and the acceptance of a feature | `templates/settings.json` |
| Verification | Compares the result of a run with its report | `pipeline/task_check.py` |
| Fingerprints | Detect changes to the workflow itself, which the project's Git repository cannot see | `core/files.py` |
| Publishing | Performs only the defined merges, tags, and pushes, and never forces them | `core/publish.py` |

The guardrails prevent mistakes. They are not a sandbox: hooks inspect the text of a command, and a script that conceals its effect is not detected.

## Files in a project

| Path | In Git | Contents |
|---|---|---|
| `workflow.json` | yes | The [configuration](configuration.md) |
| `docs/milestones/`, `docs/features/` | yes | Plans. A feature document is not changed after planning begins |
| `docs/documentation/`, `docs/system-map.md` | yes | The product as built, with one document for each system |
| `docs/decisions.md` | yes | Decisions that must not be reversed by mistake, with their reasons |
| `.workflow/spec.md`, `tasks.md`, `reviews/` | no | Working files of the open feature, deleted when it closes |
| `.workflow/logs/` | no | The event log and the current activity |
| `.workflow/settings.json` | no | The user's own settings |
| `.claude/workflow`, `.claude/skills/<name>` | no | Links to this repository |

## Code structure

| Folder | Contents |
|---|---|
| `workflow/core/` | State, rules, layout, tasks, settings, commits, and publishing |
| `workflow/pipeline/` | Building, reviewing, and the release check |
| `workflow/agents/` | Starting agents and reading their results. The only code specific to Claude Code |
| `workflow/adapters/` | The interface to a project's test and lint tools |
| `workflow/reporting/` | Events, status, and requests, which form the [status API](status-api.md) |
| `workflow/hooks/` | The guardrails |
| `workflow/setup/` | Detection, installation, and diagnosis |
| `skills/` | The instructions that agents follow |
| `templates/` | Initial files for a new project |
| `status-window/` | An optional program that displays the status. It uses only the status API |
| `examples/` | A completed feature |
| `tests/` | The automated tests |

## Terms

| Term | Definition |
|---|---|
| **Milestone** | A version of the product. It contains one or more features |
| **Feature** | One capability of the product, with one branch and one spec. It belongs to one milestone |
| **Spec** | The agreed description of what will be built. It exists while the feature is open |
| **Pick** | An answer the user gave during planning. Picks are recorded in the spec and take precedence over the feature document |
| **Decision** | A pick that could later be reversed by mistake. It is recorded permanently, with its reason |
| **Task** | A part of the spec that functions and can be tested on its own |
| **Acceptance criterion** | An observable condition that holds when a task is complete. Each becomes a test |
| **Gate** | A point that only a person can pass |
| **Run** | One agent process with an empty context and one assignment |
| **Finding** | A fault reported by a reviewer, with evidence. Its severity is `blocking` or `minor` |
| **Triage** | The run that accepts or rejects findings and applies the accepted ones |
| **Request** | An action the workflow requires from the user |
| **Handoff note** | The record of why a task stopped |
| **System** | A part of the product with its own rules and its own document |
