# Gated agent workflow

A development workflow for Claude Code in which agents work unattended **between** human gates, and scripts, not agents, decide whether the work is done.

I built it while making a Godot game, inside that game's repository. This is the workflow on its own, with its history.

## The idea

Three rules do most of the work:

1. **An agent never grades its own work.** A run that says "done" has made a claim. A script then checks the branch, the files it may not touch, the tests it may not weaken, lint, the full suite, and the commit plan, and only then makes the commits. [Why](docs/adr/0002-the-loop-makes-the-commits.md)
2. **Rules live in code, not in prompts.** One [data file](workflow/state-rules.json) says where each skill may run and which moves are allowed. A hook refuses everything else, so no skill can talk its way past it. [Why](docs/adr/0001-enforce-state-in-code.md)
3. **People decide what only people can.** What to build, whether the spec is right, and whether it is any good to play. The chain stops there and nowhere else.

```mermaid
flowchart LR
    classDef gate stroke-dasharray: 5 5;
    P[Planning session] --> S[Spec] --> SC[[Spec critics]] --> A[Approve the spec]
    A --> T[[Tasks]] --> L[[Task loop]] --> IC[[Implementation critics]] --> R[Review and playtest]
    R -->|changes| T
    R -->|accepted| D[[Documentation + critics]] --> C[Close the feature]
    class P,A,R,C gate;
```

Dashed boxes are gates. Double boxes run unattended. The full map is in [workflow/WORKFLOW.md](workflow/WORKFLOW.md), and [examples/](examples/) follows one feature from spec to commits.

## What it has done

From the game's own logs, 14–23 December 2026:

| Work | Runs | Run time |
|---|---|---|
| Building tasks (Sonnet) | 64 | 2.0 h |
| Critics and triage (Opus) | 56 | 1.6 h |
| The milestone cleanup, since replaced | 176 | 6.4 h |

The last row is why the cleanup is gone: it used up a week of usage limits and [found one bug a player could hit](docs/adr/0006-replace-the-cleanup-with-a-release-check.md).

The measure I steer by is **defects per playtest**: things I find by playing that contradict something already decided. In the latest feature's four playtests they were 2, 0, 1, 0. That is one feature by one person, so it is a gauge, not a proof.

## Layout

| Folder | What it holds |
|---|---|
| [`skills/`](skills/) | One job each: plan, write the spec, slice it into tasks, critique, review, close, release |
| [`workflow/`](workflow/) | The map, the state rules as data, and the Godot conventions |
| [`hooks/`](hooks/) | What every session and every unattended run is refused |
| [`scripts/`](scripts/) | The chain, the loops, and the runner. [Runbook](scripts/README.md) |
| [`scripts/adapters/`](scripts/adapters/) | The only code that knows what kind of project it is in |
| [`tests/`](tests/) | Every loop run end to end against a fake Claude |
| [`docs/adr/`](docs/adr/) | The decisions, with their trade-offs |

## Using it

You need Python 3.10 or later, git, and Claude Code. There is nothing to install. It suits a project with a test suite that can write a JUnit report.

1. In your project, ignore the working files and the links:

   ```
   /.workflow/
   /.claude/skills
   /.claude/hooks
   /.claude/workflow
   /scripts
   ```

2. Add `workflow.json`. For a Python project:

   ```json
   {
     "name": "My project",
     "adapter": "command",
     "conventions": "docs/conventions.md",
     "version": {"file": "pyproject.toml", "pattern": "^version = \"([^\"]+)\""},
     "protected": ["notes"],
     "command": {
       "test": ["pytest", "--junitxml={junit}"],
       "test_name": ["-k", "{name}"],
       "lint": [["ruff", "check", "{files}"]],
       "lint_files": "\\.py$",
       "test_files": "^tests/.+\\.py$",
       "test_function": "def\\s+(\\w+)\\s*\\("
     }
   }
   ```

   `protected` is optional: files Claude may read and never change, such as your own notes.

3. Copy [`templates/settings.json`](templates/settings.json) to `.claude/settings.json`. Its hooks load the map into each session and enforce the rules.
4. Run `python link.py <your project>`. The project now uses this checkout directly, so an edit here is live on all of its branches.

The skills run only as a set. They rely on the hooks, the state rules, and the scripts, so copying one skill out will not work.

## Limits

- **One person, one real project.** The Godot adapter runs that project. The generic adapter has tests but has not yet built a real feature.
- **Developed on Windows.** The code is written for macOS and Linux too, and CI is set up to test it there, but no one has built a feature on them. Notifications and the watch window have been checked only on Windows.
- **Newly moved.** The scripts were ported to Python in December 2026. Since then the path from an approved spec to the review gate has run for real. The planning, review, documentation, close, and release steps have run only in their earlier form, or against a fake Claude.
- **Claude Code only.** One module starts Claude, but the hooks, permissions, and skills are Claude Code's.
- **The hooks are guardrails, not a sandbox.** They match text and stop accidents. An agent set on getting around them could.
- **It is heavy.** A small feature passes through several Opus runs. For a quick fix, just use Claude Code.

## Tests

```
python tests/run_all.py
```

41 scenarios run the real scripts in throwaway repositories. The expected results were recorded from the PowerShell scripts these replaced, so the port could be held to what the old ones really did.

## Who wrote it

I designed the workflow and make its decisions. Most of the code and text was written with Claude Code, under my direction and review.
