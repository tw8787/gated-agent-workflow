# One feature, from the first question to the commits

A small, real run: a command that splits a restaurant bill with its tip, to the cent. The project had one function and one test when it began. These are the files the run left, unchanged except for their links.

It was the trial of this version of the workflow. The person's part was played by the Claude session that was testing it: the answers, the approval, the feedback, and the acceptance. Everything else is what the workflow does.

| Step | Who | Time | Result |
|---|---|---|---|
| The [feature](feature.md) | written by hand | | Twenty lines, with the hard question left open |
| `/plan-feature` | Claude and the person | 1 min | Asked at once who pays the cents that do not divide, and recommended an answer. Then the [spec](spec.md), with 25 criteria |
| Review of the spec | 2 reviewers | 30 s | Clean |
| Approval | the person | | One [decision](decision.md) recorded |
| Slice it | 1 run | 48 s | Three [tasks](tasks.md), each with its tests named before any code |
| Build | 3 runs | 2 min 20 s | Tests first. Each task was checked by code, then committed |
| Review of the build | 2 reviewers, 1 triage | 40 s | One [finding](review-findings.json), accepted as [minor](review-verdicts.json): no fix task and no further round |
| `/user-review` | the person | 45 s | "I also want a line with the total." The spec had left it out on purpose, so it became a change request |
| Build and review it | 2 runs | 50 s | One task done again, and only the change reviewed |
| Accept, check the documents, review them | 4 runs | 2 min | The [document](documentation.md) checked line by line against the code |
| `/close-feature` | 1 session | 17 s | Merged, pushed, and cleaned up |

About ten minutes of work. The [code](code/bill.py) and its [tests](code/test_bill.py) are what came out.

The milestone was then released. `/release-check` took three minutes: it broke about 25 rules of the code on purpose, in a copy. The tests missed two breaks that mattered, and got a test for each. It also asked what should happen with an absurd number of people, which nobody had decided.

## The history it made

```
docs(feature): Add feature-01-split-with-a-tip
docs(decisions): Record the decisions of feature-01-split-with-a-tip
feat(bill-splitting): Split a bill and its tip into whole cents
docs(bill-splitting): Document how a bill is split
feat(bill-splitting): Print each person's share from the command line
docs(bill-splitting): Document the command
feat(bill-splitting): Refuse bad input to the command
docs(bill-splitting): Document how the command refuses bad input
feat(bill-splitting): Print the total with the tip after the shares
docs(bill-splitting): Document the total line of the command
docs(system-map): Update the system map
```

## Worth a look

- **The spec is longer than the code.** Most of it is what happens when something is wrong, which is what a build would otherwise invent.
- **The finding.** The reviewer changed the order of two checks in memory, and all 49 tests still passed. That is a real gap, and it does not matter much: someone who types two wrong values hears about the other one first. So it was written down and left.
- **What a small feature costs.** For something this size, a person with Claude Code would have been faster. The workflow pays off when a feature has twenty tasks and you want to be somewhere else.

## What it does not show

It is an easy feature with nothing around it to break. No task was blocked, no review found anything serious, and nobody disagreed about anything.
