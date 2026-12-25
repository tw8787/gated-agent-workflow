# Configuration

A project is configured in `workflow.json`, in its root folder. Setup writes this file, and `doctor` verifies it. Claude requests confirmation before editing it.

```json
{
  "name": "Online Shop",
  "adapter": "command",
  "command": {"test": ["pytest", "--junitxml={junit}"]},
  "conventions": "docs/conventions.md",
  "version": {"file": "pyproject.toml", "pattern": "^version = \"([^\"]+)\""},
  "protected": ["notes"],
  "documents": {"features": "planning/features"},
  "branches": {"feature": "feature/{name}"},
  "settings": {"preset": "standard"}
}
```

| Field | Required | Purpose |
|---|---|---|
| `name` | yes | The name of the project |
| `adapter` | yes | How the project is tested and linted. See [Test and lint commands](#test-and-lint-commands) |
| `conventions` | yes | The coding conventions. See [Conventions](#conventions) |
| `version` | yes | The `file` that contains the version, and a `pattern` whose first group matches it |
| `protected` | no | Paths that Claude can read but not change, such as files that are not in Git |
| `judged_by` | no | Further files that unattended runs cannot change. See [Settings of the tools](#settings-of-the-tools) |
| `documents`, `branches` | no | Folder and branch names. See [Folders and names](#folders-and-names) |
| `settings` | no | Models, reviews, and limits. See [Settings](#settings) |

## Conventions

The file named in `conventions` states how code and tests are written in the project. Every build follows it and every review enforces it, so it has more effect on the generated code than any other file.

- **An existing style guide** can be used directly, in any Markdown format and location. Setup looks for common names, including `CONTRIBUTING.md`.
- **Without one,** setup creates `docs/conventions.md` from a short [template](../templates/conventions.md), to be extended by the project.
- **Suitable content:** structure, naming, error handling, test style, and patterns to use or avoid. Rules that the linter enforces do not need to be repeated.
- **Length:** the entire file is read in every run. Unrelated content should be kept elsewhere.

Unattended runs cannot change this file, because their work is judged by it.

## Folders and names

The default layout can be changed to match an existing project. Fields that are omitted keep their defaults.

| `documents` | Default | Contents |
|---|---|---|
| `milestones` | `docs/milestones` | One document for each milestone |
| `features` | `docs/features` | One document for each feature |
| `documentation` | `docs/documentation` | One document for each system of the product |
| `decisions` | `docs/decisions.md` | Decisions that must not be reversed by mistake |
| `system_map` | `docs/system-map.md` | The systems and their dependencies |

| `branches` | Default |
|---|---|
| `milestone` | `milestone-{nn}-{slug}` |
| `feature` | `feature-{nn}-{slug}` |

In a branch pattern, `{nn}` is a number, `{slug}` consists of lower-case words joined by hyphens, and `{name}` is any name without a slash. A document is named after the last part of its branch:

| Pattern | Branch | Document |
|---|---|---|
| `feature-{nn}-{slug}` | `feature-01-login` | `feature-01-login.md` |
| `feature/{name}` | `feature/login` | `login.md` |
| `PROJ-{nn}-{slug}` | `PROJ-123-login` | `PROJ-123-login.md` |

The two patterns must distinguish a feature from a milestone. The layout should be changed only while no feature is open, and existing documents must be moved by hand.

The working files in `.workflow/` have fixed names. They are temporary and excluded from Git.

## Test and lint commands

With `"adapter": "command"`, the commands are given in `command`. `python .claude/workflow detect` proposes them for Python, JavaScript, TypeScript, and Go.

```json
"adapter": "command",
"command": {
  "test": ["pytest", "--junitxml={junit}"],
  "test_name": ["-k", "{name}"],
  "lint": [["ruff", "check", "{files}"], ["ruff", "format", "--check", "{files}"]],
  "lint_files": "\\.py$",
  "test_files": "^tests/.+\\.py$",
  "test_function": "(?:async )?def\\s+(\\w+)\\s*\\("
}
```

| Field | Purpose |
|---|---|
| `test` | Runs the full suite and writes a JUnit report to `{junit}`. Test files are appended to run part of it |
| `test_name` | Appended to run the single test `{name}` |
| `prepare` | Commands that make a new checkout ready for its tests, such as `[["npm", "ci"]]`. They run only in the clean copies that the workflow tests, never in the project itself |
| `lint` | One or more commands. Each receives the files in place of `{files}` and fails when it finds a problem |
| `lint_files` | A pattern for the files to lint |
| `test_files` | A pattern for the files that contain tests |
| `test_function` | A pattern for the first line of a function, with the name as its first group. For languages with indented blocks |
| `test_prefix` | The beginning of a test's name, which distinguishes tests from helpers. The default is `test`. With an empty text, every function in a test file counts as a test |

The result is taken from the report, not from the exit code. A report without tests is a failure.

With `test_function`, existing tests are protected individually. Without it, an existing test file is protected as a whole, and a task must list the file to change it.

A project without a linter omits `lint`. Style is then checked only by the reviews.

### Settings of the tools

Unattended runs cannot change the files that say how strictly their work is checked. The settings files of common linters, formatters, and test tools, such as `ruff.toml` or `eslint.config.js`, are recognized by name. Others are listed under `judged_by`:

```json
"judged_by": ["tools/style-rules.cfg"]
```

Files that also hold other things, such as `pyproject.toml` or `package.json`, can be changed, because a task may need to. The reviewers of the build are told to check that no setting became less strict.

If a tool does not accept the report path as an argument, a small script in the project can accept it and call the tool.

## Adapters

When commands are not sufficient, the project can provide its own adapter: a Python file with a class named `Adapter`. This applies, for example, to tools that generate files next to the sources or require a new checkout to be prepared.

```json
"adapter": "tools/workflow_adapter.py",
"adapter_options": {"speed": 2}
```

```python
"""How the workflow tests and lints this project."""

from workflow.adapters.base import BaseAdapter


class Adapter(BaseAdapter):
    def missing(self):
        return ""

    def suite_command(self, path, junit, files=(), name=""):
        return ["my-test-tool", "--project", path, "--report", junit, *files]

    def lint(self, paths):
        return self.tool(["my-linter", *paths])

    def is_test_file(self, path):
        return path.startswith("tests/")
```

`adapter_options` is available as `self.config`. [`base.py`](../workflow/adapters/base.py) documents every method. The following are required:

| Method | Returns |
|---|---|
| `missing()` | The reason the tools cannot run, or an empty text |
| `suite_command(path, junit, …)` | The command that runs the suite and writes the report |
| `lint(paths)` | The problems in the given files, or an empty text |
| `is_test_file(path)` | Whether the file contains tests |

Optional methods extend the checks: `functions()` protects individual tests, `is_test()` distinguishes them from helpers when their names do not begin with `test`, `sidecar_source()` associates a generated file with its source, `prepare()` prepares a new checkout, `source_files()` lists the files to lint, `has_lint()` returns `False` for a project without a linter, `variants()` runs the suite in several configurations before a release, and `leftovers()` lists what a finished milestone must not contain.

Unattended runs cannot change the adapter file. This protection does not extend to other files that it imports.

## Settings

Values are applied in this order, and each level overrides the previous one:

1. The defaults
2. A preset: `light`, `standard`, or `thorough`
3. The project: `settings` in `workflow.json`
4. The user: `.workflow/settings.json`, which is not in Git and contains only the settings

`python .claude/workflow settings` lists every value in force and its source. Unknown names and invalid values are reported as errors. Changes apply from the next run.

| Preset | light | standard | thorough |
|---|---|---|---|
| Reviewers, first round | 1 | 2 | 3 |
| Reviewers, later rounds | 1 | 1 | 2 |
| Maximum rounds: spec, build | 1, 2 | 3, 3 | 3, 3 |
| Documentation review | off | on | on |
| Release check | off | on | on |
| Build model | Sonnet | Sonnet | Opus |

| Setting | Default | Purpose |
|---|---|---|
| `models.plan` | `opus` | The model that writes the tasks and verifies the documentation |
| `models.build` | `sonnet` | The model that builds tasks and fixes |
| `models.review` | `opus` | The model that reviews and triages |
| `reviews.<kind>.enabled` | `true` | Whether the `spec`, the `build`, or the `documentation` is reviewed |
| `reviews.<kind>.reviewers` | `2` | The number of reviewers in the first round |
| `reviews.<kind>.recheck_reviewers` | `1` | The number of reviewers in later rounds |
| `reviews.<kind>.max_rounds` | `3` | The maximum number of rounds |
| `release_check.enabled` | `true` | Whether a milestone is checked before its release |
| `usage_limit.action` | `wait` | `wait` until the limit resets, or `stop` |
| `usage_limit.max_waits` | `6` | The number of times one run waits |
| `budget.tokens_per_feature` | `0` | The number of tokens after which a feature stops. 0 means no budget |
| `runs.max_turns` | `100` | The number of turns after which a run counts as stuck |
| `runs.retries` | `2` | The number of times an interrupted run is restarted |
| `runs.suite_timeout_seconds` | `600` | The time limit for the full test suite |
| `notifications.desktop` | `true` | Whether a notification appears when input is required |
| `status_window` | `true` | Whether the [status window](../status-window/) opens when work starts (Windows) |
| `keep_awake` | `true` | Whether the computer is kept awake during the work |
| `main_branch` | `main` | The branch that receives releases |

Models are given by any name that the `--model` option of Claude Code accepts.

The checks before a commit, the protection of tests, the guardrails, and the gates cannot be disabled.
