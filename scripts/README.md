# The unattended machinery

This folder holds the scripts that run the workflow without the user watching: the chain, the loops, the one runner they all use, the publish script, and the watch script. This document describes how they fit together, what each one reads and writes, how each one reports, and how to find out why one stopped. Each script's header comment holds its exact parameters and messages; this document is the map between them.

The workflow itself — the steps, the gates, and the rules — is in `CLAUDE.md` and the skills. Where this document and a skill differ, the skill is followed and this document is fixed. A change to a script updates this document in the same commit.

## The shape

```mermaid
flowchart TD
    U[User, in a Claude session] -->|invokes| K[planning-session, implement-tasks, user-review]
    U -->|invokes| CM[release-check]
    U -->|invokes| FS[finish-feature, release-milestone]
    K -->|launches in the background| CH[run_chain.py]
    CH --> AL[run_task_loop.py]
    CH --> CL[run_critic_loop.py]
    CH --> NODE[Chain node: create-tasks, verify-documentation]
    CM -->|launches in the background| CU[run_release_check.py]
    AL --> R[run_claude.py]
    CL --> R
    NODE --> R
    CU --> R
    R -->|claude -p, fresh context| RUN[One unattended run]
    FS --> GP[git_publish.py]
    CU --> GP
```

| Script | Role |
| --- | --- |
| `run_claude.py` | The runner. Every unattended Claude process goes through it. |
| `run_chain.py` | The chain. Runs the cycle from the spec to the end of Verify Documentation, stopping only at a user gate. |
| `run_task_loop.py` | The task loop. Builds the task list's tasks one at a time, checks each one, and commits it. |
| `run_critic_loop.py` | One round of a critic loop: the spec, the implementation, or the Documentation. |
| `run_release_check.py` | The release check's looks and fixes, one step at a time, and its scripted checks. |
| `git_publish.py` | The only way the workflow merges and pushes. |
| `set_state.py` | The only way a skill moves `.workflow/state.md` (the update-state skill runs it). Refuses any move the state rules do not allow. |
| `watch_loop.py` | Shows the unattended work live. The chain and the release check open it in its own window, and it closes itself a few seconds after they exit. |
| `state.py` | Shared support: keep-awake, notifications, the status file, the run log, usage-limit parsing, UTF-8 file access, and the state rules (reading them, and `Set-WorkflowState`, the only code that moves the state). |

The chain and the loops never start Claude themselves; they call the runner. Three hooks in `.claude/hooks/` guard every run (see The guards). Everything else is files on disk.

## The state rules

`.claude/workflow/state-rules.json` is the only list, as data, of:

