# Example: splitting a bill

This folder contains the files produced for one small feature: a command that divides a restaurant bill, including the tip, to the cent. The project contained one function and one test at the start. The files are unchanged apart from their links.

The feature was built to test the workflow. The user's answers, approval, and feedback were supplied by the Claude session that ran the test.

| Step | Performed by | Time | Result |
|---|---|---|---|
| The [feature](feature.md) | the user | | Twenty lines, with the main question left open |
| `/plan-feature` | Claude and the user | 1 min | Claude asked who pays the cents that do not divide evenly and recommended an answer. It then wrote the [spec](spec.md), with 25 criteria |
| Review of the spec | 2 reviewers | 30 s | Clean |
| Approval | the user | | One [decision](decision.md) recorded |
| Write the tasks | 1 run | 48 s | Three [tasks](tasks.md), each with its tests named before any code |
| Build | 3 runs | 2 min 20 s | Each task was built test-first, verified, and committed |
| Review of the build | 2 reviewers, 1 triage | 40 s | One [finding](review-findings.json), accepted as [minor](review-verdicts.json): no fix task and no further round |
| `/user-review` | the user | 45 s | A line with the total was requested. The spec had excluded it, so it was classified as a change request |
| Build and review it | 2 runs | 50 s | One task was repeated, and only the change was reviewed |
| Accept, then verify and review the documentation | 4 runs | 2 min | The [document](documentation.md) was checked line by line against the code |
| `/close-feature` | 1 session | 17 s | The feature was merged and pushed, and its working files were deleted |

The total time was about ten minutes. The results are the [code](code/bill.py) and its [tests](code/test_bill.py).

The milestone was then released. `/release-check` took three minutes. It broke about 25 rules of the code deliberately, in a copy. The tests failed to detect two significant changes, and a test was added for each. It also reported one undecided case, a very large number of people.

## Commits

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

## Observations

- **The spec is longer than the code.** Most of it describes the handling of invalid input, which a build would otherwise have to invent.
- **The review found one gap.** Reversing the order of two checks did not cause any of the 49 tests to fail. The effect is limited to which of two error messages appears first, so the finding was recorded as minor.
- **The overhead is high for a feature of this size.** The workflow is intended for features with more tasks.
- **The example is simple.** No task was blocked, and no serious finding was reported.
