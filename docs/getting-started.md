# Getting started

You need Python 3.10 or later, git, and [Claude Code](https://code.claude.com). There is nothing to install: the workflow uses only Python's own library. Your project needs a git repository with a remote called `origin`, and tests that can write a JUnit report. Most test tools can.

## Set it up

1. Clone this repository beside your project. Your project will link to it, so leave it where it is.
2. Open Claude Code in this repository and say:

   ```
   /setup-workflow C:/path/to/your/project
   ```

   It looks at your project, asks what it cannot find out, shows what it will change, and proves that your tests and your linter run.
3. Open Claude Code in your project once, and accept that you trust it. Until then its permissions do not apply.

To do it by hand instead:

```
python workflow detect  --root <project>            # a proposed workflow.json
python workflow install --root <project>            # what would change
python workflow install --root <project> --apply    # change it
python workflow doctor  --root <project>            # is everything there, and does it run?
```

Run `install` again after you update this repository. It adds what is new and leaves what is yours. `install --remove` takes the links out.

## Your first feature

Each step is a command you type in Claude Code. A new session for each keeps them fast.

| Step | You | What happens |
|---|---|---|
| 1 | Write `docs/milestones/milestone-01-<name>.md`, then `/add-milestone` | A branch, a commit, a push |
| 2 | Write `docs/features/feature-01-<name>.md`, then `/add-feature` | The same, for the feature |
| 3 | `/plan-feature` | Claude asks what is not decided, writes the spec, and has it reviewed |
| 4 | Read the spec, and approve it or ask for changes | The tasks are written, built, checked, committed, and reviewed. Go and do something else |
| 5 | Try the feature, then `/user-review` with what you think | Your feedback is built, or the feature is accepted and its documents are checked |
| 6 | `/close-feature` | The feature is merged into the milestone |
| 7 | `/release-check`, when the milestone is complete | Faults between features are found and fixed, and you are asked to release |

A milestone document starts like this:

```markdown
# Milestone 01: <name>

Last modified: 2026-01-01
Status: In progress
Version: 0.1.0

## Goal
...
```

and a feature document like this:

```markdown
# Feature 01: <name>

Last modified: 2026-01-01
Purpose: <what someone can do when it is there>

## Scope in
...
```

Write what you want and what done means. Leave open what you do not know: the interview is there for that.

## While it runs

A window shows what is being built and how long it should take. A notification comes when it needs you. The session that started the work must stay open: closing it stops the work, which goes on from the same place next time.

```
python .claude/workflow status       # where things are, and who is next
```

If something stops, that says why, and [Troubleshooting](troubleshooting.md) has the rest.
