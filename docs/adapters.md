# Adapters

An adapter tells the workflow how one kind of project is tested and linted. No other code names a language or a tool.

## Most projects: `command`

You give the commands. This is a Python project:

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

| Field | What it is |
|---|---|
| `test` | Runs the whole suite and writes a JUnit report to `{junit}`. Test files are added at the end to run only some |
| `test_name` | Added to run the one test called `{name}` |
| `lint` | Any number of commands. Each gets the files in place of `{files}`, and fails when it finds something |
| `lint_files` | A pattern for the files that are linted |
| `test_files` | A pattern for the files that hold tests |
| `test_function` | A pattern for the first line of a function, with its name as the first group. For languages that indent |

The report decides, not the exit code. A report with zero tests is a failure.

With `test_function`, an existing test is protected on its own: a task may add tests to a file and leave the others alone. Without it, a whole test file is protected as soon as it exists, and a task must name the file to change it.

`python .claude/workflow detect` proposes this for Python, JavaScript, TypeScript, and Go.

**When a tool takes the report's path another way,** put a small script in your project that takes it as an argument, and name the script in `test`.

## Your own

When commands are not enough, your project brings its own adapter: a Python file with a class `Adapter`, anywhere in the repository. It needs nothing but Python, whatever your project is written in.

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

`adapter_options` arrives as `self.config`. [`base.py`](../workflow/adapters/base.py) says what each method answers. These have no default:

| Method | Answers |
|---|---|
| `missing()` | Why the tools cannot run here, or nothing |
| `suite_command(path, junit, …)` | The command that runs the suite and writes the report |
| `lint(paths)` | The problems in these files, or nothing |
| `is_test_file(path)` | Whether a file holds tests |

The others make it better: `functions()` protects single tests, `sidecar_source()` keeps a generated file with its source, `variants()` runs the suite in several ways before a release, `prepare()` makes a fresh checkout ready, `source_files()` names what lint applies to, and `leftovers()` names what a finished milestone must not hold.

Keep it in one file. The workflow is judged by it, so an unattended run may not change it, and that holds for the file `adapter` names, not for others it imports.

`python .claude/workflow doctor` proves it: it runs the tests and the linter for real.
