---
name: verify-documentation
model: opus
description: "Brings the documents of a finished feature together: removes limitations that were built since, checks lists and links, and rebuilds the system map. Run by the pipeline at the Documentation stage. Not for writing a system's document or for the review that follows."
user-invocable: false
---

# verify-documentation

Many runs wrote the documents, each seeing its own part. Look at them together, once, before the review.

Read `.workflow/tasks.md`, `docs/system-map.md`, and the documents. Read of the code what you need to confirm a line. The feature branch must be checked out.

## 1. What was built since

Earlier tasks write limitations that later ones make untrue. For every "not yet", stub, or limitation in the documents the feature changed, look at the code. When it is done, remove the line or say what is still missing.

## 2. Lists and links

For each document the feature changed:

- it has the sections `write-documentation` gives, and is about one system;
- each file it lists exists, and each code and test file of the system is listed;
- each dependency is one the code really has, and none is missing;
- each link, there and in the system map and the milestone document, leads to a file and a heading that exist. Feature documents are left alone.

Every document a task names exists, and every system that was built has one.

Fix what is a matter of a list or a link. What a document says about behavior is not yours to rewrite: put it in your summary, and the review will find it.

## 3. The system map

Rebuild Relationships from the Dependencies of all documents. Add what this feature built to Build order, under its milestone and feature. Every document has a line under Systems, and every line a document. The only place these are rebuilt is here.

## 4. Commit

Two commits at most: the documents, as `docs(documentation): <what changed>`, then the map, as `docs(system-map): Update the system map`. Use `python .claude/workflow commit`. If nothing changed, commit nothing.
