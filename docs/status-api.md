# The status API

Other programs, such as dashboards and notification services, can read the state of the workflow through commands and files. The [status window](../status-window/) is one such program and can serve as a starting point for others. No server, port, or key is involved: a program on the same computer runs a command or reads a file.

| Question | Command | File |
|---|---|---|
| What is happening now? | `status --json` | |
| What has happened? | `events --last 100` | `.workflow/logs/events.jsonl` |
| What happens next? | `events --follow` | |
| How did a feature or a release check go? | `report --json` | |
| What is required from the user? | `request` in the status | `.workflow/request.json` |

Commands have the form `python .claude/workflow <command>` and run in the project folder, or with `--root <project>`.

## Guarantees

- **Read-only.** These commands have no side effects. They never modify the project, start an agent, or consume tokens, and can be polled at any rate.
- **Local.** All data remains in the project folder. Nothing is transmitted.
- **Private by design.** The API does not contain source code, prompts, or what the user wrote. It reports what the workflow did, not what was said.
- **Described in full.** Every field has an entry in a [JSON Schema](../workflow/schemas/), including the data of each event.

## Status

`status --json` prints one object. Its [schema](../workflow/schemas/status.schema.json) describes every field.

```json
{
  "schema": 2,
  "workflow": "0.2.0",
  "project": "Online Shop",
  "stage": "Documentation",
  "milestone": "milestone-02-online-ordering",
  "feature": "feature-04-shopping-cart",
  "state": "running",
  "summary": "Reviewing the documentation",
  "steps": [{"id": "planning", "name": "Planning", "state": "done"}, {"id": "documentation", "name": "Documentation", "state": "current"}],
  "parts": [
    {"id": "verify-documentation", "name": "Check the documents", "state": "done", "seconds": 180, "usual": null},
    {"id": "review", "name": "Review them", "state": "current", "seconds": null, "usual": {"low": 60, "high": 240}},
    {"id": "fix", "name": "Fix what the review finds", "state": "optional", "seconds": null, "usual": {"low": 60, "high": 404}}
  ],
  "tasks": [{"id": "task-01-add", "title": "Products can be added to the cart", "state": "done"}],
  "active": [
    {"id": "4f1c…", "type": "agent", "step": "review-documentation", "task": null, "look": null, "model": "opus", "attempt": 1, "started": "2026-12-26T06:41:10-08:00", "doing": "Reading docs/documentation/cart.md", "usual": {"low": 60, "high": 240}}
  ],
  "estimate": null,
  "pause": null,
  "cut_off": null,
  "request": null,
  "updated": "2026-12-26T06:42:03-08:00"
}
```

| `state` | Meaning | See |
|---|---|---|
| `running` | Unattended work is in progress | `active` |
| `paused` | Work continues by itself later, such as after a usage limit | `pause` |
| `needs_user` | An action is required from the user | `request` |
| `cut_off` | The work ended without reporting it, for example because the session was closed | `cut_off` |
| `idle` | None of these | |

Three lists show the progress, each at its own level:

- `steps`: the way of the open feature, from planning to closing.
- `tasks`: the task list of the feature.
- `parts`: the parts of the current step when it does not consist of tasks. This applies to reviews, the documentation, and the release check. A part is `optional` when it takes place only if a review finds something.

`active` contains every agent and test run that is at work. Reviewers work in parallel, so there can be several.

`usual` is the shortest and longest time of the latest runs of the same step, in seconds. It is null until there are two of them. `estimate` covers the remaining tasks, or the remaining release check, and does not include pauses.

## Events

One JSON object on each line, oldest first. The [schema](../workflow/schemas/event.schema.json) has an entry under `$defs` for the `data` of each type.

```json
{"schema": 2, "id": "9f0c…", "time": "2026-12-26T06:43:55-08:00", "type": "task.refused", "stage": "Build", "milestone": "milestone-02-online-ordering", "feature": "feature-04-shopping-cart", "data": {"task": "task-01-add", "title": "Products can be added to the cart", "attempt": 1, "attempts": 3, "code": "commit_plan", "message": "its commits are wrong: …", "tests": []}}
```

