---
name: review-build
model: opus
description: "The checklist and the triage of the review of a built feature. Read by the pipeline's reviewer and triage runs, never invoked. Not for reviewing a spec or documentation, or for fixing."
user-invocable: false
---

# review-build

Checks what was built against what was asked, before the user tries it. `.claude/workflow/reviewing.md` holds how a run goes; this holds what to check.

**What to read:** `.workflow/tasks.md` and `.workflow/spec.md`; the feature document: what it wants and rules out, its rules, and what it calls done, under whatever headings; the conventions; the diff against the milestone branch, with every changed file in full; the documentation the tasks name; and the index of `docs/decisions.md`, then every entry the diff touches. Search that file for the name of each system, constant, and behavior that changed: a rule set for all of something binds the new one too. Then search the code, the tests, and `docs/` for whatever uses a name the feature added, changed, or removed, and read those places too, in the diff or not.

Run the whole suite once (`python .claude/workflow test`, with a timeout of ten minutes) and `lint` on the changed files. Then search `artifacts/tests.log` for errors and warnings, also when the suite is green. Those this feature introduced are findings (`git blame` says which), but not an error that a test provokes on purpose.

A pick in the spec wins over the feature document, and a stale line there is never a finding.

**Blocking:** code that does not do what the spec, a pick, or a decision says; a criterion no test proves; something nobody asked for; a document that is wrong; a broken convention; a missing test that matters (see `reviewing.md`).

## Checklist

First trace it. Match every criterion to its test, and read that test: does it set up the Given, do the When, and check the Then with the numbers it states? Match every rule, edge case, and constant of the spec to the code that does it. Match every changed file to a task.

**1. Is every criterion proven?**

- the suite is red, or ran no tests;
- a criterion has no test, or its test would stay green if the behavior broke: it asserts something weaker, never reaches the event, or checks a value it set itself;
- a `(no-change)` criterion has nothing that could fail;
- a timed criterion is tested exactly at its limit, where rounding decides, and not clearly past it;
- an existing test was changed that the spec does not list, or not the way it says, or one it says to change was not;
- behavior beyond the criteria has no test: a guard, a refusal, the same rule in a second class. Read each new branch, and each line the documentation gained.

**2. Does the code do what was decided?**

- it differs from the spec: a rule, an edge case, a missing input, a constant's name or value;
- it breaks a decision, a rule of the feature document that no pick replaces, or a rule that holds for every section (where time comes from, parents, coordinates): search all the new code for that, not only where you expect it;
- the spec, often after feedback, contradicts a decision or a rule of the feature document, and no pick says that it replaces it: that is a question for the user;
- a side path gets around a rule: find every way to reach the behavior, not only the main one;
- something that worked before changed without a pick or a decision, or something still reads what was removed, or what now means something else;
- a state it can reach and never leave, today;
- a call, a property, or an event whose arguments, type, or timing differ from what the code using it assumes;
- a limitation the feature added to the documentation that the spec or a decision rules out, or that a user would simply call a fault. The prompt lists the ones that were added. Each is an item of its own: search the decisions for what it is about (for "a renamed file keeps its old thumbnail": file, thumbnail, rename), and quote what you find. The fault is in the code, not in the line.

**3. Was only what was asked for built?**

- code no section asks for, or that the feature lists as out;
- an invented name, system, or story;
- feedback in a task that did not reach the code, the spec, or the criteria;
- a done criterion of the feature that nothing builds, or that is met only with another number than the feature gives, unless that number is a placeholder or a pick changed it;
- a changed file no task names, or a file a task names that nobody touched, unless it is generated;
- a Done task whose criteria contradict the spec as it is now;
- a fault recorded as `- Found:` that no one has decided on is not a finding: the user will.

**4. Will the next feature build well on it?**

- lint, or a new error or warning in the test log;
- a broken convention: quote it;
- a value to tune written into the code;
- one rule in two places that must stay the same;
- code nothing uses any more;
- a comment that says what the code does not do.

**5. Do the documents say what is true?** When the document is right and the code breaks it, the finding is about the code.

- a value, a behavior, or a count the code no longer has: search `docs/` for every name and value that changed;
- a "not yet" that has been built, or a line that says a system has no document when it has one;
- a file or a test missing from a system's lists.

The relationships and the build order in `docs/system-map.md` are rebuilt later. They are not a finding.

## Triage

Apply an accepted finding as a fix task, as `reviewing.md` describes. One that needs a pick, a decision, or a change to the feature is a question. So is a pick marked as a decision that the decisions file does not hold: no run may record one, and `user-review` does it when the user says so.