- **`moves`** — every allowed move of `.workflow/state.md`: from, to, who makes it (`chain` or `skill`), the checks that must hold on disk (the spec exists, all tasks are Done, the feature branch is merged, ...), and the Last completed sub-line.
- **`skills`** — where each project skill may run: `invoke` (Claude starts it, or the user types it) and `unattended` (an unattended run starts it or reads its files). A rule may carry one condition from a closed list (a Blocked task, a loop's open calls, a spec recheck, Last completed).
- **`loops`** — where the task loop, its fix-tasks mode, and the release check may run.

Code reads it; nothing restates it. `Set-WorkflowState` refuses a move it does not list for that mover, or whose checks fail, and writes nothing. `enforce-state.py` refuses a skill at a node it does not allow. The loops refuse to start at a node it does not list for them. A skill folder with no entry, an unknown condition or check, or an unreadable rules file is a refusal. `.claude/hooks/test_enforce_state.py` pins the whole table, so a change to the rules changes that test too.

## Who starts what

- The user invokes every skill. A skill that needs unattended work launches its script with the Bash tool's background option and ends its turn; the session is notified when the script exits. The script belongs to that session, so the session stays open while it runs: closing it stops the script, and the next launch resumes from disk. A script launched in the foreground is killed after at most 10 minutes, so no loop ever runs in the foreground.
- planning-session, implement-tasks, and user-review launch `run_chain.py`. release-check launches `run_release_check.py`. finish-feature and release-milestone call `git_publish.py` directly.
- The chain and the release check open `watch_loop.py` in its own window when they start (`--no-watch` skips it). The window watches the process that opened it and closes itself a few seconds after that process exits, however it exits.
- Every script prints its progress one short line at a time, `HH:mm` then the task or step and what happened (for example `21:19  task-19 done in 2 min, suite 1065/1065 green`). A Claude session shows a background script as its last line, cut to one line, so each line leads with what matters. The full detail is in the status file and the watch window.
- The chain runs `run_task_loop.py` and `run_critic_loop.py` as child processes and waits for them. It also runs two nodes itself, create-tasks and verify-documentation, as single runs.
- The skill the user is in moves the state at a gate, through update-state, which runs `set_state.py`: planning-session to Tasks after the spec approval; user-review to Tasks (Major), Implement Tasks (Minor), or Verify Documentation (accepted); finish-feature to Implementation Done. The chain moves the state for the moves the rules give it (see The chain). Nothing else writes `.workflow/state.md`: `enforce-state.py` refuses a direct edit in every session, and refuses `set_state.py` to an unattended run. A move the user directs is `set_state.py --manual`, which the settings ask the user to confirm.

## The runner: run_claude.py

The runner starts one `claude -p` process, with the prompt on stdin, and reports what happened. Every run gets:

- a fresh context;
- the model the caller names: Sonnet for task runs and the release check's fixes; Opus for chain nodes, critics, triages, and the release check's looks;
- the tools `Read,Write,Edit,Glob,Grep,Bash,Skill`, in `acceptEdits` permission mode;
- a cap of 100 turns;
- `CLAUDE_UNATTENDED=1`, which the hooks read, and `PYTHONUTF8=1`, so Python writes UTF-8.

The runner streams the run's events, turns each tool call into a short step for the status file, and records the run in the run log. It keeps the computer awake while it runs, and Windows releases that when it exits.

A run reports by printing a marker on its own line. The caller passes the marker pattern; the runner only checks that one was printed. The outcome is one of:

- **Reported** — a marker was printed. The caller reads which.
- **UsageLimit** — the output matched the usage-limit message. The runner waits until the reset time it read, then runs the same work again, up to 6 waits. It is reported only once the waits are spent.
- **Interrupted** — no marker, no usage limit, no turn cap. The runner relaunches the work at most 2 times in a row, with a notice that a cut-off run may have left partial work. It is reported only once the relaunches are spent.
- **TurnCap** — the run reached 100 turns. A run at the cap is stuck, not interrupted. It is never relaunched.

## The chain: run_chain.py

The chain keeps nothing in memory: on every pass it reads Current node from `.workflow/state.md` and acts on it. A first launch, a crash, a closed session, and a usage limit all resume the same way.

| Current node | What the chain does |
| --- | --- |
| Planning Session | With `.workflow/spec.md` on disk: the spec critic loop until it is done. Then stops at the spec gate. |
| Tasks | If `.workflow/critic/spec/recheck-base.md` exists and the spec loop is not done (a Major update): the spec critic loop on the changed sections, and a stop if it holds open calls. Then the create-tasks node, then moves the state to Implement Tasks. |
| Implement Tasks | The task loop. All tasks Done: moves the state to User Review. A Blocked task: stops. |
| User Review | The Implementation critic loop, with the task loop building its fix tasks between rounds. Fix tasks still To do on a relaunch (an unblocked fix task) are built before the next round starts. Then stops at the User Review gate. |
| Verify Documentation | The verify-documentation node (unless `.workflow/critic/documentation/verified` exists), then the Documentation critic loop with its fix tasks. Open calls: stops. Otherwise moves the state to Close Feature and ends. |
| Anything else | Nothing to run: stops. |

- **The state moves the chain makes.** Tasks to Implement Tasks, Implement Tasks to User Review, and Verify Documentation to Close Feature: the moves the state rules list with `chain`, through `Set-WorkflowState -By chain`, and only when their checks hold on disk. Any other move, or a failed check, is refused, and the chain stops with the reason.
- **A chain node.** create-tasks and verify-documentation run as one Opus run each. The prompt tells the run it is unattended and that there is no user to ask: where the skill would ask, the run writes what it needs to `.workflow/chain-handoff.md` and prints `NEEDS_INTERVENTION`. A finished node prints `NODE_DONE`.
- **How it ends.** The last line printed is `CHAIN_RESULT: <result>`. Exit code 0 is `done`; 2 is a gate (`gate spec`, `gate review`, `gate calls spec`, `gate calls documentation`); 1 is `intervention`. Every stop writes the status file and shows a Windows notification with the message.

## The task loop: run_task_loop.py

The loop runs at the nodes the state rules list under `loops`: `agentic` (Implement Tasks), or with `--fix-tasks`, `task-loop-fixes` (also User Review and Verify Documentation), when the chain has it build a critic's fix tasks.

### Before the first task

- The loop checks that `tools/godot/Godot_console.exe` exists, the `claude` CLI is on PATH, `.workflow/state.md` names a node the loop runs at and a feature and milestone, the feature and milestone documents exist, and the current branch is the feature branch. Any failure is a stop, with the reason.
- It takes `.workflow/loop.lock`, which holds its process ID. A lock held by a live loop is a stop. A lock whose process is dead, with no Claude process it started still running, is cleared and logged in the run log as `stale-lock`. A lock that names no process is a stop: the user deletes it after checking no loop is running.
- A task left In progress by a dead loop goes back to To do. Its uncommitted work stays in the working tree, and the handoff note says so.

### Each task

1. **Pick.** The first task in Build order with Status To do and every Depends on task Done. A Status other than To do, In progress, Done, or Blocked stops the loop.
2. **Run.** One Sonnet run through the runner, following implement-tasks' Per-task process. The prompt carries the task, its Acceptance, any Feedback notes, and `.workflow/handoff-note.md` if it names this task. The run writes code, tests, Documentation, and `.workflow/commit-plan.json`, then prints `TASK_DONE <task-id>`, `TASK_ALREADY_DONE <task-id>`, or `NEEDS_INTERVENTION`. It never commits and never writes a Status line.
   - **Already done.** On a resumed task or a feedback pass, an earlier task or round may have done all the work, as when a fix direction moves a test to the task before it. The run then leaves the tree clean, writes no plan, and prints `TASK_ALREADY_DONE <task-id>`. The loop checks the task was a resume or a feedback pass, the branch, a clean tree, no plan, and a green full suite, then marks it Done with no commit and goes on. A failed check blocks it (`failed the loop's check`). A first pass with nothing to build still stops for the user.
3. **Check.** `TASK_DONE` is a claim. The loop checks, in this order, and the first failure blocks the task:
   - the branch is still the feature branch;
   - something changed;
   - no protected path changed (`.local-docs/`, `.workflow/state.md`, `scripts/`, `.claude/`, `CLAUDE.md`);
   - no protected test changed: for every test file that existed at HEAD, each `test_` function that changed or was deleted must be on the task's Tests line, and a changed helper must not be used by an unlisted test;
   - `gdformat --check` and `gdlint` are clean on the changed `.gd` files;
   - the full suite is green at `--fixed-fps 60`, with more than zero tests run (log in `artifacts/loop-suite.log`);
   - the commit plan, `{"commits": [{"message": "...", "files": ["..."]}]}`, is valid JSON; every subject is `<type>(<system>): <summary>` with an allowed type; a docs commit holds only `docs/` files and a code commit none; and the plan names every changed path exactly once, and nothing else. A changed Godot sidecar (`.uid`, `.import`) the plan left out first joins the commit that holds its source file, so a forgotten sidecar never blocks a task.
4. **Commit.** The loop first unstages everything (a mixed `git reset`; the working tree is kept), so what the run staged itself, such as a `git rm` deletion, cannot fail `git add` or slip into the wrong commit. It then makes the plan's commits in order, each staging only its own paths, with the local hooks running, then deletes the plan, marks the task Done, updates the Task list list in `.workflow/state.md`, and deletes the handoff note if it names this task.

### The time estimate

The status shows how long the tasks left should take on a clean run: no usage-limit waits, no Blocked task, and the Implementation critic loop after them not included.

- **Size.** Each task counts as 3 units, plus one per test named on its Tests line and one per file on its Code files line.
- **Rate.** Seconds per unit, from `.workflow/logs/tasks.csv`: the last 30 timed tasks, blended with a starting rate of 15 s per unit that counts as 40 units of evidence, so one task cannot swing it. Only a task built from scratch in one run is timed; a resume after a Blocked task and a feedback pass are not. Its time leaves out the runner's usage-limit waits.
- **Shown.** The units left times the rate, with a range of 0.75 to 1.5 times it, since tasks overrun more often than they underrun. The watch window counts it down between tasks, never below the tasks after the current one plus a quarter of the current task's own estimate. Each task's start line in the session repeats it.
- **Tuning.** The constants are at the top of the estimate section of `state.py`. Compare `tasks.csv` with the tasks' units to see whether the starting rate or the size rule is off.

### When a task is Blocked

The task is marked Blocked, the reason is written to `.workflow/handoff-note.md`, a notification is shown, and the loop exits 1. The reasons the loop writes:

| Reason in the note | Meaning |
| --- | --- |
| asked for intervention | The run stopped on its own terms and wrote the note. |
| asked for intervention without a handoff note | The run printed `NEEDS_INTERVENTION` but wrote no note. |
| reached the turn cap | The run used 100 turns. It is stuck, not interrupted. |
| ended without reporting | The runner's 2 relaunches are spent. |
| usage limit, retry as is | The runner's usage-limit waits are spent. Nothing in the task failed. |
| reported the wrong task | The marker named another task. |
| failed the loop's check | One of the checks in step 3 failed; the note says which. |
| a commit failed | A commit was refused, often by a hook. The commits before it are already made. |

The user gives a fix direction in implement-tasks, which appends it to the note under `## Fix direction from the user`, sets the task To do, and launches the chain again.

## The critic loops: run_critic_loop.py

One call runs one round of one loop, `--loop spec`, `implementation`, or `documentation`, with the skill spec-critic, implementation-critic, or documentation-critic. The chain calls it round after round until the loop is done.

- **A round.** 2 Opus critics (3 with `--critics 3`), in parallel, each writing `round-<n>-critic-<m>.md`. Then one Opus triage, which writes `triage-<n>.md`, applies the accepted findings (the spec loop edits the spec; the others add fix tasks to the task list), and updates `rejected.md` and `open-calls.md`.
- **Counting rounds.** The round number is the count of `triage-*.md` files plus 1. A fourth round is never started.
- **What a later round checks.** For the spec, the changes since `spec-round-<n>.md`. For the others, `git diff` since the commit in `base-round-<n>.txt`. Plus every item that failed in the last triage.
- **Critics change nothing.** The round fingerprints the work before the critics run (the spec's hash, or HEAD and `git status`) and fails if it changed.
- **How it ends.** The last line printed is `CRITIC_RESULT: <clean | changes <k> | max-rounds | failed> open_calls=<n>`. The chain writes `done` in the loop's folder on `clean` or `max-rounds`, and stops on `failed`.

## The release check: run_release_check.py

It derives its next step from `.workflow/release-check/plan.md`, the findings files, `checks.md`, and git.

- **Looks and fixes.** Each look in the plan is one Opus run that reads and reports, then, if it left a finding open, one Sonnet run that fixes or rejects it. A step prints `RELEASE_STEP_DONE <step-id>` or `NEEDS_INTERVENTION`. The loop checks the branch, a clean tree, that a look made no commit, and that the step shows as done on disk. After a fix it pushes the milestone branch as a backup; a failed push is a warning.
- **The clone.** A hunt breaks the code on purpose in a fresh clone in the temp folder (`release-check-copy`), never in the repository. The clean-clone check uses the same place, and the loop deletes it when it ends.
- **Scripted checks.** Once every look is fixed, with no Claude run: lint on every script, leftovers, the suite at 60, 30, and 144 frames per second, and the suite in a clean clone, all with the same test count. A failure gets a Sonnet `checks-fix` run, then every check runs again. After 3 failed rounds it stops for the user.
- It shares `.workflow/loop.lock` with the task loop, and clears a dead loop's lock.
- The last line printed is `LOOP_RESULT: <ready | intervention>`. Exit code 0 is ready for the release question; 1 is intervention, with the reason in `.workflow/release-check/handoff-note.md`.
- `--dry-run` prints the next step without running it.

## Merges and pushes: git_publish.py

The project settings ask before a direct `git merge`, `git push`, or `git tag`; this script is allowed instead, and it allows only these:

- `merge <source>`: feature into milestone, milestone into `main`, `main` into milestone, milestone into feature.
- `push <branch>`: `main` or a milestone branch; a feature branch only with `--set-upstream`, its one branch-creation push.
- `push-tag <vX.Y.Z>`: an annotated tag that exists locally.
- `delete-remote <branch>`: a feature or milestone branch already merged into the current branch.

It never forces, never moves a tag, and never skips a hook. A refused operation prints the reason and exits 1.

## The guards

- **`.claude/hooks/protect-unattended.py`** (a PreToolUse hook). For a run with `CLAUDE_UNATTENDED=1`, it blocks an edit or write of a protected path, a shell command that names a protected path and writes, and `--no-verify`. An interactive session passes untouched.
- **`.claude/hooks/protect-local-docs.py`** (a PreToolUse hook). For every session, it blocks a shell command that would change `.local-docs/`, and `git clean -x` or `-X`.
- **`.claude/hooks/enforce-state.py`** (a PreToolUse and UserPromptExpansion hook). For every session, it enforces the state rules: it refuses a project skill Claude starts (the Skill tool) or the user types (a slash command) at a node the rules do not allow, and, for an unattended run, a read of a skill's folder at such a node (the scripts tell a run to read a skill, not to start it). It refuses every direct write to `.workflow/state.md`, and `set_state.py` to an unattended run.
- **`.claude/hooks/shell_patterns.py`** — the shell-write patterns the hooks share, in one place.
- **`.claude/settings.json`** denies `--no-verify`, `rm -rf`, and edits of `.local-docs/` and `docs/brainstorm.md`, and asks before a direct merge, push, or tag, and before `set_state.py --manual`.
- The hooks' shell checks match text, so they err on the side of blocking: a command that names `.workflow/state.md` and writes any file is refused, even when the write is elsewhere. A run blocked by a hook sees the reason and reports it, never works around it.

## The files the machinery keeps

### `.workflow/` (one cycle, gitignored, deleted by finish-feature)

- `spec.md`, `tasks.md` — the plan and the tasks.
- `handoff-note.md` — why a task is Blocked, what was tried, and the user's fix direction. The next task run reads it.
- `loop.lock` — the running loop's process ID.
- `commit-plan.json` — a task run's commits, waiting for the loop's check.
- `chain-handoff.md` — what a chain node needs from the user. Never delete it by hand: after the fix, create-tasks's next run reads it, carries its items forward, and deletes it.
- `critic/<loop>/` — `round-<n>-critic-<m>.md`, `triage-<n>.md`, `rejected.md`, `open-calls.md`, `done`; for the spec loop `spec-round-<n>.md`, for the others `base-round-<n>.txt`.
- `critic/spec/recheck-base.md`, `critic/implementation/recheck-base.txt` — where a recheck after a gate starts. The loop's earlier rounds move to `critic/<loop>-pass-<n>/`.
- `critic/documentation/verify-findings.md` — what verify-documentation found and did not fix, one line each, read by the Documentation critic's triage in round 1. `critic/documentation/verified` marks verify-documentation done; `answered.md` holds the user's answers to the critic's open calls.
- `release-check/` — the release check's `plan.md`, one findings file per look, `checks.md`, and its own `handoff-note.md`. Deleted once the release is confirmed.

### `.workflow/logs/` (kept across cycles, gitignored)

- `status.json` — the live status: node, state, progress, current task or round, step, elapsed time, estimate, and `needs_user`. `watch_loop.py` shows it. Each chain node, critic round, task loop, and release check starts it afresh, so nothing a finished loop wrote shows under the next one.
- `tasks.csv` — one row per timed task: when it finished, its units, and its work time in seconds. The task loop's estimate learns its rate from it. It keeps its newest 300 rows.
- `runs.csv` — one row per run: label, kind, model, outcome, turns, time. The first place to look for what ran and how it ended. It keeps its newest 2000 rows, a few features' worth.
- `doc-critic/` — the Documentation critic's per-system log, read by the release check, deleted after the release.

### Elsewhere

- `.workflow/state.md` — Current node, Last completed, and the Task list list. Written only by `Set-WorkflowState` (through `set_state.py`, or by the chain for its own moves); the task loop also ticks a task Done in its Task list list.
- `artifacts/gut-junit.xml`, `artifacts/loop-suite.log` — the last full suite the loop ran. finish-feature empties `artifacts/` when a feature closes.

## Diagnosing a stop

Start from the files, never from memory: `.workflow/state.md`, `git status`, `git log`, `.workflow/`, and the last rows of `.workflow/logs/runs.csv`. Then find the symptom.

| Symptom | Where to look | Usual cause |
| --- | --- | --- |
| A task is Blocked | `.workflow/handoff-note.md`, the reason line | See the reasons table in The task loop. |
| `CHAIN_RESULT: intervention` and no task is Blocked | The chain's last lines; `.workflow/chain-handoff.md` | A node failed, a critic round failed, or a state move was refused. |
| `CRITIC_RESULT: failed` | The round's output; `.workflow/critic/<loop>/` | A critic wrote no findings file, a run did not report, or a critic changed the work. |
| `Loop not started: another loop is running` | `.workflow/loop.lock`; Task Manager for the process ID | A loop is running, or the lock's process ID was reused. |
| Every task fails the full-suite check | `artifacts/loop-suite.log`; the suite at `--fixed-fps 60` | A test outside the task fails at the fixed frame rate. It goes on a task as a listed test, and no other task edits it. |
| `the run changed tests the task does not list` | The note names the function | The run edited a protected test, or the task's Tests line misses a test the task must change. |
| `the commit plan leaves out changed files` | `git status` | Leftover work from an earlier run, or a file the run did not plan. Work left by a Blocked task stays in the tree until that task is done. |
| A loop or the chain does nothing | `.workflow/logs/status.json`; `runs.csv` | Waiting on a usage limit (the step says when it resets), or the node in `.workflow/state.md` is not one the chain runs. |
| A script fails to parse, or garbles text | The file's bytes | A non-ASCII character in a script (Windows PowerShell 5.1 reads a `.ps1` without a byte order mark as Windows-1252), or a control character where a backslash was (see Known weak points). |

To resume after any stop, invoke the skill for the Current node in `.workflow/state.md`.

## Checking a script change

Before a script change is committed, from the repository root:

- **Parse.** Every `.ps1` and `.psm1` parses with `[System.Management.Automation.Language.Parser]::ParseFile` and no errors.
- **Lint.** `Invoke-ScriptAnalyzer -Path scripts -Recurse -Settings scripts/PSScriptAnalyzerSettings.psd1` prints nothing. The settings file says which rules are off and why. A false positive is suppressed at its site with `SuppressMessageAttribute` and a comment, never by turning its rule off.
- **Characters.** No control character other than tab and line feed, and no non-ASCII character, in a `.ps1` or `.psm1` (see Known weak points).
- **State rules.** `python -m unittest discover -s .claude/hooks -p "test_*.py"` passes. Run it for any change to the state rules, the hooks, or the state code in `state.py`.

## Known weak points

- **Untested in a real cycle.** The task loop has run end to end, and a critic loop has run a clean round. These have not yet run for real: the create-tasks node, the chain's move from the task loop to the Implementation critic loop with fix tasks, the relaunch after user-review, verify-documentation and the Documentation critic loop, and finish-feature through `git_publish.py`. The release check has run end to end only with a stand-in for Claude. The first run of each is watched.
- **Backslashes through tools.** A Windows path written through a shell heredoc or a tool that reads escapes can lose a backslash and the letter after it to a control character (`\r` to a carriage return). This happened once in `run_chain.py`, and it silently disabled the spec recheck after a Major update. A script edit is checked for control characters before it is committed.
- **A failed commit mid-plan.** The loop makes the plan's commits one at a time. If a later one is refused, the earlier ones stay. The fix direction says whether to keep them.
- **One frame rate.** The loop runs the suite at 60 frames per second only. The 30 and 144 checks run in the release check.
