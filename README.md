# Gated Agent Workflow

A human-in-the-loop agent harness for [Claude Code](https://code.claude.com). It orchestrates multiple agents through a state graph, from spec to release.

A person makes the decisions: what to build, whether the plan is right, and whether the result is accepted. Agents work unattended between those decisions, and deterministic checks, not agents, determine whether a piece of work is complete.

## How it works

Development is spec-driven: no code is written before a spec is reviewed and approved. The graph shows every stage and the loops between them.

```mermaid
flowchart TD
    classDef gate stroke-dasharray: 5 5;
    M["Milestone<br/>/add-milestone"] --> F["Feature<br/>/add-feature"]
    F --> P["Planning<br/>/plan-feature"]
    P --> RS[["Spec review"]]
    RS --> A["Approve the spec"]
    A -->|Changes| RS
    A -->|Approved| T[["Write the tasks"]]
    T --> B[["Build the tasks"]]
    B --> RB[["Build review"]]
    RB -->|Fix tasks| B
    RB --> U["User Review<br/>/user-review"]
    U -->|Small changes| B
    U -->|Large changes: spec recheck| T
    U -->|Accepted| D[["Documentation check and review"]]
    D --> C["Close the feature<br/>/close-feature"]
    C -->|Next feature| F
    C -->|Milestone complete| R["Release check<br/>/release-check"]
    R -->|Something is missing| F
    R -->|Approved| N["Release"]
    N -->|Next milestone| M
    class M,F,P,A,U,C,R gate;
```

Dashed boxes require a person, who starts the step or decides there. Double-bordered boxes run unattended.

| Stage | Work | Ends when |
|---|---|---|
| Planning | Claude interviews the user and writes a spec. Independent reviewers check it | The user approves the spec |
| Tasks | The spec is divided into tasks, each with acceptance criteria and named tests | Every criterion is assigned to a task |
| Build | Each task is built test-first by a new agent, checked, and committed | Every task is complete |
| User Review | Independent reviewers check the build. The user uses the feature and gives feedback | The user accepts the feature |
| Documentation | The documentation is verified against the code and reviewed | No serious finding is open |
| Close | The feature branch is merged into the milestone branch | The merge succeeds and the tests pass |

### Milestones and features

A **milestone** is a version of the product and contains one or more **features**. Each feature passes through the stages above and is then merged into its milestone. When every feature is complete, a release check looks for faults between features, and the milestone is released.

### Principles

- **Verified completion.** An agent's report is not evidence. Before each commit, the pipeline checks the branch, protected files, protected tests, lint, and the full test suite.
- **Independent review.** Specs, builds, and documentation are reviewed by agents with no access to the author's context. Findings require evidence, and a separate triage accepts or rejects each one.
- **Rules enforced in code.** [`rules.json`](workflow/rules.json) defines where each skill may run and when work may advance. Hooks reject any other action, regardless of the prompt.
- **Resumable work.** State is kept on disk. Work continues from the same point after a usage limit, a closed session, or a restart.

## Requirements

| Required | Reason |
|---|---|
| Python 3.10 or later, Git, and Claude Code | The workflow has no other dependencies |
| Tests that can produce a JUnit report | Completion is verified by tests. Python, JavaScript, TypeScript, and Go projects are detected automatically, and any other project can supply its own commands or an [adapter](docs/configuration.md#adapters) |
| Approval of the spec, the feature, and the release | These decisions cannot be automated or disabled |

| Optional | Without it |
|---|---|
| Linter | Style is checked only by the reviews |
| Remote repository, such as GitHub | Nothing is pushed, and all work stays on the local computer |
| Coding conventions | Setup creates a short starting version |
| Reviews and release check | Each can be [disabled](docs/configuration.md#settings) |
| A particular document format | Milestones and features can be described in any form, such as a user story, a ticket, or notes |

## Installation

1. Clone this repository next to the project. The project links to it, so its location must not change.
2. Open Claude Code in this repository and run:

   ```
   /setup-workflow C:/path/to/project
   ```

   Setup detects how the project is tested, asks for its coding conventions and folder layout, lists every change before making it, and verifies the result.
3. Open Claude Code in the project once and accept the trust prompt. Permissions do not apply until this is done.

**Coding conventions** have the greatest effect on the quality of the generated code. Every build and review reads them. An existing style guide can be used as it is. See [Conventions](docs/configuration.md#conventions).

## Building a feature

Steps 2 to 6 are repeated for each feature of the milestone.

| Step | Command | Result |
|---|---|---|
| 1 | Write a milestone document, then run `/add-milestone`. Required once for each milestone | The milestone branch is created |
| 2 | Write a feature document, then run `/add-feature` | The feature branch is created |
| 3 | `/plan-feature` | Open questions are resolved, and the spec is written and reviewed |
| 4 | Approve the spec | The tasks are written, built, and reviewed without supervision |
| 5 | `/user-review` | Feedback is applied, or the feature is accepted |
| 6 | `/close-feature` | The feature is merged into the milestone |
| 7 | `/release-check`, after the last feature | The milestone is checked and released |

[Usage](docs/usage.md) describes each step and contains example documents.

## Documentation

| Document | Contents |
|---|---|
| [Usage](docs/usage.md) | Writing documents, running the workflow, resolving problems |
| [Configuration](docs/configuration.md) | Conventions, folders and names, test commands, adapters, settings |
| [Architecture](docs/architecture.md) | The pipeline, checks, guardrails, and code structure |
| [Design decisions](docs/design-decisions.md) | How this workflow differs from others, and why |
| [Status API](docs/status-api.md) | Reading status and events from other programs |
| [Example](examples/split-a-bill/) | The files and commits produced for one small feature |
| [Status window](status-window/) | The optional progress display, built on the status API |

## Limitations

- **Overhead.** A small feature requires about a dozen agent runs. The workflow is intended for features with several tasks, not for quick fixes.
- **Claude Code only.** The guardrails depend on Claude Code hooks.
- **Guardrails prevent mistakes, not misuse.** They inspect the text of commands and are not a sandbox. Data that cannot be lost should be backed up in a location Claude cannot access.
- **Platform coverage.** The workflow is developed and used on Windows. It is written to run on macOS and Linux as well, but has not been used there. The status window opens automatically only on Windows.

## License

This project is released under the [MIT License](LICENSE).
