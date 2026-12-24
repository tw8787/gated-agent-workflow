# The status API

Everything the workflow knows about its own work is open to other programs, as files and commands. The status window is the first program that uses it, and it sees nothing you cannot. A dashboard, a chat bot, or a companion on your desktop can do the same.

There is no server: nothing to host, no port, and no key. A program on the same computer runs a command, or reads a file.

| You want | Run | Or read |
|---|---|---|
| What is going on now | `status --json` | |
| What has happened | `events --last 100` | `.workflow/logs/events.jsonl` |
| To hear about it as it happens | `events --follow` | |
| What waits for the user | `request` in the status | `.workflow/request.json` |

Commands start with `python .claude/workflow`, in the project, or take `--root <project>`.

## Status

`status --json` prints one object. Its [schema](../workflow/schemas/status.schema.json) lists every field.

```json
{
  "schema": 1,
  "project": "Bill",
  "stage": "Build",
  "feature": "feature-01-split-with-a-tip",
  "milestone": "milestone-01-split-a-bill",
  "state": "running",
  "activity": "task-02: The command prints each share",
  "step": "Running tests",
  "run": {"label": "task-02-command", "kind": "task", "model": "sonnet", "started": "2026-12-24T06:41:10-08:00", "attempt": 1},
  "tasks": [{"id": "task-01-split", "title": "The bill is split to the cent", "status": "Done"}],
  "progress": {"done": 1, "total": 2, "percent": 50},
  "estimate": {"seconds": 240, "low": 180, "high": 360, "covers": "the tasks that are left, not the review after them"},
  "last_result": "task-01 done in 2 min, 12 tests green",
  "request": null,
  "updated": "2026-12-24T06:42:03-08:00"
}
```

`state` is `running` while unattended work goes on, `waiting` when the user is next, and `idle` when neither is true.

## Events

One JSON object on each line, oldest first. [Schema](../workflow/schemas/event.schema.json).

```json
{"schema": 1, "id": "9f0c…", "time": "2026-12-24T06:43:55-08:00", "type": "task.completed", "stage": "Build", "feature": "feature-01-split-with-a-tip", "data": {"task": "task-01-split", "tests": 12, "seconds": 131.4}}
```

| Type | When | `data` |
|---|---|---|
| `pipeline.started` | Unattended work begins | `pipeline`: `feature` or `release-check` |
| `pipeline.stopped` | It ends | `expected`: true when it got to a gate; `message` |
| `stage.changed` | The work moves on | `from`, `to`, `by`: `pipeline`, `skill`, or `user` |
| `run.started` | An agent starts | `label`, `kind`, `model`, `attempt` |
| `run.finished` | It ends | the same, and `outcome`, `reason`, `summary`, `seconds`, `turns`, `tokens_read`, `tokens_written` |
| `run.waiting` | A usage limit is waited out | `label`, `reason`, `until` |
| `task.started` | A task begins | `task`, `title`, `resumed` |
| `task.completed` | It passed every check and is committed | `task`, `title`, `summary`, `tests`, `seconds` |
| `task.blocked` | It needs the user | `task`, `title`, `reason` |
| `review.started` | A round of a review begins | `review`, `round`, `reviewers` |
| `review.completed` | It ends | `review`, `round`, `accepted`, `blocking`, `rejected`, `question`, `result` |
| `request.opened` | The user is needed | `request` |
| `request.closed` | They acted on it | `id`, `kind` |

`outcome` is `succeeded`, `blocked`, `needs_input`, or `failed`. An agent reports the first three. `failed` means it never reported, and `reason` says why: `turn_limit`, `usage_limit`, or `interrupted`.

At 5 MB the log is moved to `events.1.jsonl` and a new one begins.

## Requests

When the work stops, a request says who is next and what to do. At most one is open. [Schema](../workflow/schemas/request.schema.json).

```json
{
  "schema": 1,
  "id": "4be2…",
  "kind": "review_feature",
  "title": "Play or try the feature",
  "message": "Every task is built and reviewed. Try the feature, then say what you think.",
  "choices": ["accept", "give feedback"],
  "command": "/user-review",
  "opened": "2026-12-24T07:20:11-08:00",
  "respond": null
}
```

| Kind | What the user does |
|---|---|
| `approve_spec` | Reads the spec, and approves it or asks for changes |
| `answer_questions` | Decides what a review could not |
| `review_feature` | Tries the feature |
| `unblock_task` | Gives a blocked task a direction |
| `close_feature` | Closes the finished feature |
| `unblock_release` | Gives the release check a direction |
| `approve_release` | Releases the milestone |
| `fix_setup` | Puts something right that the workflow cannot go on without |

**Answering from another program is not built yet.** `respond` is reserved for it, and always null for now. Two rules are fixed already: an agent that runs unattended can never answer a request, so it cannot approve its own work; and one request is answered in one place. Until then, show the user `command`, which is what to type in Claude Code.

## What you can rely on

- `schema` is the version. It changes only when something is removed or changes its meaning.
- New fields and new event types can appear at any time. Skip what you do not know.
- Times are local, with their offset.
- `message`, `summary`, and `step` are for people. Their wording can change, so never compare it.

## An example

This says every result out loud on Windows, in fourteen lines.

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
