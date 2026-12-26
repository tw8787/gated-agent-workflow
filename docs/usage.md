# Usage

Skills, such as `/plan-feature`, are entered in Claude Code. Commands, such as `status`, are entered in a terminal in the project folder, in the form `python .claude/workflow <command>`. The option `--help` lists all of them.

The paths and branch names on this page are the defaults. A project can [change them](configuration.md#folders-and-names).

If the project has a remote repository, branches and releases are pushed to the remote named `origin`, which is the default name in Git. Without one, all work stays on the local computer.

## Milestones and features

A **milestone** is a version of the product. A **feature** is one capability of the product. Each milestone contains one or more features, and each feature belongs to exactly one milestone. Features are built one at a time and merged into the milestone, which is released when all of them are complete.

For example, an online shop could plan version 0.2.0 as one milestone with three features:

```mermaid
flowchart LR
    M["Milestone: Online ordering (0.2.0)"] --> F1["Feature: Shopping cart"]
    M --> F2["Feature: Checkout"]
    M --> F3["Feature: Order history"]
```

The user writes one document for each milestone and each feature. In this example the files are:

```
docs/
  milestones/
    milestone-02-online-ordering.md
  features/
    feature-04-shopping-cart.md
    feature-05-checkout.md
    feature-06-order-history.md
```

By default, a file name consists of the type, a number, and a short name chosen by the user. Projects with another convention, such as `checkout.md` or `PROJ-123-checkout.md`, can [configure it](configuration.md#folders-and-names).

### Milestone document

The document can have any form. It should state the purpose of the milestone. If it does not contain a version number, `/add-milestone` proposes one.

One possible form, `milestone-02-online-ordering.md`:

```markdown
# Online ordering

Last modified: 2026-01-15
Status: In progress
Version: 0.2.0

## Goal

Customers can order products online without contacting the shop.

## Features

- Shopping cart
- Checkout
- Order history
```

`/add-milestone` creates the branch, commits the document, sets the development version, and pushes the branch.

Every feature is merged into a milestone. A project that does not plan versions can use a single milestone and keep it open. A release is not required.

### Feature document

The document can have any form, such as a user story, a ticket, or a few notes. It should state what a user can do when the feature is complete. Undecided points can be left open, because planning resolves them. `/add-feature` can also write the document from a description given in Claude Code.

One possible form, `feature-04-shopping-cart.md`:

```markdown
# Shopping cart

Last modified: 2026-01-16
Purpose: A customer can collect products before ordering them.

## Scope in

- Products can be added, removed, and changed in quantity.
- The cart shows the total price.

## Scope out

- Discount codes.

## Open

- How long is a cart kept when the customer leaves?

## Done

- A cart with two products shows the correct total.
```

`/add-feature` creates the branch from the milestone branch. After this step the document is not edited: the spec replaces it.

## Building a feature

### Planning

`/plan-feature` asks about everything that affects the build and is not yet decided, with a recommendation for each question. It then writes the spec to `.workflow/spec.md` and starts its review. When the review is complete, the spec is presented for approval together with any questions the reviewers could not resolve.

### Building

After approval, the pipeline writes the tasks, builds them, and reviews the result. On Windows a [status window](../status-window/) shows the progress. It can be disabled with the setting `status_window`. A notification appears when input is required.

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
| "the run changed tests the task does not list" | Three attempts did not succeed without this change. Inspect it. If it is correct, state in `/build-tasks` that the task may change that test |
| "tests that passed before no longer run" | A setting or a shared file switches the named tests off. If they are meant to go, state in `/build-tasks` that the task may remove them |
| "the run changed the plan" | The spec and the tasks were restored, and the version of the run is in `.workflow/changed-plan/`. State in `/build-tasks` what the plan should say, or retry as is |
| "changed after the review" | Undo the change, or commit it, run `reviews <kind> recheck`, and start the pipeline again. Only the change is reviewed |
| "No test could run in a clean copy" | The project needs a step such as installing packages first. Give it under [`prepare`](configuration.md#test-and-lint-commands) |
| "used all its turns" | The task is too large or unclear. State how to divide it, or supply what is missing |
| A usage limit is reached | The pipeline waits and continues. To stop instead, set `usage_limit.action` to `stop` |
| The session was closed, the computer restarted, or `status` says "cut off" | `status` names the command that continues the work. Partial work is kept |
| Work continues on another computer | Clone the project and this repository, and run `/setup-workflow`. Then copy the folder `.workflow/` of the project, which is not in Git: it holds the current stage, the open feature, and the log that `report` reads |
| "Unattended work is already running here" | A pipeline is active. After a crash the lock is released automatically |
| "Workflow files changed" | The workflow repository was edited during a run. If the edit was intended, retry the task |
| A skill "cannot run at the stage …" | A step would be skipped. `status` names the next one |
| The stage must be changed manually | `stage --to "<stage>" --manual`, which requires confirmation |
| The state is missing or incorrect | The same command, with `--feature <file> --milestone <file>` |
| Runs lack permissions | Open Claude Code in the project once and accept the trust prompt |
| A test passes alone and fails in the pipeline | The pipeline runs the full suite. See `artifacts/task-suite.log` |
| A hook rejects an intended action | Perform the action outside Claude Code. The message states the reason |

## Updating and removing

`doctor` shows the installed version, and the [changelog](../CHANGELOG.md) lists what changed in each. The workflow must not be updated while unattended work is running.

After updating the workflow repository, run `python workflow install --root <project>` in it to list the required changes, and again with `--apply` to make them. `--remove` deletes the links from the project. The project's own files are not changed.
