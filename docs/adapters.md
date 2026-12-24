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

`python .claude/workflow detect` proposes this for Python, JavaScript, TypeScript, Go, and Godot.

**When a tool takes the report's path another way,** put a small script in your project that takes it as an argument, and name the script in `test`.

## Godot: `godot`

Runs the tests with [GUT](https://github.com/bitwes/Gut), and `gdformat` and `gdlint`. It knows about `.uid` and `.import` files, imports a project that was never opened, and runs the suite at three frame rates in the release check.

```json
"adapter": "godot",
"godot": {
  "executable": "tools/godot/Godot_console.exe",
  "source_folders": ["characters", "ui"]
}
```

`executable` is `godot` on your PATH unless you say otherwise. After a build that added classes, close and open the Godot editor: it can hold an old list of them, and then reports errors the game does not have.

## Writing one

When commands are not enough, add `workflow/adapters/<name>.py` with a class `Adapter(BaseAdapter)`, and set `"adapter": "<name>"`. [`base.py`](../workflow/adapters/base.py) says what each method answers. These have no default:

| Method | Answers |
|---|---|
| `missing()` | Why the tools cannot run here, or nothing |
| `suite_command(path, junit, …)` | The command that runs the suite and writes the report |
| `lint(paths)` | The problems in these files, or nothing |
| `is_test_file(path)` | Whether a file holds tests |

The others make it better: `functions()` protects single tests, `sidecar_source()` keeps generated files with their source, `variants()` runs the suite in several ways before a release, `prepare()` makes a fresh checkout ready, and `leftovers()` names what a finished milestone must not hold.

Test it the way `tests/test_runs.py` tests the others: with a stand-in for the engine. Then `doctor` proves it on a real project.
