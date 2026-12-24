---
name: review-build
model: opus
description: "The checklist and the triage of the review of a built feature. Read by the pipeline's reviewer and triage runs, never invoked. Not for reviewing a spec or documentation, or for fixing."
user-invocable: false
---

# review-build

Checks what was built against what was asked, before the user tries it. `.claude/workflow/reviewing.md` holds how a run goes; this holds what to check.

**What to read:** `.workflow/tasks.md` and `.workflow/spec.md`; the feature's scope lists and done criteria; the conventions; the diff against the milestone branch, with every changed file in full; the documentation the tasks name; and the index of `docs/decisions.md`, then every entry the diff touches. Search that file for the name of each system, constant, and behavior that changed: a rule set for all of something binds the new one too.

Run the whole suite once (`python .claude/workflow test`) and `lint` on the changed files.

A pick in the spec wins over the feature document, and a stale line there is never a finding.

**Blocking:** code that does not do what the spec, a pick, or a decision says; a criterion no test proves; something nobody asked for; a document that is wrong; a broken convention; a missing test that matters (see `reviewing.md`).

## Checklist

**1. Is every criterion proven?**

- the suite is red, or ran no tests;
- a criterion has no test, or its test would stay green if the behavior broke: it asserts something weaker, never reaches the event, or checks a value it set itself;
- a `(no-change)` criterion has nothing that could fail;
- an existing test was changed that the spec does not list, or not the way it says;
- behavior beyond the criteria has no test: a guard, a refusal, the same rule in a second class. Read each new branch, and each line the documentation gained.

**2. Does the code do what was decided?**

- it differs from the spec: a rule, an edge case, a missing input, a constant's name or value;
- it breaks a decision, or a rule that holds for every section;
- a side path gets around a rule: find every way to reach the behavior, not only the main one;
- something that worked before changed without a pick or a decision, or something still reads what was removed;
- a state it can reach and never leave, today;
- a call that does not fit what it calls;
- a limitation the feature added to the documentation that the spec or a decision rules out. The fault is in the code, not in the line.

**3. Was only what was asked for built?**

- code no section asks for, or that the feature lists as out;
- an invented name, system, or story;
- feedback in a task that did not reach the code, the spec, or the criteria;
- a done criterion of the feature that nothing builds;
- a fault recorded as `- Found:` that no one has decided on is not a finding: the user will.

**4. Will the next feature build well on it?**

- lint, or a new warning in the test run;
- a broken convention: quote it;
- a value to tune written into the code;
- one rule in two places that must stay the same;
- code nothing uses any more;
- a comment that says what the code does not do.

**5. Do the documents say what is true?**

- a value, a behavior, or a count the code no longer has: search `docs/` for every name and value that changed;
- a "not yet" that has been built;
- a file or a test missing from a system's lists.

The relationships and the build order in `docs/system-map.md` are rebuilt later. They are not a finding.

## Triage

Apply an accepted finding as a fix task, as `reviewing.md` describes. One that needs a pick, a decision, or a change to the feature is a question.
