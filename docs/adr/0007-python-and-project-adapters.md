# 7. Python scripts and project adapters

Status: accepted, 2026-12-23

## Context

The scripts were Windows PowerShell, with Godot's commands and file types throughout. The hooks were already Python, so the state rules were read by two implementations that had to agree. Moving to another system or another kind of project meant rewriting everything.

## Decision

The scripts are Python 3.10 with no dependencies. What depends on the operating system is in `desktop.py`. What depends on the project is in an adapter, named by the project's `workflow.json`: how to run and read its tests, lint, which files are generated. The coding conventions are a file the project names.

Before the port, 39 scenarios recorded what the PowerShell scripts did, using a fake Claude. The port had to match every one.

## Alternatives

- **PowerShell 7**, which runs everywhere. Everyone else would have to install it, and the rules would still have two readers.
- **Rewrite without recording first.** Quicker, for the one part of the system that commits code with nobody watching.
- **Support other agents too.** One module starts Claude, so the seam is there. But the guards depend on Claude Code's hooks, and claiming support without having run it would be false.

## Consequences

- One reader of the rules, on three systems.
- Recording found a bug in the original: reviewers running side by side wrote to one log at the same moment, which could stop the chain.
- An adapter is easy to write for a project whose tests give a JUnit report, and not worth it for one whose tests do not.
