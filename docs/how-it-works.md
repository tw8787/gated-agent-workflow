# How it works

A person decides what to build and whether it is good. Agents do the work between those decisions, and code decides whether the work is done.

## The stages

```mermaid
flowchart TB
    classDef gate stroke-dasharray: 5 5;
    Milestone --> Feature --> Planning
    Planning --> G1(["You approve the spec"]):::gate --> Tasks --> Build --> UR["User Review"]
    UR --> G2(["You try the feature"]):::gate
    G2 -- small changes --> Build
    G2 -- large changes --> Tasks
    G2 -- accepted --> Documentation --> Close --> FC["Feature Closed"]
    FC --> Planning
    FC -- released --> Milestone
```

`.workflow/state.json` holds the stage. Only `stage --to` and the pipeline write it. [`workflow/rules.json`](../workflow/rules.json) lists every move, who may make it, and what must be true on disk first. It also says at which stages each skill may run. Whatever the file does not list is refused.

## The pipeline

`run` goes from stage to stage until a person is needed. It finds the next step from the files on disk, so it can be stopped at any moment and goes on from there.

| Stage | What it does | Ends with |
|---|---|---|
| Planning | Reviews the spec | You read it |
| Tasks | Slices the spec into tasks. After a large change, reviews the changed parts first | Goes on |
| Build | Builds the tasks, one at a time | Goes on |
| User Review | Reviews the build, and builds the fixes | You try the feature |
| Documentation | Checks the documents, reviews them, and builds the fixes | You close the feature |

## An agent run

Every run is a new Claude Code process with an empty context. It gets a short prompt, the name of a skill to follow, the tools it needs, and a limit on its turns. Its answer is an object that must fit a [schema](../workflow/schemas/). Nothing is read out of prose.

- **It is cut off:** it is started again, and told that half-done work may be there.
- **It reaches the usage limit:** the pipeline waits for the reset, or stops, as the settings say.
- **It uses all its turns:** it is stuck. It is not started again, and its work goes to you.

## Building one task

The run writes tests, then code, then documentation, and names the commits it wants. Then code checks, in this order, and the first failure blocks the task:

1. It is still on the feature branch, and made no commit of its own.
2. Something changed, and nothing that is protected.
3. No test changed that the task does not list. Each function in a test file is compared with its last version, and so is every helper those tests use.
4. Lint and format are clean.
5. The whole suite is green, and ran more than zero tests.
6. The commits name every changed file exactly once, have the right form, and keep documents apart from code.

Only then are the commits made, with your own git hooks running. A blocked task has its reason in `.workflow/handoff-note.md`, and waits for you.

## A review

The spec, the build, and the documentation are each reviewed by agents that did not make them.

- **Reviewers** go through a checklist, each on its own. They have no tool for editing files, and the pipeline compares the work before and after them as well.
- **One triage** follows if they found something. It checks every finding against the work. It accepts it, rejects it with a reason, or leaves it to you. It applies what it accepted: it edits the spec, or adds fix tasks.
- **Another round** follows if something serious was accepted. It looks only at what changed. Three rounds are the most.

`reviews <spec | build | documentation>` shows what was found and what became of it.

## What stops an agent from going wrong

| Guard | What it does | Where |
|---|---|---|
| The rules | A skill runs only at its stage, and a move only when its checks hold | `core/rules.py`, `core/state.py` |
| Hooks | Refuse, before it happens: a change to the workflow, the state, or a protected path; a commit by a run that may not; a delete git cannot undo | `hooks/guards.py` |
| Permissions | Ask you before the workflow's own settings change, before a direct push or merge, and before the feature is accepted | `templates/settings.json` |
| Checks after the run | Compare the result with the claim | `pipeline/task_check.py` |
| Fingerprints | Notice a change to the workflow that git cannot see, because it went through a link | `core/files.py` |
| `publish` | Makes only the merges, tags, and pushes the workflow defines, and never forces | `core/publish.py` |

These catch mistakes. They are not a sandbox: the hooks read the text of a command, and a script that hides what it does gets past them. What you cannot lose needs a copy somewhere Claude cannot reach.

## The files

In your project:

| Path | In git | What it holds |
|---|---|---|
| `workflow.json` | yes | How the project tests and lints, its protected paths, its settings |
| `docs/milestones/`, `docs/features/` | yes | What was planned. A feature document is not changed once planning starts |
| `docs/documentation/`, `docs/system-map.md` | yes | What is built, one document for each system |
| `docs/decisions.md` | yes | Choices someone could undo by mistake, with the reason |
| `.workflow/spec.md`, `tasks.md`, `reviews/` | no | One feature's working files. They are deleted when it closes |
| `.workflow/logs/` | no | The event log, and what runs now |
| `.workflow/settings.json` | no | Your own settings, over the project's |
| `.claude/workflow`, `.claude/skills/<name>` | no | Links to this repository |

In this repository:

| Folder | What it holds |
|---|---|
| `workflow/core/` | The stage, the rules, tasks, settings, commits, and publishing |
| `workflow/pipeline/` | The unattended work: building, reviewing, the release check |
| `workflow/agents/` | Starting an agent and reading its result. The only part that knows Claude Code |
| `workflow/reporting/` | The event log, the status, and requests: the [status API](status-api.md) |
| `workflow/adapters/` | The only part that knows what kind of project it is in |
| `workflow/hooks/` | The guards |
| `workflow/setup/` | `detect`, `install`, and `doctor` |
| `skills/` | What agents follow: one job each |
| `templates/` | What a new project starts with |
