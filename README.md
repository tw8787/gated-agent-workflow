# Gated agent workflow

A workflow for building software with Claude Code. Agents work unattended **between** the decisions a person makes, and code, not an agent, decides whether the work is done.

```mermaid
flowchart LR
    classDef gate stroke-dasharray: 5 5;
    P[Plan with Claude] --> RS[[Review the spec]] --> A[Approve it]
    A --> T[[Write the tasks]] --> B[[Build them]] --> RB[[Review the build]] --> U[Try the feature]
    U -->|feedback| B
    U -->|accept| D[[Check the documentation]] --> C[Close it]
    class P,A,U,C gate;
```

Dashed boxes are yours. Double boxes run by themselves, for minutes or hours, and stop when they need you.

I built it for a project of my own, over a few hundred agent runs. This is the workflow by itself, with its history.

## Three rules

1. **An agent never grades its own work.** "Done" is a claim. Code then checks the branch, the files the run may not touch, the tests it may not weaken, lint, and the whole suite, and only then makes the commits. [Why](docs/adr/0002-the-pipeline-makes-the-commits.md)
2. **Rules live in code, not in prompts.** One [file](workflow/rules.json) says where each skill may run and when the work may move on. A hook refuses everything else, so no prompt can talk its way past it. [Why](docs/adr/0001-enforce-state-in-code.md)
3. **People decide what only people can:** what to build, whether the plan is right, and whether the result is any good. An agent can never pass one of these gates.

## Start

You need Python 3.10, git, Claude Code, and a project with tests. Clone this repository, open Claude Code in it, and say:

```
/setup-workflow C:/path/to/your/project
```

It works out how your project is tested, asks what it cannot find, shows what it will change, and proves that it runs. [Getting started](docs/getting-started.md) goes on from there, to your first feature.

## What is in it

- **Any language** whose tests can write a JUnit report. Python, JavaScript, TypeScript, and Go are recognised, and for anything else a project can bring its own adapter. [Adapters](docs/adapters.md)
- **Settings with three presets,** from one reviewer to three. The safety rules are not among them. [Settings](docs/settings.md)
- **A status API:** what runs now, what has happened, and what waits for you, as files and commands for a program of your own. [Status API](docs/status-api.md)
- **It goes on from where it was,** after a usage limit, a closed session, or a restart.
- **No dependencies.** It is Python's own library, and Markdown.

| Read | For |
|---|---|
| [How it works](docs/how-it-works.md) | The stages, the checks, the guards, and where everything is |
| [An example](examples/split-a-bill/) | One small feature, from the first question to the commits |
| [Troubleshooting](docs/troubleshooting.md) | When it stops |
| [Glossary](docs/glossary.md) | What each word means here |
| [Decision records](docs/adr/) | Why it is the way it is, and what was given up |

## What it is worth

The measure I steer by is **what I find when I try a feature** that contradicts something already decided. In the last feature I built with it, 23 tasks and about 70 minutes of building, that was one fault. The reviews had found 14 before me.

It is one feature by one person, so it is a gauge and not a proof. The decision records say what did not work, too. [A cleanup before each release](docs/adr/0006-replace-the-cleanup-with-a-release-check.md) took 176 runs and found one bug a user could meet. It is gone.

## Limits

- **It is heavy.** A small feature goes through a dozen agent runs. For a quick fix, just use Claude Code.
- **One person, one real project.** Another, much smaller, was built from start to release as a test: [one small feature](examples/split-a-bill/).
- **Redesigned in December 2026.** The design is proven on a real project. The code around it is new, and has gone once from an empty milestone to a release, on a small project.
- **Used on Windows.** It is written for macOS and Linux too, and tested there only by its own tests.
- **Claude Code only.** One module starts the agent, but the guards need Claude Code's hooks.
- **The guards stop accidents, not intent.** They read the text of a command. Keep a copy of what you cannot lose where Claude cannot reach it.

## Working on it

```
python tests/run_all.py
```

The tests run the real pipeline in throwaway repositories, with stand-ins for Claude and the test tools. They need nothing but Python, and take half a minute.

## Who made it

I designed the workflow and make its decisions. Most of the code and the text was written with Claude Code, under my direction and review.