| Type | When | `data` |
|---|---|---|
| `pipeline.started` | Unattended work begins | `work`, `versions`, `project` |
| `pipeline.stopped` | Unattended work ends | `work`, `outcome` |
| `pipeline.cut_off` | New work begins, and the work before it ended without `pipeline.stopped` | `work`, `step`, `task`, `look`, `last_seen` |
| `stage.changed` | The stage changes | `from`, `to`, `by` |
| `run.started` | An agent run starts | `run`, `kind`, `step`, `task`, `round`, `look`, `model`, `attempt` |
| `run.finished` | An agent run ends | `run`, `kind`, `step`, `task`, `round`, `look`, `model`, `attempt`, `outcome`, `reason`, `summary`, `seconds`, `turns`, `tokens`, `memory` |
| `run.paused` | A run waits for a usage limit | `kind`, `step`, `task`, `round`, `look`, `reason`, `until` |
| `action.refused` | A guardrail refuses an agent an action | `run`, `tool`, `rule` |
| `tests.finished` | The pipeline ran the full test suite | `purpose`, `report`, `passed`, `failed`, `skipped`, `failing`, `problem`, `seconds` |
| `work.committed` | Unattended work made commits | `task`, `step`, `look`, `commits`, `files`, `lines` |
| `task.started` | A task begins | `task`, `title`, `resumed` |
| `task.refused` | The check refused the work of a run, and another run repairs it | `task`, `title`, `attempt`, `attempts`, `code`, `message`, `tests` |
| `task.completed` | The task passed every check and was committed | `task`, `title`, `summary`, `tests`, `seconds`, `size`, `measured` |
| `task.blocked` | The task requires the user | `task`, `title`, `code`, `message` |
| `review.started` | A round of a review begins | `review`, `round`, `reviewers` |
| `review.completed` | A round of a review ends | `review`, `round`, `result`, `findings` |
| `look.completed` | A look of the release check ends | `look`, `findings`, `breaks` |
| `look.fixed` | The findings of a look are dealt with | `look`, `findings` |
| `checks.completed` | The final checks of the release check end | `passed`, `problems`, `seconds` |
| `feedback.received` | The user tried the feature | `defects`, `gaps`, `change_requests` |
| `request.opened` | An action is required from the user | `request` |
| `request.closed` | The action was taken | `id`, `kind` |

`run` is the same in every event of one agent run. `step` names what comparable runs have in common, such as `build-task`, `review-build`, or `hunt-look`. Programs should use `code`, `outcome`, and `reason` to distinguish cases, and `message` and `summary` only for display.

At 5 MB the log is moved to `events.1.jsonl` and a new file is started. The commands read both.

## Report

`report --json` summarizes a feature from the log: the time worked, tokens, stops and their causes, refusals, findings, tests, and commits. Its [schema](../workflow/schemas/report.schema.json) describes every field. Without `--json` it prints a short text.

| Command | Subject |
|---|---|
| `report` | The latest feature |
| `report feature-04-shopping-cart` | That feature |
| `report --release-check` | The latest release check |
| `report --all` | Every finished feature, and what is typical for each version of the workflow |

`report --all --json` has a [schema](../workflow/schemas/overview.schema.json) of its own. For each version of the workflow it gives the median and the range of the time, runs, and refusals per task, and of the stops, serious findings, and defects found by the user per feature. It shows whether a version of the workflow does better than the one before. Features differ, so a few of them show a direction, not a result.

Times are working times. How long something waited for the user is not reported.

## Requests

A request describes the action required from the user. At most one is open. [Schema](../workflow/schemas/request.schema.json).

```json
{
  "schema": 2,
  "id": "4be2…",
  "kind": "review_feature",
  "title": "Review the feature",
  "message": "Every task is built and reviewed. Use the feature, then give feedback or accept it.",
  "command": "/user-review",
  "opened": "2026-12-26T07:20:11-08:00"
}
```

| Kind | Action |
|---|---|
| `approve_spec` | Approve the spec or request changes |
| `answer_questions` | Decide what a review could not |
| `review_feature` | Use the feature, then give feedback or accept it |
| `unblock_task` | Give a blocked task a direction |
| `close_feature` | Close the finished feature |
| `unblock_release` | Give the release check a direction |
| `approve_release` | Release the milestone |
| `fix_setup` | Correct a condition that prevents the workflow from continuing |

Programs should display `command`, which the user enters in Claude Code. The API cannot answer a request.

## Compatibility

- `schema` is the version of the format. It changes when a field is removed or changes its meaning. Before version 1.0.0 of the workflow, this can happen in any minor release.
- New fields and event types can be added at any time. Unknown ones should be ignored.
- A field that does not apply is null, and a list is empty. No field is left out.
- Times are local, with their offset. Durations are in seconds.
- `summary`, `message`, `doing`, `name`, and `title` are intended for display. Their wording can change.

## Example

This program announces each result by speech on Windows.

```python
import json
import subprocess

follow = ["python", ".claude/workflow", "events", "--follow", "--last", "0"]
with subprocess.Popen(follow, stdout=subprocess.PIPE, encoding="utf-8") as events:
    for line in events.stdout:
        event = json.loads(line)
        if event["type"] == "task.completed":
            text = f"Done: {event['data']['title']}"
        elif event["type"] == "request.opened":
            text = event["data"]["request"]["title"]
        else:
            continue
        speak = "Add-Type -A System.Speech; (New-Object Speech.Synthesis.SpeechSynthesizer).Speak($input)"
        subprocess.run(["powershell", "-NoProfile", "-Command", speak], input=text, encoding="utf-8")
```
