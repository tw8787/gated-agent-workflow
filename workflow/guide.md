# The workflow

A hook puts this guide into every session. Each skill holds its own rules. `docs/` in the workflow's repository explains the rest.

```mermaid
flowchart LR
    M(add-milestone) --> F(add-feature) --> P(plan-feature)
    P --> RS[[review the spec]] --> A{{you approve}}
    A --> T[[write the tasks]] --> B[[build them]] --> RB[[review the build]] --> U{{you try it}}
    U -- feedback --> B
    U -- accept --> D[[verify and review the documentation]] --> C(close-feature)
    C --> F
    C --> R(release-check) --> Y{{you release}}
```

`python .claude/workflow <command>` is the workflow's one command; `--help` lists what it does. The **pipeline** (`run`) does the unattended work: it reviews, builds, checks, and commits, and it stops where the user decides. A skill starts it in the background, and closing that session stops it. Everything resumes from disk: after a shutdown or a closed session, start `run` again in the background, or `/release-check` at Feature Closed.

## Stages

`.workflow/state.json` says where the work is. The stages: Milestone, Feature, Planning, Tasks, Build, User Review, Documentation, Close, Feature Closed. Only the pipeline and `stage --to "<stage>"` move it, and both check that the last stage is really finished. Skills are refused outside their stage. When a session starts, run `status`, and compare it with the branch and `git status`: when they disagree, the files are right. Never guess the stage from memory. If the user asks for another stage, use `stage --to "<stage>" --manual`, which asks them. If the file is missing, work out the stage from the branch, the log, and `.workflow/`, and propose it first. A move that is refused is a stop: never answer it with `--manual`.

## Gates

Claude never passes these on its own: the answers while planning; approving the spec; trying the feature and accepting it; a question a review leaves open; a blocked task; closing a feature; releasing a milestone. The open one is in `status`.

## Skills

- `add-milestone`, `add-feature`: start one from its document: the branch, the first commit, the push.
- `plan-feature`: interview the user, write the spec with `write-spec`, have it reviewed, record the decisions with `record-decision`.
- `create-tasks`, `build-tasks`: the pipeline writes the tasks and builds them. The user invokes `build-tasks` when one is blocked.
- `user-review`: take the feedback, sort it, apply it, or accept the feature.
- `verify-documentation`, `write-documentation`: keep the documents true.
- `review-spec`, `review-build`, `review-documentation`: the checklists of the three reviews. `.claude/workflow/reviewing.md` holds what they share.
- `close-feature`, `release-check`, `release-milestone`: merge a feature; check, then release a milestone.

## Files

- `workflow.json`: how this project tests and lints, its conventions, its protected paths, its settings, and its own places and branch names when they are not the ones below.
- `.workflow/`: working files, not in git. `spec.md`, `tasks.md`, and `reviews/` belong to one feature and are deleted when it closes. `logs/` stays.
- `docs/milestones/`, `docs/features/`: what was planned. A feature document is never edited after `add-feature`. The spec wins over it, and then the documentation.
- `docs/documentation/`, `docs/system-map.md`: what is built.
- `docs/decisions.md`: only what someone who reads the documentation and the code would undo by mistake. Read its index, then search the file for the names the work touches.
- `.claude/workflow` and its skills are links. An edit there changes the workflow for every project that uses it, and is committed in its own repository.

## Rules

- Load only what the job needs. Never read all of the features, or all of the documentation, at once.
- Never invent a feature, a system, or a name the user did not ask for.
- Never use `--no-verify` or `--dangerously-skip-permissions`. A hook that refuses is reported, not worked around.
- If a step fails, stop and say so. Never repair the plan to make a step pass.
- Commit with `commit -m "<type>(<system>): <summary>" <files>`. Documentation and code go in separate commits, one logical change in each. The summary is short and starts with a verb, such as "Add". A body of a sentence or two, wrapped at 72 characters, says what and why, when that is not clear; no footer or trailer lines. `test` holds only tests, `refactor` changes no behavior, `chore` holds no product code. Apart from the release, never commit on the main branch without the user's yes. Look at the diff first. Never commit a key, a password, or a token: stop and tell the user, and one that was ever committed must be replaced and taken out of the history.
- Merge, tag, and push only with `publish`. It makes the ones the workflow defines, feature to milestone to main, and refuses the rest. Push without asking only where a skill says to; any other push needs the user's yes. Before a merge the whole suite is green, and it runs again after one that was not a fast-forward.
- A permanent document links only to documents at its own level or above, never into `.workflow/`, and neither code, a test, nor a commit names a task or the spec.
- The version file carries `X.Y.Z-dev` while a milestone is worked on, and `X.Y.Z` when it is released and tagged. A tag never moves.
