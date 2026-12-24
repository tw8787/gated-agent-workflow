# 9. Results are data, not prose

Status: accepted, 2026-12-24

## Context

A run used to end with a marker on a line of its own, such as `TASK_DONE` or `NEEDS_INTERVENTION`, and scripts searched its text for it. There were ten markers. Findings, verdicts, and commit plans were files in formats the prompts described, and scripts read them with patterns. Each new thing to report meant a new marker, a new pattern, and a new way to fail.

## Decision

Every run ends with one object that must fit a JSON Schema. Claude Code holds the answer to the schema itself, and the pipeline checks it again. All kinds of run share four fields: `outcome`, `summary`, `needs`, and `tried`. The outcome is `succeeded`, `blocked`, or `needs_input`; a run that never reports has `failed`.

The pipeline writes the files. Reviewers return their findings, so they need no tool that writes. A task returns its commits. Open questions and rejected findings are not kept by an agent any more: they are worked out from the verdicts.

## Alternatives

- **Keep the markers.** They worked. They could not carry anything, so everything else needed a file and a format.
- **Ask for JSON in the prompt.** Nothing holds the agent to it.

## Consequences

- A result that does not fit is the same as no result: the run is started again.
- It needs a version of Claude Code that has `--json-schema`.
- A mistake in a schema stops everything. In the first real run a schema asked for a field and forbade it, and the reviewer said so in the one field that was left.
