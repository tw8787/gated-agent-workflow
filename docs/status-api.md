# The status API

Other programs, such as dashboards and notification services, can read the state of the workflow through files and commands. The [status window](../status-window/) is one such program and can serve as a starting point for others. No server, port, or key is involved: a program on the same computer runs a command or reads a file.

| Information | Command | File |
|---|---|---|
| Current status | `status --json` | |
| Past events | `events --last 100` | `.workflow/logs/events.jsonl` |
| New events as they occur | `events --follow` | |
| The action required from the user | `request` in the status | `.workflow/request.json` |

Commands have the form `python .claude/workflow <command>` and run in the project folder, or with `--root <project>`.

## Status

`status --json` prints one object. Its [schema](../workflow/schemas/status.schema.json) lists every field.

```json
{
  "schema": 1,
  "project": "Online Shop",
  "stage": "Build",
  "feature": "feature-04-shopping-cart",
  "milestone": "milestone-02-online-ordering",
  "state": "running",
  "phase": "Building the feature",
  "steps": [{"name": "Planning", "status": "done"}, {"name": "Tasks", "status": "done"}, {"name": "Build", "status": "current"}],
  "waiting": null,
  "activity": "task-02: The cart shows the total price",
  "step": "Running tests",
  "run": {"label": "task-02-total", "kind": "task", "model": "sonnet", "started": "2026-12-24T06:41:10-08:00", "attempt": 1},
  "tasks": [{"id": "task-01-add", "title": "Products can be added to the cart", "status": "Done"}],
  "progress": {"done": 1, "total": 2, "percent": 50},
  "estimate": {"seconds": 240, "low": 180, "high": 360, "covers": "the tasks that are left, not the review after them"},
  "last_result": "task-01 done in 2 min, 12 tests green",
  "request": null,
  "updated": "2026-12-24T06:42:03-08:00"
}
```

`state` is `running` during unattended work, `waiting` when an action is required from the user, and `idle` otherwise.

`phase` describes the current work more precisely than the stage. For example, it distinguishes the first build from corrections after a review and from changes requested by the user. `steps` lists the steps of the open feature, shortened in this example.

`waiting` is set while running work is paused, for example `{"reason": "usage_limit", "until": "2026-12-24T17:52:00-08:00"}`. `estimate` covers working time only and does not include such pauses.

## Events

One JSON object on each line, oldest first. [Schema](../workflow/schemas/event.schema.json).

```json
{"schema": 1, "id": "9f0c…", "time": "2026-12-24T06:43:55-08:00", "type": "task.completed", "stage": "Build", "feature": "feature-04-shopping-cart", "data": {"task": "task-01-add", "tests": 12, "seconds": 131.4}}
```

| Type | When | `data` |
|---|---|---|
| `pipeline.started` | Unattended work begins | `pipeline`: `feature` or `release-check` |
| `pipeline.stopped` | Unattended work ends | `expected`: true when a gate was reached; `message` |
| `stage.changed` | The stage changes | `from`, `to`, `by`: `pipeline`, `skill`, or `user` |
| `run.started` | An agent run starts | `label`, `kind`, `model`, `attempt` |
| `run.finished` | An agent run ends | the same, and `outcome`, `reason`, `summary`, `seconds`, `turns`, `tokens_read`, `tokens_written` |
| `run.waiting` | A run waits for a usage limit | `label`, `reason`, `until` |
| `task.started` | A task begins | `task`, `title`, `resumed` |
| `task.refused` | The check refused the work of a run, and another run repairs it | `task`, `title`, `reason`, `attempt`, `attempts` |
| `task.completed` | The task passed every check and was committed | `task`, `title`, `summary`, `tests`, `seconds` |
| `task.blocked` | The task requires the user | `task`, `title`, `reason` |
| `review.started` | A round of a review begins | `review`, `round`, `reviewers` |
| `review.completed` | A round of a review ends | `review`, `round`, `accepted`, `blocking`, `rejected`, `question`, `result` |
| `request.opened` | An action is required from the user | `request` |
| `request.closed` | The action was taken | `id`, `kind` |

`outcome` is `succeeded`, `blocked`, `needs_input`, or `failed`. An agent reports the first three. `failed` means that it did not report, and `reason` gives the cause: `turn_limit`, `usage_limit`, or `interrupted`.

At 5 MB the log is moved to `events.1.jsonl` and a new file is started.

## Requests

A request describes the action required from the user. At most one is open. [Schema](../workflow/schemas/request.schema.json).

```json
{
  "schema": 1,
  "id": "4be2…",
  "kind": "review_feature",
  "title": "Review the feature",
  "message": "Every task is built and reviewed. Use the feature, then give feedback or accept it.",
  "choices": ["accept", "give feedback"],
  "command": "/user-review",
  "opened": "2026-12-24T07:20:11-08:00",
  "respond": null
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

Responding to a request from another program is not supported yet. The field `respond` is reserved for this purpose and is always null. Programs should display `command`, which the user enters in Claude Code. Unattended agents will not be able to respond to requests.

## Compatibility

- `schema` is the version. It changes only when a field is removed or changes its meaning.
- New fields and event types can be added at any time. Unknown ones should be ignored.
- Times are local, with their offset.
- `message`, `summary`, and `step` are intended for display. Their wording can change.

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
