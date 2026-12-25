---
name: review-documentation
model: opus
description: "The checklist and the triage of the review of a feature's documentation against the code and the tests. Read by the pipeline's reviewer and triage runs, never invoked. Not for style, or for reviewing code."
user-invocable: false
---

# review-documentation

Checks that the documents of the feature say what the code does. Later plans and builds trust them. `.claude/workflow/reviewing.md` holds how a run goes; this holds what to check.

**The code is the truth.** A finding never asks for a change to the code.

**What to read:** `.workflow/tasks.md`, for the documents the feature changed; those documents; the code and test files each one lists; and the diff against the milestone branch. Of `docs/decisions.md`, only the entries a document links, and only to understand a line and to rank a missing test: never judge the document against them.

**Blocking:** a missing or a wrong statement, and an untested one that matters (see `reviewing.md`).

## Checklist

**The documents the feature changed.** One item for each line under Behavior and Constants, and one for each document:

- **Missing:** a system that was built has no document, or the code does something that can be observed, and no line says so. A detail inside the code is not behavior, and neither is what another system's document should say.
- **Wrong:** the code contradicts the line: another value, another condition, something gone, a wrong unit.
- **Untested** (behavior only): no test would fail if it broke. A test that only repeats a constant proves nothing.

**Lines elsewhere that name a change.** List the names and the values the feature changed or removed, and search the other documents for them. Each line you find is one item, with one question: is it still true? Do not read those documents whole, or the code behind their other lines. Nothing there changed.

**What the verifying run noted.** The prompt lists it. Each problem there is one item, and a finding when it is true.

Beyond that, lists, links, and wording are not part of this. From round 2 on, check the lists and links in the documents that the fix tasks changed.

## Triage

Apply an accepted finding as a fix task, as `reviewing.md` describes. A missing or wrong statement is fixed in the document. An untested one gets a test, which must pass against the code as it is.

When that test would fail, the document and the code disagree about what is right: that is a question for the user.
