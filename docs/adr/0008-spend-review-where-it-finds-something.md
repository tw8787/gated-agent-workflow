# 8. Spend review where it finds something

Status: accepted, 2026-12-24. Refines [record 3](0003-fresh-reviewers-and-a-triage.md).

## Context

One feature was watched from planning to close. Its reviews caught real mistakes, and the effort was spread badly:

- Each documentation reviewer read all 51 documents, because nearly every system depends on a changed one. The feature had changed 24. The 27 others produced no findings.
- Every documented behavior without a test counted as blocking, from an item that could be lost to the width of a border. That gave 38 blocking findings and 19 fix tasks. None of the new tests found a bug.
- Seven of those tasks changed only documents. Each had its own run and its own full suite.
- In the first round the two reviewers found different problems. In later rounds, which check only what changed, both found the same ones or none.

## Decision

- **Depth follows the change.** A document the feature changed is checked in full. Elsewhere, only the lines that name something that changed are checked.
- **A missing test is ranked by what a break would cost.** Blocking: the player loses something, a combat number changes, the player is stuck, or a decision is broken. A drop the game cannot place must leave the item in its slot: without a test, that is blocking. Minor: something looks a little different, such as a 1 px border. Minor ones are recorded and get no task.
- **Two reviewers for a first look, one for a recheck.** The settings can change both.
- **Findings that change only documents share one fix task.**
- **A task tests the behavior it adds, not only the criteria it was given.** So most of these gaps close before the user plays.

## Alternatives

- **Keep every check at full depth.** The safest on paper, but a reviewer that reads twice as much checks each line less closely.
- **Drop the documentation review.** It found documents that were wrong, and later plans trust them.

## Consequences

- A mistake in an unrelated document stays until a feature touches it, or the release check reads all of them.
- One reviewer can miss what a second would have seen in a recheck. This rests on one feature, so it is worth another look after a few more.
- Some details of appearance have no test. Playing the feature is the check for those.
