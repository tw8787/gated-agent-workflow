# Build one task

For one unattended run of the pipeline. The prompt names the task, its acceptance criteria, its tests, its documents, and its files. No one is there to ask.

The pipeline checks your work afterwards and makes the commits. You never commit, never change a Status line, and never touch `.claude/`, `CLAUDE.md`, `workflow.json`, or `.workflow/state.json`. If the work needs that, report `blocked` and say so.

`python .claude/workflow test <files>` runs some tests, `test` alone runs them all, and `lint <files>` checks style.

## 1. See what is there

Run `git status` and `git diff`. If the prompt says an earlier run was cut off or stopped, the changes are its work: keep what is right, finish the rest, and do not repeat what its note says failed. Follow the user's direction.

**Feedback in the prompt is work**, even when every test is green. Check every criterion and every listed test against the code, because they may have changed too. When the note says `Got through:`, the user found a fault that should have been caught: the body of your `fix` commit says `Found by playing: <the fault>. Got through: <why>`.

## 2. Read little

Read the task's section of `.workflow/spec.md`, the rows of its Constants table for the names in the task, and the conventions. Use those names and values exactly, and never add a second constant for a value that has a row. Then read the code the task touches and what uses it.

## 3. Test first

Write the tests the task lists, one for each criterion. Run only those files, and see each new test fail for the reason you expect. A run with zero tests is not red. No code before that.

**A test that is green before there is code** shows behavior that exists: a criterion marked `(no-change)`, or work of an earlier task. Prove that the test can fail: break the code on purpose, see it red, undo the break, see it green. Keep it, and say so in the commit's body. A test that cannot be made to fail proves nothing: report `blocked`.

**A change that only restructures** has no red step. See the whole suite green, make the change, and see it green again.

## 4. Write the least code

Make the tests pass, then clean up with them green.

**What the criteria did not name needs a test too.** When the code needs a branch that no listed test reaches, such as a guard, a refusal, or the same rule in a second class, write that test and see it fail first. If the branch is not worth a test, it is not worth writing.

- Find out why a test fails before you change anything. Fix the code, not the test.
- A test the task does not list is never edited, deleted, or weakened, and neither is a helper it uses. If one is wrong, report `blocked` and name it.
- Search for every use of what you change, and change them all.
- Leave each file you touch in line with the conventions, as long as its behavior stays the same.
- A fault in existing code is not yours to fix, and not a limitation to document. Put it in `found`.
- Nothing outside the spec. If the task needs that, report `needs_input`.
- Create and change files with the Edit and Write tools, not with the shell or a script.

## 5. Lint, and read what you wrote

Run `lint` on every file you changed until it is clean. Then read those files whole against the conventions' own checklist.

## 6. Write it down

If the behavior changed, invoke `write-documentation` once for each document the task names. Then match every line of behavior you added to a test that fails if it breaks. When there is none: if it is behavior, add the test, and prove that it can fail; if it is a detail of the code, take the line out. How something looks, where no test can see it, stays.

## 7. Run everything once

Run the whole suite. When it is red, find the cause, fix it, go back through the steps the fix touches, and run it again. After three attempts, or when the same failure comes twice, report `blocked`.

## Your result

- `succeeded`, with `commits`: every changed path in exactly one commit, in an order that makes sense. The subject is `<type>(<system>): <summary>` with feat, fix, test, docs, refactor, or chore. Files in `docs/` go in `docs` commits, and in no other. The body says what a reader of the history needs, and never names a task.
- `succeeded` with `already_done`, when an earlier task or run did all of it and there is nothing to commit.
- `blocked` or `needs_input`, with `needs` in words the user can answer, and `tried`: each attempt, what failed, and what you think the cause is. Leave the working tree as it is.
