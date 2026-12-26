---
name: create-tasks
model: opus
description: "Slices the spec into tasks in .workflow/tasks.md, or brings the tasks in line with a spec that changed. Run by the pipeline at the Tasks stage. Not for writing the spec or building."
---

# create-tasks

Write the tasks that build the spec. Each is built by one run that sees the task, its section of the spec, and the code, and nothing else.

Read `.workflow/spec.md`, the conventions, and `.workflow/tasks.md` and `.workflow/handoff-note.md` if they exist. A note there is from an earlier run of this step that stopped: carry what it found into the tasks, unless the spec now says otherwise. The feature branch must be checked out. If a section has no criteria, or needs more than three tasks, stop and say so: the spec needs the work, not the task list.

## New tasks

Slice each section under Design details into one to three tasks. A task is one piece of behavior that works and can be tested when it is done, not a layer. The order in the file is the order they are built in: the spec's Build order, and each task after the ones it depends on.

```markdown
# Tasks: Feature <nn>: <title>

Date: <the day it was created>
Spec: [spec](spec.md)

### task-01-<slug>: <what is true when it is done>

- Acceptance:
  - <a criterion, word for word, with its (no-change) if it has one>
- Spec section: [<Section>](spec.md#<anchor>); constants: <NAME (new), NAME, or none>
- Tests: new in `<file>`: test_<behavior>_<condition>, …. Changed in `<file>`: <test> (<what changes>)
- Documentation to update: <file in docs/documentation/, or new file: …>
- Status: To do
- Depends on: <task ids, or none>
- Code files: <the files it touches>
```

- **Acceptance** is copied word for word. It is the one part of the spec a task repeats, because it is what done means.
- **Constants** names every constant of the spec the task adds or reads. The run reads only its own section, so a constant no task names gets another name, or is never made. The build does not start until each one marked `(new)` is named.
- **Tests** names one test for each criterion, and every existing test the task must change. A task that changes any other test is blocked, so look for them: search the tests for each name the task removes, renames, or changes; for each folder it adds files to; and, when a listed test needs a helper or a shared value of its file changed, for every other test that uses it: `python .claude/workflow affected-tests <file> <name>` lists them.
- **Status** is `To do`.

## No task with nothing to build

Go through the tasks in order; when the spec changed, only the ones you added or updated. When earlier work already meets a criterion, move it, with its test, to the task that does. When the code already meets one, the spec should mark it `(no-change)`; if it does not, stop and say so. A task left with nothing is deleted, and its id taken out of every Depends on.

## Tasks for a spec that changed

Slice the whole spec again, and compare by section and criteria, not by prose.

- **The same:** leave the task as it is.
- **Changed, and the task is Done:** add a new task with the new criteria. A Done task is never opened again: its work is committed.
- **Changed, and it is not Done:** update its criteria, tests, documents, and files in place. It keeps its id and its Status.
- **New:** add a task with the next number, where it must be built. Numbers are never changed.
- **Gone, and not Done:** remove the task. **Gone, and Done:** keep it, and add `- Found: <the code it left, and that its section is gone>`, so that the user decides about it.

Edit the file; do not write it anew.

## When the user invokes it at the stage Build

Change nothing. Compare the criteria of the spec and the tasks word for word, in both directions, and report every difference. Each goes back to `/user-review` as a major change, so that the tasks are derived again.

## Check, then stop

Every section has its tasks, and nothing out of scope has one. Every field is there. Every Spec section link leads to a heading that exists. Every criterion and every new constant is in a task. Every id under Depends on is a task in the list, and no task depends on itself, directly or through others. The pipeline moves to the next stage; you do not.
