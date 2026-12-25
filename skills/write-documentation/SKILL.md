---
name: write-documentation
model: sonnet
description: "Writes or updates the document of one system in docs/documentation/ from the code. Use when a task run dispatches it after building. Not for plans, decisions, tutorials, or the system map's relationships."
user-invocable: false
---

# write-documentation

Say what one system does, as it is now. A system is a set of rules that work together, not a folder. One document each, named after it in lower case with hyphens: `docs/documentation/password-reset.md`.

Read the document if it exists, the code the task changed, and `docs/system-map.md`. Write what the code does. The spec says only what was planned. In a document that exists, check every line under Limitations and placeholders and Stubs and fakes against the code of today, whoever built it, and take out or correct each one that is no longer true.

```markdown
# <System>

Last modified: <today>

## Summary
<One paragraph that stands alone: what it does, as its user or another system sees it.>

## Behavior
- <One rule: what happens, when, with what value and unit.>

## Constants
- `NAME` = <value> <unit>, in `<file>`. <PLACEHOLDER: what would decide it.>

## Files
- `<file>`: <what it does for this system, in one sentence.>

## Dependencies
- [<System>](<system>.md): <what this system needs from it.>

## Limitations and placeholders
- <What it does not do yet, and what would decide it.>

## Stubs and fakes
- <What is not real yet, and what it stands in for.>

## Tests
- `<test file>`
```

- Edit in place, and change only what the task changed: the headings, the order, and the punctuation of the rest stay as they are, like in the other documents. Every section stays, and an empty one says `None.`
- Give a value whole, as the code has it, with its unit: a color with its transparency too.
- Say what happens to something already under way when the state around it changes, such as an upload that is running when its folder is deleted. Check a rule that says "each" or "always" against every guard in the code.
- A rule someone could break needs a test. The task run checks that after you.
- Link a rule to the decision behind it: `([decision](../decisions.md#its-title))`. Do not repeat the reason.
- **A limitation is never a fault in disguise.** Before you write one, search the spec and the decisions for it. When either rules the behavior out, it is a bug: fix it if this task built it, or report it as found.
- Mark a constant PLACEHOLDER only when its value is a guess, and list it under Limitations and placeholders too, with what would decide it or when.
- Do not write down what depends on this system: the system map derives it.
- A dependency whose document does not exist yet is named in plain text, and says so.
- One word for each thing, the same in every document. Never name the spec or a task.
- No code, no story, no how-to. One fact lives in one document; the others link to it.
- Over 150 lines it has become two systems. Split it, and fix the links. When two systems become one, one document stays, and links to the other lead there.

A new document gets a line under Systems in `docs/system-map.md`; a deleted one loses its line and every link to it. Set the map's `Last modified` when you change it, and leave its other sections alone.

Then read the document once against these rules, and fix what fails.
