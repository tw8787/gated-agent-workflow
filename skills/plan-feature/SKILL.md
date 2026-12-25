---
name: plan-feature
model: opus
description: "Plans a feature with the user: asks what is not decided, writes the spec, has it reviewed, and takes the user's approval. Use when the user invokes /plan-feature at the Planning stage. Not for building."
disable-model-invocation: true
---

# plan-feature

Turn the feature document into a spec the user has approved. The session that writes the spec never reviews it: the pipeline does, in fresh contexts.

## 1. See where it stands

Read, in this order: the feature document `stage` names; the index of `docs/decisions.md`, then the entries the feature touches (search the file for the names of the systems it changes, since a title does not name everything its entry rules); `docs/system-map.md`; and `.workflow/spec.md` if it exists.

- **No spec:** begin with step 2.
- **A spec with `Status: draft`:** an interview was cut off. Play the picks back, confirm them, and go on with what is open.
- **A finished spec:** play the picks back in a few lines, ask whether a change is missing, and go to step 4.

The feature branch must be checked out.

## 2. Interview the user

Ask what the spec needs and nobody has decided: the behavior, the numbers, the edge cases and failures, what is out, what is given up for it, how anyone can tell that it works, and how it touches what exists. One question at a time, and none whose answer depends on one still open.

- Ask only when the answer changes what gets built. Look up what the files or the code can answer.
- Recommend an answer to every question, and say why. For a choice between approaches, give two or three with what each costs, and recommend one.
- Say what a thing is the first time you name it, in words the user would use.
- Collect the questions that have an obvious answer and whose other answers the user would hardly notice. Present them once near the end: "I will assume these unless you object." Ask every other one on its own.

**Write each answer into the spec as it is given.** On the first one, create `.workflow/spec.md` with its title, the line `Status: draft`, and a section `## Picks`. One bullet each: the question in a few words, then the answer. When the user changes their mind, edit the bullet: the section says what stands, not how it got there. Say two things on the bullet when they are true:

- `Replaces the feature document: <the rule>`, or `Replaces the decision: <its title>`.
- `Decision. Why: <the reason, and what was given up>. Rejected: <what someone would propose again, and why it lost>`. Only for an answer that someone who reads the documentation and the code, and nothing else, would undo by mistake. "Bonuses are modifiers, not wired into each character" is one: the code does not say why. "The card shows what is worn" is not: that is how the thing works, and the documentation will say it. That an answer replaces a line of the feature document does not make it one. Most features have one to three.

Stop when nothing that changes the build is open, or when the user says so. Say which topics you covered and what is still open. Play the picks back in a short summary, and wait for a yes.

## 3. Write the spec

Invoke `write-spec`. It fills in the draft and removes the `Status: draft` line.

## 4. Have it reviewed

Start the pipeline with the Bash tool in the background (`run_in_background: true`), never in the foreground:

```
python .claude/workflow run
```

Tell the user it is running, that a window shows how far it is, and that this session must stay open. End the turn; the exit wakes the session. Do not review the spec yourself.

When it stops with the request `approve_spec`, show the user:

1. Where the spec is, and how the review ended (`reviews spec`). If it ended at its last round and not clean, what is still wrong.
2. Each open question, with a recommendation.
3. Each rejected finding, with its reason, so they can overrule it.

Then wait.

- **They approve:** step 5. An open question does not stop an approval, but say so once.
- **They change something, answer a question, or overrule a rejection:** give your opinion first, and push back when the change contradicts a decision, grows the feature, or cannot be tested. They decide. Then, in this order: record each answer with `reviews spec answer <id> "<answer>"`; run `reviews spec recheck`, which keeps the spec as it is now to compare with; update the picks; invoke `write-spec`; and start the pipeline again. It checks only what changed.

Any other request says what is wrong. Tell the user in plain words, and what you recommend.

## 5. Hand over

1. For each pick marked as a decision, invoke `record-decision` once, with the pick as it now stands.
2. If `docs/` changed, commit those files as `docs(decisions): Record the decisions of <the feature>`.
3. `python .claude/workflow stage --to "Tasks"`
4. Start the pipeline again, as in step 4. It writes the tasks, builds them, and reviews the build, then stops for the user.

Report how the review ended, how many decisions were recorded, and that the next thing they will be asked is to try the feature.
