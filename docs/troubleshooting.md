# Troubleshooting

Start with these two. They answer most questions.

```
python .claude/workflow status     # where the work is, and who is next
python .claude/workflow doctor     # is everything in place, and does it run?
```

| What you see | What to do |
|---|---|
| **A task is blocked** | Read `.workflow/handoff-note.md`, then `/build-tasks` with a direction. "Retry as is" when nothing in the task was wrong |
| **"the run changed tests the task does not list"** | Look at the change. If it is right, tell `/build-tasks` that the task may change that test. If the test did not really change, the check is wrong: please report it |
| **"used all its turns"** | The task is too large or unclear. Say how to split it, or what it is missing |
| **The usage limit** | The work waits and goes on by itself. To stop instead: `usage_limit.action` |
| **You closed the session, or the computer restarted** | Run the skill of the stage again. Half-done work is kept and finished |
| **"Unattended work is already running here"** | It is: look at `status`. After a crash the lock is cleared by itself |
| **"Workflow files changed"** | Someone edited this repository while a run was using it. If that was you, retry as is |
| **A skill "cannot run at the stage …"** | It would skip a step. `status` says what comes next |
| **You want to go to another stage anyway** | Ask Claude, or `stage --to "<stage>" --manual`. It asks you first |
| **"has no state", or the state is wrong** | The same command makes it again: add `--feature <file> --milestone <file>` |
| **Runs lack permissions** | Open Claude Code in the project once and accept that you trust it |
| **A test passes alone and fails in the pipeline** | The pipeline runs the whole suite. See `artifacts/task-suite.log` |
| **The hooks refuse something you want done** | Do it yourself, outside Claude. The reason is in the message |

## Looking closer

- `python .claude/workflow reviews build` shows what a review found, and why something was rejected.
- `python .claude/workflow events --type run.finished` shows every run: how it ended, how long it took, and how much it read.
- The full output of a test run is in `artifacts/`.
