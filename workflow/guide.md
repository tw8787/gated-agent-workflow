# The workflow

A hook puts this file into every session. It is the map; each skill holds its own rules, and `scripts/README.md` describes the unattended machinery and how to find out why it stopped.

```mermaid
flowchart TD
    classDef gate stroke-dasharray: 5 5;
    B[Milestone<br/>add-milestone] --> C[Feature<br/>add-feature]
    C --> D[Planning Session<br/>planning-session]
    D --> E[Spec<br/>write-spec]
    E --> F[[Spec critic loop]]
    F --> P[User reads the spec]
    P -->|Changes: recheck| F
    P -->|Approved| G[[Tasks<br/>create-tasks]]
    G --> H[[Task loop]]
    H --> S[[Implementation critic loop<br/>fix tasks]]
    S --> I[User Review<br/>user-review]
    I -->|Minor| H
    I -->|Major: spec recheck| G
    I -->|Accepted| J[[Verify Documentation<br/>+ Documentation critic loop]]
    J --> L[Close Feature<br/>finish-feature]
    L -->|Next feature| C
    L -->|Milestone done| Q[Release check<br/>release-check]
    Q -->|Something is missing| C
    Q -->|Yes| N[Release<br/>release-milestone, dispatched]
    class B,C,D,P,I,L,Q gate;
```

Dashed: the user starts it, or decides there. Double border: the chain (`scripts/run_chain.py`) runs it unattended.

The gates, and only these: the Planning Session's picks; reading and approving the spec; User Review; a critic finding that needs the user's call; a Blocked task; invoking finish-feature (the approval for its merge and pushes); at the release check, a design pick it found and the release confirmation (the approval for the release's merges and pushes).

planning-session, user-review, and implement-tasks launch the chain in the background of their session, which stays open until the chain exits: closing it stops the chain. A notification tells the user when it needs them.

- **Critic loops** (spec, implementation, Documentation): each round runs critics in fresh contexts against a checklist (2 in the first round, 1 when only changes are checked), with evidence required and "no findings" a valid result. A fresh triage accepts, rejects with a reason (rejected stays rejected), or holds a finding for the user's call. At most 3 rounds.
- **Tasks**: a task run writes code, tests, Documentation, and a commit plan, and never commits. The loop checks the task itself — branch, protected paths, protected tests (a task changes only the tests it lists), lint, full suite, plan coverage — then commits. Same failure twice, 3 failed fixes, or the turn cap: the task is Blocked, with its reason in `.workflow/handoff-note.md`.
- **Release check**: looks for duplication across features and contradicting documents, hunts for bugs in the riskiest systems, and breaks the code on purpose to prove the tests notice. A finding must name the harm it does; anything else is dropped.
- **Playtest feedback**: `user-review` types what the user found — a **defect** (contradicts something decided, crashes, or breaks what worked: the workflow failed), a **gap** (nobody decided it: the plan missed a case), or a **change request** (works as decided, the user wants different). A defect gets a test, and its fix commit says how it got through; a second defect of the same kind gets a permanent check, proposed to the user.
- **Unattended runs** (`CLAUDE_UNATTENDED=1`) cannot change `scripts/`, `.claude/`, `CLAUDE.md`, `workflow.json`, `.workflow/state.md`, or a path `workflow.json` protects, and never use `--no-verify` (a hook blocks it).
- **Recovery**: everything resumes from disk. After a shutdown or a closed session, invoke the skill for the Current node in `.workflow/state.md`.

## Files

- `workflow.json` — the project's settings: its adapter (how it tests and lints), its conventions file, its version file, and the paths Claude never changes.
- `.workflow/` — gitignored working files: `state.md`; the feature's `spec.md`, `tasks.md`, and `critic/`, which finish-feature deletes; `logs/`, kept across features.
- `docs/` — permanent: `milestones/`, `features/`, `documentation/`, the decisions log (`decisions.md`), the System Map (`system-map.md`).
- `.claude/skills`, `.claude/hooks`, `.claude/workflow`, `scripts` — links to the workflow repository, gitignored. An edit there is an edit of that repository, live in every branch: commit it there.

## State and sessions

`.workflow/state.md` holds the Current node (the next node to run) and Last completed; only `update-state` writes it. On starting a session, read it, verify it against the files on disk and `git status`, then run the skill's state guard. Do not guess the step from memory. If it is missing, stop and tell the user; offer to recreate it from disk with approval.

## Skill index

- `add-milestone`, `add-feature` — add a milestone or feature, create and push its branch.
- `planning-session` — grill the user, record picks, write the spec (via `write-spec`), launch the chain for the spec critic loop, present the spec for approval.
- `write-spec` — write or update the spec. Dispatched by planning-session or user-review.
- `spec-critic`, `implementation-critic`, `documentation-critic` — the critic and triage runs of the three critic loops; run by `scripts/run_critic_loop.py`.
- `create-tasks` — slice the spec into tasks, with the overlap check. Run by the chain.
- `implement-tasks` — launch the task loop, and the resume/unblock skill after a Blocked task or a shutdown.
- `user-review` — type and log feedback, triage it and the critics' open calls with an opinion, apply it, relaunch the chain.
- `verify-documentation` — verify and commit the Documentation, rebuild the System Map. Run by the chain.
- `finish-feature` — close a feature: suite green, merge into the milestone branch, delete the spec and tasks.
- `release-check` — check a finished milestone, fix what matters, ask for the release, then dispatch `release-milestone`.
- `release-milestone` — merge to main, version bump, tag. Dispatched by release-check only.
- `write-documentation`, `run-tests`, `commit`, `update-decisions`, `update-state` — utilities dispatched by the skills above.

## Guardrails

- The user starts the work that needs a person; the chain runs the rest. Claude never proceeds past a user gate on its own.
- Load only what the job needs. Never load all features, specs, or Documentation at once.
- Never invent a system, or anything the Planning Session did not pick.
- The decisions log holds only what someone would undo by mistake: the why behind a rule, in force, known by its title. Picks live in the spec; the marked ones are recorded once, when the user approves it. The release check prunes the log. Read its index, then search it by name, never the whole file. Workflow rules are never recorded there.
- A feature document is what was planned. It is never edited after `add-feature`; the spec wins over it, and then the Documentation.
- Permanent documents link only up or across, never into `.workflow/`. Code and tests never name a task or the spec.
- Respect local hooks. Never `--no-verify`, never `--dangerously-skip-permissions`.

## Versioning

SemVer, in the version file `workflow.json` names; the README version line changes in the same commit. MINOR per milestone. While a milestone is in progress the code carries `-dev` (for example `0.2.0-dev`), set on the milestone branch when the milestone is added. At release, drop `-dev` on main and tag it with an annotated tag, pushed explicitly; never move a pushed tag.

## Branching

`main`, a branch per milestone off `main`, a branch per feature off its milestone branch, each named after its document, created and pushed when it is added. Everything reaches `main` only through the merges, feature → milestone → `main`. The release check works on the milestone branch. The workflow itself is in its own repository and takes no part in this.

Every merge and push goes through `scripts/git_publish.py`. Claude pushes on its own only for: the branch-creation pushes; the release check's push of the milestone branch after each fix; finish-feature's pushes; the release's pushes. Every other push needs explicit approval. Each merge needs the full suite green first, and again after it if it was not a fast-forward. Delete a merged branch with `git branch -d`, never `-D`.
