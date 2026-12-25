---
name: review-spec
model: opus
description: "The checklist and the triage of the review of a spec. Read by the pipeline's reviewer and triage runs, never invoked. Not for reviewing code or documentation."
user-invocable: false
---

# review-spec

Checks `.workflow/spec.md` before anyone builds from it. `.claude/workflow/reviewing.md` holds how a run goes; this holds what to check.

**What to read:** the spec, its Picks included; the feature document and the milestone document; the index of `docs/decisions.md`, then every entry the spec touches (search the file for each system, constant, and rule it changes); `docs/system-map.md`; the documentation of the systems it touches; and, of the code, only the parts it names, the files the documents of its systems list, and what reads them.

If the feature document or the milestone document is missing, report `blocked`. A pick is settled, and wins over the feature document. A stale line in the feature document is never a finding.

Evidence quotes the spec and what it conflicts with, or says that no source exists. For something that would break, it names the file and line that reads it.

**Blocking:** a contradiction, something that works today and would break, something nobody asked for, a criterion that cannot be tested, a gap a build run would have to fill by inventing, or a spec that is too long.

## Checklist

First trace the spec: for every scope bullet, section, and constant, note the pick, the feature line, the decision, or the document it comes from. Then list what the spec changes or removes (types, signatures, events, constants, the structure of a file or a scene, table entries, behavior the documents state), and search the code, the scenes and data files, and the tests for what reads each. For each one, write down for yourself: every place that reads it; every test that uses it or asserts the old behavior, test by test, and whether it passes unchanged; and what the spec says about each. A file named in an Existing test table is not enough: its expectation must cover every test in that file that breaks, also one that only calls a function the spec removes. For a spec, the effect of a finding is what goes wrong when it is built as written on the code of today.

**1. Does it contradict something?**

- a decision in force that it contradicts, or treats as still open, with no pick that says it replaces it;
- a link to a decision that is not in `docs/decisions.md`;
- a pick, or the feature document where no pick replaces it;
- behavior the documentation says is built, with no pick or decision behind the change;
- the code: a name, a signature, or an event with another shape than the spec assumes, or a name already used for something else. Check each thing the spec says that an existing part is, means, or does: it is wrong when the code differs, documented or not;
- a pick that changes a rule of the feature document or of a decision and does not say what it replaces;
- itself: one value or rule stated two ways.

**2. Does it break what works?**

- something reads a thing it changes or removes, and the spec does not say what happens to it;
- behavior that must stay has no criterion marked `(no-change)`;
- a criterion whose outcome is that nothing changes, also for a guard or a limit of the new behavior, is not marked `(no-change)`, or was left out because its test would pass before there is code;
- an existing test must change, and the spec does not name it and its new expectation. For each behavior the spec changes, search the tests for the ones that assert the old behavior, not only for the names it changes;
- a shared part changes for the others that use it, with no pick or decision that allows it.

**3. Is it all asked for?**

- a scope bullet, section, or constant with no source;
- something the feature lists as out;
- an invented name, system, or story;
- something in neither scope list that a section builds;
- work that reaches into a system the feature does not touch, with no pick or decision that allows it;
- the other way round: something the feature document asks for that the spec lost. Go through the feature document line by line, whatever its form: what it wants, its rules, its edge cases, and what it calls done. Find for each the section that builds it or the pick that replaces it. A rule for one case (what happens on a cancel, a refusal, or an end) is lost as easily as a whole feature. This is blocking.

**4. Can it be built and tested from the section alone?**

- a section with no criteria, or one that needs more than three tasks;
- a criterion that names nothing a test can read, uses a vague word with no number, leaves out the state it starts from or the event that triggers it, restates the behavior, or leaves a limit open so that two correct builds disagree;
- a criterion that covers more than its author meant, so that it cannot hold as written;
- something it relies on that is not in the code and that no section builds;
- a second path or copied logic, where it could use something the code already has;
- a rule that goes through cases and leaves one out: for an event, take every place, target, and state it can meet (released over a slot, over the rest of the interface, outside the window), and find what the spec says happens. "The rest is obvious" is a gap;
- a missing edge case: no input, an empty or full state, a value at its limit, a target that is gone;
- a number without a unit, or that is not in Constants;
- anything a build run would have to invent: a name, a signature, how time or chance or a reference reaches the code;
- an order that builds a section before one it needs;
- something under Try it that a test could prove;
- an open question, an assumption that does not say what would decide it and what changes if it is wrong, or two words for one thing (minor when it changes nothing that is built).

Minor: "should" where MUST or MAY is meant, code, a convention written out again, or a section that is missing, added, or out of order.

**5. Is it short enough?** Up to ten pages of prose, about 5,000 words without tables. Over that, the finding is to split the feature.

## Triage

Apply an accepted finding by editing the spec: the smallest change that resolves it, without opening a pick or a decision again. When the edit names or changes something that exists, search its readers and tests first, and name the tests that must change. A fix that breaks a test the spec does not list costs another round.

A finding that needs an answer the user has not given is a question, not an accept.
