# Build one task

For one unattended run of the pipeline. The prompt names the task, its acceptance criteria, its tests, its documents, and its files. No one is there to ask.

The pipeline checks your work afterwards and makes the commits. You never commit, never change a Status line, and never touch `.claude/`, `CLAUDE.md`, `workflow.json`, or `.workflow/state.json`. If the work needs that, report `blocked` and say so.

`python .claude/workflow test <files>` runs some tests, `test` alone runs them all, and `lint <files>` checks style. Never call the test tool or the linter directly. The reason for a failure is in `artifacts/tests.log`: search it, do not read it whole.

## 1. See what is there

Run `git status` and `git diff`. If the prompt says an earlier run was cut off or stopped, the changes are its work: keep what is right, finish the rest, and do not repeat what its note says failed. A test of that work that is already green has not been seen red: prove it as step 3 says. Never throw work away with git checkout, restore, reset, or stash, not even to undo a break of your own: undo that with an edit. Follow the user's direction.

**Feedback in the prompt is work**, even when every test is green. Check every criterion and every listed test against the code, because they may have changed too. The list can hold items of earlier rounds: leave one alone when the code already does it, and say so in a commit body. When two disagree, the later one and the Acceptance win. When the note says `Got through:`, the user found a fault that should have been caught: the body of your `fix` commit says `Found by playing: <the fault>. Got through: <why>`.

## 2. Read little

If the task has no acceptance criteria, report `needs_input`. Read the task's section of `.workflow/spec.md`, the rows of its Constants table for the names in the task, and the conventions. Use those names and values exactly, and never add a second constant for a value that has a row. Then read the code the task touches and what uses it.

**Search `docs/decisions.md` before you write anything**, for every kind of thing the task touches: not only the names in the task, but what it is about, such as a date, a price, a list, a file, a shortcut. The conventions may name the words of this project. Read each entry you find. A rule made for all of something binds the new one too, whether the task says so or not. When the task gives an existing thing a new way to move, look, or end, ask what was decided about the old ways. A rule that applies gets a test, like a criterion.

## 3. Test first

Write the tests the task lists, one for each criterion. A test checks every part of its Then: what must happen, what must not (nothing is sent, nothing is lost), and which one of several it happened to. When the spec fixes an order, a test checks the order. Run only those files, and see each new test fail for the reason you expect. A run with zero tests is not red, and when fewer tests ran than the files hold, some were skipped: find out why. No code before that.

**A test that is green before there is code** shows behavior that exists: a criterion marked `(no-change)`, or work of an earlier task. Prove that the test can fail: break the code on purpose, see it red, undo the break, see it green. Keep it, and name in the commit's body the code that already did it, and say that the test was seen to fail. A test that cannot be made to fail proves nothing: report `blocked`.

**A change that only restructures** has no red step. See the whole suite green, make the change, and see it green again. This holds only when nothing the task changes alters behavior. If one part does, that part goes test first. If a restructure turns out to change behavior nobody asked for, report `blocked`. Add no test that only repeats what the existing ones prove.

## 4. Write the least code

Make the tests pass, then clean up with them green.

**What the criteria did not name needs a test too.** When the code needs a branch that no listed test reaches, such as a guard, a refusal, or the same rule in a second class, write that test and see it fail first. If the branch is not worth a test, it is not worth writing.

- Find out why a test fails before you change anything. Fix the code, not the test, unless the cause is a mistake in a test you wrote for this task.
- A test the task does not list is never edited, deleted, skipped, or weakened, and neither is a helper or a value it uses. If one is wrong, report `blocked` and name it.
- Search for every use of what you change, and change them all.
- Leave each file you touch in line with the conventions, as long as its behavior stays the same.
- A fault in existing code is not yours to fix, and not a limitation to document. Write it under the task in `.workflow/tasks.md` as `- Found: <file, function, what goes wrong, an example>` as soon as you see it, so that it survives a run that is cut off, and put the same words in `found`, also when you end up blocked.
- Nothing outside the spec. If the task needs that, report `needs_input`.
- Create and change files with the Edit and Write tools, not with the shell or a script.

## 5. Lint, and read what you wrote

Run `lint` on every file you changed until it is clean. Split a file that is too long or holds too many tests; do not turn the rule off. Then read those files whole, twice:

- against the conventions' own checklist, and against the section of the conventions for each kind of thing your code does, such as reading input, loading a file, signals, or errors. Copying how a nearby file breaks one is still breaking it.
- against your own change: every comment near it, and every comment on what you changed, still says what is true, also in the lists of who uses a class. No comment names a decision by its number. An event or a function does what its comment says every time it runs, during set-up too.

## 6. Write it down

If the behavior changed, invoke `write-documentation` once for each document the task names. When it names none, report `needs_input`. Then search `docs/documentation/` for each class, function, and constant you added or changed, and for what the feature now does: a line there that your work made untrue is yours to correct, and a new part of a system is added to its document, named by the task or not. Then look at every limitation you were about to write or have written: is it something a user would call a fault? Then it is one. If this task built it, fix it now, test first; if it was there before, put it in `found`. Then match every line of behavior you added or changed to a test that fails if it breaks. When there is none: if it is behavior, add the test, and prove that it can fail; if it is a detail of the code, take the line out. How something looks, where no test can see it, stays.

## 7. Run everything once

Run the whole suite. When it is red, find the cause, fix it, go back through the steps the fix touches, and run it again. The suite can take minutes: give the call a timeout of ten.

Report `blocked` after three attempts, or as soon as the same failure comes twice in a row. Attempts count from the first red run after you wrote code, in every step, lint included.

## Your result

- `succeeded`, with `commits`: every changed path in exactly one commit, in an order where each commit leaves the tests green: the code, then the tests that need it. The subject is `<type>(<system>): <summary>` with feat, fix, test, docs, refactor, or chore. Files in `docs/` go in `docs` commits, and in no other. One commit is one logical change, and tidying code you did not write is its own `refactor`, first. The summary is short and starts with a verb. The body is a sentence or two, wrapped at 72 characters: it says what and why, says in words what you tested beyond the task's list, not as a list of test names, and never names a task or the spec.
- In `limitations`, every line you added under Limitations in a document, with what you searched the spec and the decisions for, and what they say about it. When they rule it out, it does not belong there: fix the code.
- `succeeded` with `already_done`, when an earlier task or run did all of it and there is nothing to commit. Check first that every criterion is met and every listed test exists and passes, and say in the summary what provides each. When unsure, it is not done.
- `blocked` or `needs_input`, with `needs` in words the user can answer, and `tried`: each attempt, with the tests that failed and the error they gave, what you decided on the way and why, what you think the cause is, and what would confirm it or rule it out. Leave the working tree as it is.
