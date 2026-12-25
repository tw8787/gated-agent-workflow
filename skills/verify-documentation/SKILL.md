---
name: verify-documentation
model: opus
description: "Brings the documents of a finished feature together: removes limitations that were built since, checks lists and links, and rebuilds the system map. Run by the pipeline at the Documentation stage. Not for writing a system's document or for the review that follows."
user-invocable: false
---

# verify-documentation

Many runs wrote the documents, each seeing its own part. Look at them together, once, before the review.

Read `.workflow/spec.md`, `.workflow/tasks.md`, `docs/system-map.md`, and the documents. Read of the code what you need to confirm a line. The feature branch must be checked out.

## 1. What was built since

Earlier tasks write limitations that later ones make untrue. For every "not yet", stub, or limitation in the documents the feature changed, look at the code. When it is done, remove the line or say what is still missing. Then search the limitations and stubs of all other documents for what this feature built, and correct those that are no longer true.

## 2. Lists and links

For each document the feature changed:

- it has the form `write-documentation` gives (read it), and is under 150 lines: one system, a summary that stands alone, one rule for each bullet with its units, guesses marked, no code and no reasons;
- each file it lists exists, and each code and test file of the system is listed;
- each dependency is one the code really has, and none is missing;
- each link, there and in the system map and the milestone document, leads to a file and a heading that exist. Feature documents are left alone.

In all other documents, check the links, and that every code and test file they list still exists. When a system is gone from the code, delete its document and every link to it. Every document a task names exists, and every system the spec built has one.

Fix what is a matter of a list or a link. What a document says about behavior is not yours to rewrite, and neither is a document that is missing. Put everything you do not fix in `problems`, faults of form included, one entry each with its document, however many there are: the review takes them from there. A document over 150 lines is one too: it must be split.

## 3. The system map

Rebuild Relationships from the Dependencies of all documents. Add what this feature built to Build order, under its milestone and feature. Correct each line under Systems that this feature made untrue. Every document has a line there, and every line a document, or the words "Not yet built, no document". These sections are rebuilt here and nowhere else. The map keeps this form:

```markdown
## Systems
- [<System>](documentation/<system>.md): <what it does, in one line>

## Relationships
- <System> depends on <System>, <System>.

## Build order
- <Milestone> / <feature>: <systems, in the order they were built>
```

If it has a `Last modified` line, set it to today.

## 4. Commit

Two commits at most: the documents, as `docs(documentation): <what changed>`, then the map, as `docs(system-map): Update the system map`. Use `python .claude/workflow commit`. If nothing changed, commit nothing.
