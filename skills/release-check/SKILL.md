---
name: release-check
model: opus
description: "Checks a finished milestone for what one feature at a time cannot show, fixes what does harm, and asks the user to release it. Use when the user invokes /release-check after the last feature is closed. An unattended run reads it for one step."
argument-hint: "[a direction for a stopped step]"
disable-model-invocation: true
---

# release-check

Answers one question: is this milestone safe to release? Everything resumes from disk, so each invocation does the same: see where it stands, and go on.

## What counts

A finding names the harm it does if it is left alone:

- **The user** would see, feel, or lose something.
- **The next milestone** would build on something wrong: a rule in two places that can drift apart, a document that is not true.
- **The tests** would not notice when a rule that matters breaks.

Drop everything else, and do not write it down: wording, order, taste, a list that could be longer. Finding nothing is a good result.

## In the session

**0. A release that stopped halfway.** If the milestone branch or the main branch has the commit `docs(milestone): Record the release check` for this milestone, with nothing after it but changes to the milestone document, the version file, and `README.md`, invoke `release-milestone` and do nothing else here.

Otherwise the milestone branch must be checked out, with nothing uncommitted and no feature open. When there is a remote, bring it up to date (`git pull --ff-only origin <branch>`), and stop if that fails.

**1. Turned off.** When `settings release_check.enabled` is false, say so and go to step 4.

**2. Plan.** Without `.workflow/release-check/plan.md`, write it. From the diff against the main branch and `docs/system-map.md`, choose the systems to hunt in: those that changed, or depend on one that did, where a fault would cost the user something. Add each system the user found a fault in (`git log <main>..HEAD --grep="Found by playing"`). Group the ones that work together, small enough that one run can read all their code.

```markdown
# Release check: <milestone>

- [ ] duplication looked - [ ] fixed
- [ ] docs looked - [ ] fixed
- [ ] decisions looked - [ ] fixed
- [ ] hunt-<name> looked - [ ] fixed - <System>, <System>
```

**3. Run.** With the Bash tool in the background (`run_in_background: true`):

```
python .claude/workflow release-check
```

Say it is running and that the session must stay open. It pushes the milestone branch after each fix; the invocation is the approval for that. When it stops with `unblock_release`, explain `.workflow/release-check/handoff-note.md` in plain words, with a recommendation, add the user's answer under `## Direction from the user`, set each `blocked` finding it resolves back to `open`, and run it again.

**4. Ask.** The user uses the product and does not read findings. Tell them, briefly:

1. What changed that they could notice, one line each. Ask them to try just that. If nothing did, ask for no trial.
2. Each finding whose status is `needs decision`, as a question they would understand, with a recommendation. When the answer changes the product, write it into the finding, set it back to `open`, untick its fix, and run again. Otherwise reject it: the user keeps it.
3. How many rules were broken on purpose, and how many of the breaks the tests noticed, before and after the fixes.
4. Each item in the previous milestone's `## Open items and risks` that says to ask at every release. Carry it into this milestone's list.
5. "Release <milestone> as vX.Y.Z? It is merged into the main branch, tagged, and pushed, and its branch is deleted."

A fault they find now is sorted first as `user-review` does, as a defect, a gap, or a change request. Write that, and what they want, as an `open` finding in its look's file: untick that look's fix, and run again. If something is missing, they choose: an open item, or a new feature. For a feature, delete `.workflow/release-check/`, so that the whole check runs again after it closes. Only a yes to the last question goes on.

**5. Release.** Add what stays open to `## Open items and risks` in the milestone document, a section you add when there is none. Commit it as `docs(milestone): Record the release check`, or with `--empty` when nothing changed: the release looks for that commit. Its body gives the number of tests, and how many breaks were tried and noticed. Push the branch with `publish push`, delete `.workflow/release-check/`, and invoke `release-milestone`.

## A look

For an unattended run whose step ends in `-look`. It reads, and writes only `.workflow/release-check/<look>.md` and its tick in the plan. Write each finding as you find it.

```markdown
# <look>

- F1 [bug | test | duplication | docs | decision | gap] `<file>:<line>`: <what is wrong>. Harm: <to whom, and how>. Seen by: <what was run or read>. Status: open

## Breaks
- <the rule>: `<file>`, <the break>: noticed | not noticed (F<n>)
```

- **duplication:** features are built one at a time, so two may hold the same rule. Start from what the milestone added. Look for a rule, a formula, or a value that must stay equal in two places, and for a second version of something the product already has. Code that only looks alike does not count: name what breaks when one is changed and the other forgotten.
- **docs:** read every document in `docs/documentation/`, the system map, and the decisions that touch them: this is the one step that reads them all. Look for two that disagree, or one that contradicts a decision. The code says which is right. Leave the lists of files, tests, and constants alone when a test of the project checks them. `.workflow/logs/documentation-reviews/` says what was found before.
- **decisions:** read all of `docs/decisions.md`; no other step does. Keep an entry when someone who reads the documentation and the code, and nothing else, would undo it by mistake, or when it is not built yet. Otherwise it is a finding: `move` when it only says how the product works, `delete` when it no longer applies, another entry covers it, or it only states a value that a constant in the code holds. The harm is that an entry nobody needs hides one somebody does. Two entries that contradict each other are a finding of the type `docs`: say which one the code follows. When unsure, keep it. The user is not asked: git keeps what goes.
- **hunt-<name>:** first, read the code against its documents and try to make it fail in ways a user can reach: at a limit, two things at once, something ending in the middle of something else, a setting changed meanwhile. Show each fault with a throwaway test in the copy the prompt names. See the copy's suite green before the first break. Then, for each rule whose failure would cost the user something, break it in the copy and run the suite there. A suite that stays green is a finding of the type `test`. Write the breaks as one script that records each result and puts the file back before the next, so the whole list takes few turns.

A case nobody decided is a `gap`: `Status: needs decision`, with the question. A missing feature, an idea, or another value for something that works is not a finding: list it under `## Out of scope`, for the milestone's open items.

## A fix

For an unattended run whose step ends in `-fix`. Take each open finding as a claim, and check it. One that is wrong or does no harm is `Status: rejected`, with why. Before you write code or tests, read the conventions `workflow.json` names, and follow them. Keep the behavior that the documents, the decisions, and the milestone document describe. When none of them settles it, do not choose: set the finding to `needs decision`, with the question and a recommendation. Fix the rest:

- **bug:** a test that fails because of it, committed as `test(<system>)`, then the fix, as `fix(<system>)`.
- **test:** the test, proven with the finding's own break: see it red, take the break out, see it green. Check with `git diff` that nothing of the break is left, and name the break in the commit's body.
- **duplication:** one home for the rule. When no test covers what changes, pin it with one first.
- **docs:** correct the document that is wrong.
- **decision:** for a `move`, make sure a document says the rule. Delete the entry and its row in the index, and fix or remove every link to it. One commit: `docs(decisions): Prune the decisions`, with the titles in its body.

When a fix changes behavior a document describes, update that document with `write-documentation`, in a commit of its own. Commit with `python .claude/workflow commit`, one change each. Lint and run the touched tests before each commit, and the whole suite at the end. Set each finding to `done <commit>`. After three attempts at one, set it to `blocked`, and report `blocked`. When none is open, tick the look as fixed. The tree must be clean.

**checks-fix** does the same for `.workflow/release-check/checks.md`. A test that fails only in a clean copy or at another speed has found something real: never loosen it.
