---
name: write-spec
model: opus
description: "Writes the spec of a feature from the picks the user made, or updates it for a change they asked for. Use when plan-feature or user-review dispatches it. Not for interviewing the user, writing tasks, or building."
user-invocable: false
---

# write-spec

Write `.workflow/spec.md` for one feature, or change the parts of it that a decision of the user changes.

What to read: the spec, whose `## Picks` holds the user's answers; the feature document and the milestone document; the index of `docs/decisions.md` and the entries the feature touches; `docs/system-map.md`; and the conventions `workflow.json` names. A pick wins over the feature document. Before you write, add every answer to Picks that is missing, the small ones and the accepted assumptions too: the reviewers cannot see the conversation. A pick keeps the lines it has, and gets them when they are true: `Replaces the feature document: <the rule>`, `Replaces the decision: <its title>`, `Decision. Why: <the reason, and what was given up>. Rejected: <what someone would propose again, and why it lost>`.

Stop and say so when one of these is missing, or when a question that changes what is built is still open. A spec that guesses is worse than none.

## 1. Find what the change touches

List every existing thing the feature changes, replaces, or removes: a class, a function, a signal or event, a constant's value, a table, an input, a node or an element that other code holds or finds by its path, a rule the documentation states. Search the code and the tests for what reads each one. Put what you find in the section that causes it:

- Each reader that must change, or must keep working, and what happens to it. Behavior that must stay gets a criterion marked `(no-change)`.
- Each existing test that contradicts the new behavior or uses something the feature removes, by file and name, with its new expectation. A task may change only the tests it lists, so a test the spec does not name blocks the build.
- The names several sections share, with their file and signature. Separate runs build the sections, and would invent two.

## 2. Write it

With a draft, write the whole spec around the picks and take out the `Status: draft` line. Otherwise edit only what the change touches, its acceptance criteria above all: they are the record of what changed. These sections, in this order, and no others.

```markdown
# Spec: Feature <nn>: <title>

Date: <the day it was created>
Purpose: <one sentence: the feature, and what its user can then do>

## Inputs
- Feature, milestone, and the decisions in force that it uses, each a link
- Done criteria: <what done means for the feature>

## Scope in
- <One thing that MUST be built, with numbers and units>

## Scope out
- <One thing that MUST NOT be built, the tempting ones above all>

## Design details

### <One system or behavior>
<What happens, in what order, with what numbers. Its edge cases and failures.
The files, names, and signatures it touches.>

| Existing test | New expectation |
|---|---|

Acceptance criteria:
- Given <state>, when <event>, then <what a test can read>.
- Given <state>, when <event>, then <what stays the same> (no-change).

## Constants
In `<the file they live in>`.

| Constant | Value | Unit | Placeholder? |
|---|---|---|---|
| `NAME` (new) | <value> | <unit> | Yes: <what would decide it>, or No |

## Build order
1. <Section>
2. <Section> (needs 1; say when two need nothing of each other)

## Assumptions
- <What is assumed, what would decide it, and what changes if it is wrong>

## Try it
- [ ] <Something only a person can judge, by using it, worded so that the answer is yes or no>

## Picks
- <Question>: <answer>
```

- **A section** is one to three tasks. More is two sections. One run builds it from the section alone, so whatever that run would have to invent is missing here: a name, a signature, where a value comes from, how time or chance reaches the code.
- **A criterion** becomes one test. It says what can be observed, not the behavior in other words. No vague word without a number: fast, small, soon, appropriate. Where timing matters, say which side of the limit counts. When the outcome is that nothing changes, mark it `(no-change)`, also for a guard or a limit of the new behavior, and never leave one out because its test would pass before there is code.
- **Every section** says what happens with no input, with an empty and a full state, with a value at its limit, and when the target is gone, wherever that can happen.
- **A number** has its unit, and stands in Constants with the same value. `(new)` marks a constant this feature adds: the build does not start until a task names it.
- **The scope lists** hold everything the feature document wants and rules out, under whatever headings it does, unless a pick replaces it, and everything the user put off while planning. What is in neither list is ambiguous: put it in one.
- **A placeholder** is any number that no pick, decision, or document gives. It is called one where the number is stated, not only in the table. When changing it would change something else, it stands under Assumptions too.
- **An input** the behavior depends on, such as a key or an action, has its exact name.
- **MUST, MUST NOT, MAY.** Never "should". One word for each thing.
- Short sentences, one idea each, that name what acts. The most important first, and a list or a table rather than a long paragraph. No code. An option that was rejected is named only in Picks. Link to a rule that is written down elsewhere. Three to five pages, and never over ten: then the feature is too big, and the user splits it.

## 3. Check it

Read each section as the run that will build it. Then check that every scope bullet has a section, every section a criterion, every number a constant, that the order can be built, that every link leads somewhere, that every scope bullet comes from the feature document or a pick, and that nothing says what a pick does not allow or contradicts a decision in force that no pick replaces. Fix what fails, and report the number of sections to the skill that dispatched you.
