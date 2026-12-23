---
name: commit
model: sonnet
description: "Makes one git commit in the format <type>(<system>): <summary>, with local hooks running. Use when a workflow skill dispatches it to commit a change — a milestone file, a feature file, a task's code, tests, or Documentation. Not for pushing, merging, or deciding what to commit — the dispatching skill decides that."
user-invocable: false
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash(git status *)
  - Bash(git branch *)
  - Bash(git log *)
  - Bash(git diff *)
  - Bash(git add *)
  - Bash(git commit *)
---

# commit

## Trigger

A workflow skill dispatches this skill when a commit is needed — a milestone file, a feature file, a task's code, tests, or Documentation. Any workflow skill dispatches it. Claude never invokes it on its own. The user never invokes it directly.

## Objective

Make one git commit, in the format `<type>(<system>): <summary>`, with local hooks running. Nothing else.

## Context

The commit is in the session context: the files to stage, the type, the system, the summary, and an optional body. This skill reads the context, not a separate handoff. Read these before committing:

1. `.workflow/state.md` — the current node, feature, and milestone.
2. `git status` — which files are changed and staged. Only the intended files may be staged and committed. Other changed or untracked files may sit in the working tree (for example Documentation waiting for its own docs commit); they stay unstaged.
3. `git branch --show-current` — the current branch. Code commits go on the feature or milestone branch, never directly on `main`.

## Process

### 1. Guard — run first, before staging

Verify the context, then stop and report if any of these is true:

- No commit in context — no files, no type, no system, or no summary. A commit without its fields is a guess, not a commit. Stop and report it.
- The type is not one of `feat`, `fix`, `test`, `docs`, `refactor`, `chore`. Stop and report it.
- The system is a temporary identifier (a task ID, a date, a feature number). The system is a permanent area of the codebase or docs (for example `switching`, `docs`, `interface`). Stop and report it.
- Something is already staged (`git diff --cached --name-only`) that is not one of the intended files. Never commit an unchecked file. Stop and report the unexpected staged files. Unstaged or untracked files outside the intended set are not a stop — leave them alone and never stage them.
- An intended file has no change to commit. Stop and report it.
- The type is `docs` but the files include code (not under `docs/`), or the type is a code type (`feat`, `fix`, `test`, `refactor`) but the files include Documentation (under `docs/`). Docs commits are separate from code commits. Stop and report it — the dispatching skill must split them.
- The current branch is `main` and the type is a code type (`feat`, `fix`, `test`, `refactor`). Code commits do not go directly on `main`. Stop and report it. (A `docs` or `chore` commit on `main` is allowed for docs, setup, and the version-bump release commit.)
- A secret is in the files or the message (an API key, a password, a token). Stop, report it, and do not commit. If a secret was ever committed, stop, rotate it, and fix the history — do not just delete the file in the next commit.

### 2. Verify the files

Run `git status` and review the diff (`git diff -- <intended files>`, plus the content of any new intended file). Confirm the changes in the intended files are the intended change. Never commit an unchecked file.

### 3. Stage the files

Stage exactly the intended files (`git add <files>`). Stage nothing else. Then run `git diff --cached --name-only` and confirm it lists exactly the intended files. If it lists anything else, stop and report it.

### 4. Write the message

Write the message in this format:

```
<type>(<system>): <short imperative summary>

[optional body]
```

- Subject: `<type>(<system>): <short imperative summary>`. The summary is imperative, present tense ("Add character skeleton", not "Added character skeleton"). Keep the subject short enough to read in `git log --oneline`.
- Body: 1–2 sentences, optional only. Only if the subject is not enough to understand the change. Explain *what* and *why*, not *how* — the diff already shows how. Never required. Do not pad a body to fill space. Wrap the body at 72 characters.
- No footer. No Task line. Acceptance, Tests, and Docs lines are NOT in the commit message — they already live in the task list task, the spec, and the diff.

### 5. Commit

Run `git commit` with the message. Let local hooks run. If a hook blocks the commit, report the block and stop. Never retry a blocked commit, and never use `--no-verify` — that skips local hooks.

### 6. Report the commit

Report the commit hash and message to the dispatching skill, then stop. Do not push. Do not merge. Pushing and merging need explicit approval in the session, and the dispatching skill asks for it.

## Rules

- One logical change per commit. One type per commit. Docs commits are separate from code commits.
- The dispatching skill decides what to commit (which files, which type, which system). This skill formats the message and makes the commit. It does not decide the sectioning.
- `git status` before every commit. Verify only the intended files are staged (`git diff --cached --name-only`). Other working-tree changes stay unstaged. Never commit an unchecked file.
- No push, no merge, no commit directly to `main` (except docs, setup, and the version-bump release commit). Claude does not push, merge, or commit to `main` without explicit approval in that session.
- No secrets in the repo, ever. No API keys, passwords, or tokens in code, in docs, in commit messages, or in `.gitignore`d files that get force-added.
- Never use `--no-verify`. That skips local hooks.
- This skill is self-contained. It inlines the rules it needs and references only `.workflow/state.md` and the git repo.
- If a step fails, stop and report it, and wait for the dispatching skill to direct the fix.

## Output

Report exactly this, in this shape, when the skill succeeds:

```
Commit: <hash> — <type>(<system>): <summary>
```

## Edges

| Scenario | Action |
| --- | --- |
| No commit in context (no files, type, system, or summary) | Stop. A commit without its fields is a guess — report it |
| Type is not feat, fix, test, docs, refactor, or chore | Stop, report it |
| System is a temporary identifier (a task ID, a date) | Stop. The system is a permanent area — report it |
| Files other than the intended files are staged | Stop. Never commit an unchecked file — report the unexpected staged files |
| Other files are changed or untracked but not staged | Not a stop. Leave them unstaged |
| `docs` type with code files, or a code type with Documentation files | Stop. Docs commits are separate from code commits — the dispatcher must split them |
| Code type on `main` | Stop. Code commits do not go directly on `main` — report it |
| A secret is in the files or the message (an API key, a password, a token) | Stop, report it. Do not commit |
| A hook blocks the commit | Report the block and stop. Never retry, never use `--no-verify` |
| Asked to push or merge | Stop. Pushing and merging need explicit approval in the session |

## Template

```
<type>(<system>): <short imperative summary>

[optional body, 1-2 sentences, what and why, wrapped at 72 characters]
```

Types: `feat` (new feature or system), `fix` (bug fix), `test` (tests only, no game code change), `docs` (documentation only, no game code change), `refactor` (code change with no behaviour change), `chore` (tooling, config, or repo setup, no game code change).

Examples:

Docs only:
```
docs(docs): Add game docs: brainstorm, roadmap, milestone 01, Prototype 01 feature
```

Feature:
```
feat(switching): Add character skeleton with 4 separate objects
```

Bug fix, with a body explaining why:
```
fix(switching): Fix switch to dead character doing nothing

A dead character stayed selectable, so switching to it left the
player with no active character and no input response.
```

Tests only:
```
test(switching): Add test for switch cooldown
```
