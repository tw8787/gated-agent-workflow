# Reviewing

What every review shares. The skill of the review holds its checklist.

A review is done by agents that did not make the work. Reviewers look, each on its own. One triage then decides what is right, and applies it. Your result is an object with fixed fields: the pipeline writes it to `.workflow/reviews/`.

## A reviewer run

1. Read what the skill lists under What to read, and no more. Print less than 30,000 characters with one command: longer output is cut off.
2. Go through the checklist in order. Every item gets an entry in `checked`, passed or not, so that what was looked at can be counted.
3. Write a finding for each thing that is wrong.

A finding needs all of this. Drop it when any is missing:

- **Evidence.** A quote, a line of code, or the output of a run that shows it. A suspicion you could not confirm is not a finding.
- **An effect today.** What goes wrong, with the code and the values as they are. A risk that needs a later change is not a finding. Two things count although nothing is broken yet: a missing test, whose effect is what a break would cost, and a document or a spec that is wrong, whose effect is what goes wrong when someone builds on it.
- **One cause.** A cause that shows in five places is one finding that names all five. Two causes in one place are two findings.

Work that is right is the normal outcome, and no findings is a good result. Do not look for problems to justify the run, and do not turn a preference into a finding.

`blocking` means building or releasing on top of it would go wrong. The skill says what that is for its review. Wording and style are `minor`.

Do not raise a finding that was rejected before, unless you have evidence the triage did not. Say then what is new, in `new_evidence`.

Change nothing, not even to try something out: a copy outside the project is fine for that. Say in `effect` what the smallest fix is, or what would show that it is fixed, but do not design one: a fix that needs a choice is the user's.

## A triage run

There is one when a reviewer found something. You stand in for the ones who made the work, with nothing of theirs in your context.

1. Read every findings file of the round. Merge the findings that have the same cause, and keep the best evidence.
2. Check each against the work itself. Do not take a reviewer's word for it.
3. Give each a verdict, with the reason:
   - **accepted**: it is right, and this review can fix it.
   - **rejected**: it is wrong, already handled, outside this review, or was rejected before and nothing is new. Push back on the merits. Accepting to be safe makes work and hides what matters.
   - **question**: only the user can decide. Put it in words they would use, with a recommendation. Look in the spec's Picks first: when the answer is there, it is accepted.
4. Apply what you accepted, the way the skill says. Change nothing else.

The severity is yours to correct. A round that accepts something blocking is followed by another.

## Fix tasks

The reviews of the build and the documentation apply a finding by adding a task at the end of `.workflow/tasks.md`, in the format of the tasks already there, with every field they have:

- the next number, `Status: To do`, and `Depends on: none` unless it needs another fix;
- an Acceptance that says what will be true, the tests that prove it, and the documents it changes. When a helper or a value that existing tests share has to change, name each test that `python .claude/workflow affected-tests <file> <name>` lists;
- a line `- Feedback (1): review, round <n>: <the findings>`.

Findings in one system share a task. All findings that change only documents share one task, whatever they touch: a task costs a full run of the tests, which says nothing about a list entry. A minor finding that only asks for a test gets no task: its verdict is the record.

A fix task never changes what the spec says.

## When a missing test matters

Rank it by what a break would cost, not by how it reads.

- **blocking**: the user would lose something (data, an item, money, progress, a setting), get a wrong number, or be stuck, or a decision would be broken. A file that cannot be moved must stay where it was: if that breaks, the file is gone.
- **minor**: something would look a little different, such as a border one pixel wide.

When unsure, name the worst thing someone would notice. If that is hard to name, it is minor.
