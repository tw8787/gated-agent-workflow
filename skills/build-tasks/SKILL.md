---
name: build-tasks
model: opus
description: "Gets the build going again: shows the user why a task is blocked, takes their direction, and starts the pipeline. Use when the user invokes /build-tasks after a task was blocked or the pipeline was interrupted. A task run reads build-one-task.md in this folder instead."
argument-hint: "[a direction for the blocked task]"
disable-model-invocation: true
---

# build-tasks

The pipeline builds the tasks. It waits out usage limits, starts a run again that was cut off, and keeps the half-done work of a task that was interrupted. A task that is Blocked needs the user.

## 1. See where it stands

Run `python .claude/workflow status`.

- **Running:** say so and stop.
- **Nothing is blocked:** go to step 3.
- **A task is blocked:** step 2. If more than one is, name them all and stop: that should not happen. Never start the pipeline while a task is still Blocked.

## 2. Take the user's direction

Read `.workflow/handoff-note.md`. Say in plain words what stopped the task, what was tried, and what you recommend. If the user gave a direction with the command, use it. Otherwise ask, and wait. "Retry as is" is the right one when nothing in the task failed, such as a usage limit that has since reset.

**When the pipeline's check refused a change to a test, look at the change before you suggest anything.** Say whether the test itself changed, only a helper it uses, or neither. Neither means the check is wrong: say that, and do not list tests to get past it. The Tests line is what protects the tests, so only the user widens it. Suggest it only when the change is right, and name each test.

Do not fix the code here, however small the fix is: the next run does it, test first.

Then, in this order:

1. Add the direction, in the user's own words, to the note under `## Direction from the user`. The next run reads it. If there is no note for this task, write one that begins with the task's full id.
2. If the direction lets the task change an existing test, add that test to the task's Tests line, and every other test that uses a helper or a value the change touches: `python .claude/workflow affected-tests <file> <name>` lists them.
3. Set the task's Status to `To do`. Change nothing else in the list. The pipeline deletes the note when the task is done.

## 3. Start the pipeline

With the Bash tool in the background (`run_in_background: true`), never in the foreground:

```
python .claude/workflow run
```

Say that it is running and that this session must stay open, and end the turn. When it exits, `status` says who is next: tell the user in plain words. If another task is blocked, begin again at step 2. If it ended with an error and `status` names no next step, show the last lines it printed, and stop.
