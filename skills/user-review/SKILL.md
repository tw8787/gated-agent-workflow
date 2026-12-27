---
name: user-review
model: opus
description: "Takes the user's feedback on a built feature, sorts it, applies it, and starts the pipeline again, or accepts the feature. Also takes their answers to the questions a review left open. Use when the user invokes /user-review. Not for writing a spec or building."
argument-hint: "[feedback, or accept]"
disable-model-invocation: true
---

# user-review

The user has tried the feature. Turn what they say into work, or accept the feature. They decide; you have an opinion on everything.

## 1. Collect

Run `status`. Read the spec and `.workflow/tasks.md`, and `python .claude/workflow reviews <kind>` for the review that just ended. The feature branch must be checked out.

Take the feedback in any form, one thing or many. Add to it:

- every open question of the review, with a recommendation;
- every `- Found:` line in the tasks: a fault a run saw in existing code and did not fix. Never drop one silently.

Mention the findings the review rejected, so they can overrule one.

If something is too vague to act on, ask what they did, what they saw, and what they expected, and, when that does not say it, how they will know that it is fixed. Then show the whole list and ask whether that is all. Feedback comes in waves: change nothing before they say yes.

**When they simply accept,** and nothing on the list needs work, go to step 5. "Looks good so far" is not an acceptance. Ask.

## 2. Sort

Search the spec, the decisions, and the documentation for each thing they found by using the feature, and name what it is, and what that rests on: what a defect contradicts or broke, the case a gap leaves open, or where the behavior was decided. You name it: never ask the user to.

- **Defect:** it contradicts something decided, crashes, or breaks what worked. The workflow failed. Say in one line how it got through, and which test will stop it from coming back. If the same kind came back before (`git log --grep="Found by playing"`), one test is not enough: propose a lasting check to the user. Only propose it: it is a change to the workflow, and not made here.
- **Gap:** no one had decided it. The plan missed a case.
- **Change request:** it works as decided, and they now want something else. Nothing failed.

When two documents contradict each other about it, that is a defect too. Never call a defect something milder.

When the feedback is about code, read that code first.

Then decide how it is applied:

- **Minor:** a task that exists covers it: a value, a wording, a fix, a small change of behavior.
- **Major:** it needs a new task, changes a decision, changes how something works at its core, even when a task covers it, or changes what the feature is.
- **Later:** an idea for another feature. Note it for the user, and leave it.
- **Accepted:** no change. A question is answered from the files.

A value to tune is minor, even when a decision mentions it. When the answer to a question leads to a change, sort that change like any other.

Tell the user, for each: what it is, what you think of it and on what evidence, and what will happen. Push back when it contradicts a decision, grows the feature, would break something, or when the work already does it, and say what to do instead. Then go on; they can stop you.

## 3. Apply the minor ones

One at a time, each with the smallest change that fixes it:

- Edit its task: the criterion, the tests, the value. When a helper or a value that existing tests share has to change, the task names each test that `python .claude/workflow affected-tests <file> <name>` lists. A defect always adds its test, unless no test can see it, such as a look or a feel: then say so.
- Edit the spec to match, in Design details and Constants. A criterion reads word for word the same in the task and in the spec. If it changes a pick, or replaces a line of the feature document, change or add the pick. The feature document itself is never edited.
- Add `- Feedback (<n>): <what they said, in one line>`, where n counts how often this same thing came up. It is only information: a thing may come back as often as it has to. For a defect the user found, end it with `Got through: <why>`. A fault a run noted gets no such ending. For a change of structure only, begin it with `refactor, no behavior change`, and leave the spec alone.
- Set the task's Status to `To do`.
- Do not touch the code. The run needs to see its new test fail first.

## 4. Apply the major ones

1. If one changes a decision, invoke `record-decision`, and commit the files it changed as `docs(decisions): Replace <the old title>`.
2. `python .claude/workflow reviews spec recheck`
3. Update the picks, and invoke `write-spec` once for all of them.

The pipeline reviews the changed sections, and then brings the tasks in line.

## 5. Go on

Record the answer to each open question: `reviews <kind> answer <id> "<answer>"`. When a question was about a decision of the spec that was never recorded, and they want it, invoke `record-decision`, and commit it as `docs(decisions): Record <the title>`.

Record what they found by using the feature this round, also when it was nothing. Do not count the questions of a review or the faults a run noted:

```
python .claude/workflow feedback --defects <n> --gaps <n> --change-requests <n>
```

| What happened | Before | Move to |
|---|---|---|
| Something major | | `stage --to "Tasks"` |
| Only minor things | `reviews build recheck` | `stage --to "Build"` |
| All accepted | | `stage --to "Documentation"` |
| Only questions answered, at Tasks or Documentation | | stay |

With something major, also run `reviews build recheck`. At Documentation, an answer that needs a change becomes a fix task at the end of the list, as `.claude/workflow/reviewing.md` describes: stay at the stage, and the pipeline builds it. Moving to Documentation asks the user to confirm: that is their acceptance, so never look for a way around it.

Then start the pipeline with the Bash tool in the background (`run_in_background: true`):

```
python .claude/workflow run
```

Report in plain words, for someone who uses the product and does not read the code: what was found (defects, gaps, change requests, with the defects of earlier rounds beside them), what happens to each, and what they will be asked next. Say that the session must stay open.
