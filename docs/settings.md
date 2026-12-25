# Settings

The defaults work. Change one when you have a reason.

`python .claude/workflow settings` shows every value in force and where it comes from. Each place goes over the one before:

1. **The defaults.**
2. **A preset:** `light`, `standard`, or `thorough`.
3. **The project:** `settings` in `workflow.json`, shared by everyone who works on it.
4. **You:** `.workflow/settings.json`, which git ignores. Here the settings are the whole file.

```json
{
  "name": "Bill",
  "settings": {
    "preset": "light",
    "reviews": {"build": {"reviewers": 2}},
    "usage_limit": {"action": "stop"}
  }
}
```

A name that does not exist, or a value of the wrong kind, stops the work and says which one. Changes count from the next run.

## Presets

| | light | standard | thorough |
|---|---|---|---|
| Reviewers, first look | 1 | 2 | 3 |
| Reviewers, what changed | 1 | 1 | 2 |
| Most rounds: spec, build | 1, 2 | 3, 3 | 3, 3 |
| Review of the documentation | off | on | on |
| Release check | off | on | on |
| Model that builds | Sonnet | Sonnet | Opus |

## Every setting

| Setting | Default | What it does |
|---|---|---|
| `models.plan` | `opus` | The model that writes the tasks and verifies the documents |
| `models.build` | `sonnet` | The model that builds tasks and fixes |
| `models.review` | `opus` | The model that reviews and triages |
| `reviews.<kind>.enabled` | `true` | Whether the `spec`, the `build`, or the `documentation` is reviewed |
| `reviews.<kind>.reviewers` | `2` | Reviewers for a first look at all of it |
| `reviews.<kind>.recheck_reviewers` | `1` | Reviewers for a look at what changed |
| `reviews.<kind>.max_rounds` | `3` | The most rounds of one review |
| `release_check.enabled` | `true` | Whether a milestone is checked before its release |
| `usage_limit.action` | `wait` | `wait` until the limit resets and go on, or `stop` and tell you |
| `usage_limit.max_waits` | `6` | How often one run waits before it gives up |
| `budget.tokens_per_feature` | `0` | Stop when a feature has read and written this many tokens. 0 is no budget |
| `runs.max_turns` | `100` | The turns one run may take before it counts as stuck |
| `runs.retries` | `2` | How often a run that was cut off is started again |
| `runs.suite_timeout_seconds` | `600` | How long your whole test suite may take |
| `notifications.desktop` | `true` | A notification when you are needed |
| `notifications.window` | `true` | A window with the status while work goes on (Windows) |
| `keep_awake` | `true` | Keep the computer awake while work goes on |
| `main_branch` | `main` | The branch releases go to |

A model is any name Claude Code's `--model` takes.

## What cannot be turned off

An unattended run cannot approve its own work, make an unchecked commit, weaken a test it was not given, or change the workflow or the protected paths. That is not a setting. Without it this would be another tool.

## The rest of `workflow.json`

| Field | What it is |
|---|---|
| `name` | The project's name |
| `adapter` | How to test and lint: `command`, or the path of an adapter of your own. See [Adapters](adapters.md) |
| `conventions` | Your coding conventions. Every build and every review reads this file, and no unattended run changes it |
| `version` | The `file` that holds the version, and a `pattern` whose first group is the version |
| `protected` | Paths Claude reads and never changes, such as notes that git does not hold. If you rename one, change it here |
| `command` | The commands, for the adapter `command` |
| `adapter_options` | Whatever your own adapter wants to know |

Claude asks you before it edits this file, and may not change it any other way.
