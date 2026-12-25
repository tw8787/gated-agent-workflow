# Usage

Skills, such as `/plan-feature`, are entered in Claude Code. Commands, such as `status`, are entered in a terminal in the project folder, in the form `python .claude/workflow <command>`. The option `--help` lists all of them.

The paths and branch names on this page are the defaults. A project can [change them](configuration.md#folders-and-names).

## Milestones

A milestone is a version of the product, consisting of several features. Its document is written by the user in `docs/milestones/milestone-01-<name>.md`:

```markdown
# Milestone 01: <name>

Last modified: 2026-01-01
Status: In progress
Version: 0.1.0

## Goal
...
```

`/add-milestone` creates the branch, commits the document, sets the development version, and pushes the branch.

## Features

A feature is one capability of the product. Its document is written by the user in `docs/features/feature-01-<name>.md`:

```markdown
# Feature 01: <name>

Last modified: 2026-01-01
Purpose: <what a user can do when it is complete>

## Scope in
...
```

The document states what is wanted and what complete means. Undecided points can be left open, because planning resolves them. `/add-feature` creates the branch. After this step the document is not edited: the spec replaces it.

### Planning

`/plan-feature` asks about everything that affects the build and is not yet decided, with a recommendation for each question. It then writes the spec to `.workflow/spec.md` and starts its review. When the review is complete, the spec is presented for approval together with any questions the reviewers could not resolve.

### Building

After approval, the pipeline writes the tasks, builds them, and reviews the result. On Windows a status window shows the progress. A notification appears when input is required.

The session that started the pipeline must remain open. Closing it stops the work, which continues from the same point when it is started again.

### Review and acceptance

`/user-review` accepts feedback in any form and classifies each point:

| Type | Meaning | Handling |
|---|---|---|
| Defect | The result contradicts something already decided | Corrected, with a test that prevents its return |
| Gap | A case that was not decided | Decided, then built |
| Change request | The result is as decided, and a different one is now wanted | Small changes return to the build, larger ones to the spec |

Accepting the feature starts the verification and review of its documentation. `/close-feature` then merges the feature and deletes its working files.

## Releases

`/release-check` examines the milestone as a whole. It looks for duplicated rules, contradictory documents, and faults between features, and it breaks the code deliberately, in a copy, to confirm that the tests detect it. After the user's confirmation, the milestone is merged into the main branch, tagged, and pushed.

## Inspecting the work

| Command | Shows |
|---|---|
| `status` | The current stage, the work in progress, and the next action |
| `reviews build` | The findings of a review and the decision on each. Also `spec` and `documentation` |
| `events --type run.finished` | Every agent run, with its result, duration, and token count |
| `settings` | Every setting in force and its source |
| `doctor` | Whether the installation is complete and the tests and linter run |

The complete output of each test run is stored in `artifacts/`.

## Troubleshooting

`status` and `doctor` identify most problems.

| Symptom | Resolution |
|---|---|
| A task is blocked | Read `.workflow/handoff-note.md`, then run `/build-tasks` with a direction. "Retry as is" is appropriate when nothing in the task was at fault |
| "the run changed tests the task does not list" | Inspect the change. If it is correct, state in `/build-tasks` that the task may change that test |
| "used all its turns" | The task is too large or unclear. State how to divide it, or supply what is missing |
| A usage limit is reached | The pipeline waits and continues. To stop instead, set `usage_limit.action` to `stop` |
| The session was closed or the computer restarted | Run the skill of the current stage again. Partial work is kept |
| "Unattended work is already running here" | A pipeline is active. After a crash the lock is released automatically |
| "Workflow files changed" | The workflow repository was edited during a run. If the edit was intended, retry the task |
| A skill "cannot run at the stage …" | A step would be skipped. `status` names the next one |
| The stage must be changed manually | `stage --to "<stage>" --manual`, which requires confirmation |
| The state is missing or incorrect | The same command, with `--feature <file> --milestone <file>` |
| Runs lack permissions | Open Claude Code in the project once and accept the trust prompt |
| A test passes alone and fails in the pipeline | The pipeline runs the full suite. See `artifacts/task-suite.log` |
| A hook rejects an intended action | Perform the action outside Claude Code. The message states the reason |

## Updating and removing

After updating the workflow repository, run `python workflow install --root <project>` in it to list the required changes, and again with `--apply` to make them. `--remove` deletes the links from the project. The project's own files are not changed.
