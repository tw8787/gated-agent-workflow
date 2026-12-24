# Conventions — Godot, GDScript, GUT

How code and tests are written in a Godot project. A task run reads this file before it writes code, and reviews every file it changed against the checklist; the critics hold the code to it. `workflow.json` names it under `conventions`, so another project can name its own.

## Review checklist

What lint cannot check. Apply it to the full content of every file the task changed, not only the diff.

- [ ] Every class has a `##` doc comment: summary line, blank `##` line, then what it is for, how other code uses it, and where it fits (its system, what it depends on, what depends on it).
- [ ] Every public function has a `##` doc comment that says more than its name.
- [ ] No magic numbers in logic or in default arguments, except 0, 1, and -1 where their meaning is obvious. A provisional value is a named constant marked `# PLACEHOLDER:` with what decides the final value.
- [ ] Code order: class_name, extends, doc comment, signals, enums, constants, exports, variables, onready variables, `_init`, virtual methods, public methods, private methods. Public before private.
- [ ] Every member variable, parameter, and return value is typed.
- [ ] Names use the canonical vocabulary (projectile, ability, hp, character, role, monster) and the naming table; private members have one `_` prefix.
- [ ] `#` comments explain why, not what. No commented-out code. No comment contradicts the code. `TODO` uses the `# TODO(feature-nn):` form when the work belongs to a feature.
- [ ] Guard clauses keep the main path at the top level; nesting is three levels or fewer; functions over about 40 lines were considered for splitting.
- [ ] `assert` only for internal invariants. No debug `print()`. Failures use `push_error` / `push_warning` or a return value.
- [ ] Setters and getters only where setting or getting needs extra work.
- [ ] No method, signal, or property is called that does not exist in the codebase or the engine.
- [ ] Tests: named `test_<behavior>_<condition>`, one behavior per test, arrange / act / assert, independent of each other, through the public API. Expected values that come from a placeholder constant use the constant, not the bare number.

## Generated files

`.uid` files. Godot gives every script and shader a `.uid` sidecar file (`foo.gd` → `foo.gd.uid`), and other files refer to it, so it is committed with its file. The test run does not always create it (it missed a `.gdshader` and a script loaded only by a `.tscn`). Before writing the plan: if the task created any `.gd` or `.gdshader` file, run `python scripts/run_tests.py --prepare` to make Godot scan the project, then run `git status --short` and check that every file the task created has its `.uid` next to it. Put each `.uid` in the same commit as its file. If a `.uid` is still missing after the scan, record it on the task as a `- Found:` line and continue. Never write a `.uid` file by hand. If the scan creates a `.uid` for a file the task did not create, delete that new `.uid` file (the task did not make it) and record it as a `- Found:` line.

## Coding conventions

### Formatting

- Tabs for indentation, never spaces. LF line endings, UTF-8 without a byte order mark. One line feed at the end of every file.
- Lines under 100 characters, aiming for under 80. 100 is the hard limit.
- Two blank lines around functions and class definitions. One blank line inside a function, between logical sections.
- One statement per line, except the ternary operator. No semicolons.
- Two indent levels for continuation lines. Arrays, dictionaries, and enums are the exception: one indent level for their continuation lines.
- Trailing comma on the last line in multi-line arrays, dictionaries, and enums. No trailing comma in single-line lists.
- Double quotes for strings; single quotes only to avoid escapes. Format strings with `%`, never by concatenating pieces with `+`.

### Naming

| Item | Convention | Example |
| File names | snake_case | `yaml_parser.gd` |
| Class names | PascalCase | `class_name YAMLParser` |
| Node names | PascalCase | `Camera3D`, `Player` |
| Functions, variables | snake_case | `func load_level():`, `var particle_effect` |
| Signals | past-tense snake_case | `signal door_opened` |
| Constants | CONSTANT_CASE | `const MAX_SPEED = 200` |
| Enum names | PascalCase, singular | `enum Element` |
| Enum members | CONSTANT_CASE, one per line | `EARTH,` |

- One underscore prefix (`_`) marks private functions, variables, and virtual methods to override. Never a double underscore.
- Single-character names only for counters or iterators (`i`, `j`, `k` in a loop). Everywhere else, names are descriptive; do not abbreviate by deleting letters (`calculate_damage`, not `calc_dmg`).
- An unused function parameter is prefixed with `_` (`_body`).

### Canonical vocabulary

| Use | Do not use |
| projectile | bullet (except the genre name bullet-hell) |
| ability | skill |
| hp | health |
| character | unit (a character is a player playable character only; an enemy is a monster or a boss) |
| role | job |
| monster | trash, minion |
| party | squad, team (for the four active characters) |
| run | dungeon run (use `run` for a single attempt) |

A name that uses the wrong word is a wrong name, even if the code works. Rename it in the same commit as the code that introduces it, not in a later cleanup.

### Code order

Every script, in this order: `@tool`, `@icon`, `@static_unload`; `class_name`; `extends`; `##` doc comment; signals; enums; constants; static variables; `@export` variables; remaining regular variables; `@onready` variables; `_static_init()`; remaining static methods; overridden built-in virtual methods (`_init()`, `_enter_tree()`, `_ready()`, `_process()`, `_physics_process()`, then remaining virtual methods); overridden custom methods; remaining methods; inner classes. Within methods and variables, public first, then private. `preload()` calls are constants: they sit in the constants section, with `res://` paths.

### Static typing

- Type every member variable, every function parameter, and every function return value. Use `-> void` for functions that return nothing.
- Locals: prefer `:=` when the type is written on the same line (`var direction := Vector3(1, 2, 3)`); write the type explicitly when it is ambiguous (`var hp: int = 0`, not `var hp := 0`). Do not write a redundant type hint (`var direction: Vector3 = Vector3(1, 2, 3)`).
- A `get_node()` result gets an explicit type (`@onready var hp_bar: ProgressBar = get_node("UI/LifeBar")`).
- When a value can be `null`, the type must say so, and the doc comment says what the `null` case means.

### Warnings and checks

- Treat script warnings as errors. A file that produces a warning is not ready to commit.
- Do not suppress a warning with `@warning_ignore` unless the warning is wrong for that specific line, and then only with a comment on the same line explaining why.

### Signals

- Declare signals at the top of the file, after the doc comment and before enums. Name them in the past tense, snake_case. Type signal parameters.
- Connect signals in code, in `_ready()`, not in the editor. Name handlers `_on_<signal_name>`. Emit with `.emit()`. Do not call another object's method when a signal is the right tool.

### Comments and documentation

- A `##` doc comment for every class (summary line, then a blank `##` line, then what it is for, how it works, how other code uses it, and where it fits: which system it belongs to, what it depends on, what depends on it) and for every public function (one summary line, then parameters and return value if either needs explaining). A private function gets a doc comment when its purpose is not obvious from its name. Do not write a doc comment that restates the function name.
- `#` comments explain the why, not the what. Where a rule comes from a decision, end it with `(decided)`: `docs/decisions.md` holds the reason, and a search there for the subject finds it. Never name a decision by a number.
- `TODO` comments: `# TODO(feature-nn):` when the work belongs to a feature, otherwise `# TODO:`, with a specific date or event for future-dated items.
- `PLACEHOLDER` marks a provisional number, shape, or colour, with what would decide the final value. It carries no feature number.
- Delete commented-out code. Do not write a comment that contradicts the code. Do not put placeholder text in a comment that describes behavior the code does not have.

### Functions

- Small and focused. A function over about 40 lines is considered for splitting. One function, one responsibility; name it with a verb phrase (`take_damage`, `switch_character`, `spawn_projectile`).
- Return early for invalid or edge cases (guard clauses). Keep the main path at the top level.
- At most four parameters; beyond that, group them in a Dictionary, an Array, or a small data class.
- Do not mutate a parameter that has a default value. Do not use a parameter only to pass it straight through to another function.
- A function returns a value or returns `void`, consistently. A function that can fail returns a `bool`, a result value, or `null`, and its doc comment says what the failure means.
- A function named `get_*`, `is_*`, `has_*`, or `calculate_*` reads game state and does not modify it.
- Lambdas are for short callbacks (a signal connection, a sort comparison, a one-line transformation). A lambda longer than a few lines is a named function.
- Do not call a method, signal, or property that does not exist in the codebase or the engine. Check first. If it cannot be found, say so instead of inventing a plausible name.

### Control flow and expressions

- `match` when dispatching on a single value with three or more branches. Ternary only when the whole expression fits on one line; never nest a ternary inside another.
- Do not nest more than three levels deep. A fourth level means a guard clause, an early return, or an extracted helper.
- `for` over `while` for a known collection. Name the loop variable after what it holds, not its index, unless the index is what matters.
- Use the built-in helpers: `clamp`, `min`, `max`, `lerp`, `move_toward`, `is_equal_approx`.
- Prefer `is` checks and typed values over string comparisons for dispatch. Do not compare `node.name` or a string tag to decide what something is.
- Do not compare a boolean to `true` or `false`. Check emptiness with `is_empty()`, not `size() == 0`. Check null with `== null`; do not write `if not target:` when null is meant.
- Prefer `await` and `call_deferred` over manual threads. A thread must not touch nodes directly.
- Randomness goes through a named function or a seeded `RandomNumberGenerator` owned by the object. Never a bare `randf()` / `randi()` in gameplay logic a test must reproduce.

### Errors, asserts, and failure handling

- `assert` is for internal invariants only. Never use it to validate a public function's arguments.
- `push_error` for a condition that should never happen in a shipped game and that the game can survive; `push_warning` for a condition that is suspicious but recoverable. Never `print()` for errors. Remove debug `print()` calls before committing.
- A public function that can fail returns a `bool`, a result value, or `null`, and its doc comment says what the failure means. The caller checks the return. Do not silently do nothing on a failure path.
- Do not ignore a return value that reports an error without a comment saying why.
- Guard runtime lookups: `get_node()` with a path built at runtime, or `load()` with a path determined at runtime — check the result for null immediately, `push_error`, and take the fallback path or return early. `preload()` with a bad path fails at parse time, so there is nothing to guard there.
- Never swallow a failure to make a test pass. If a test fails because the code reports an error, the code or the test is wrong; hiding the error is not a fix.

### Scenes, nodes, and resources

- One script per node type. The script file name matches the class in snake_case; the scene file name matches the root node in snake_case.
- File layout (pinned):

```
res://
  characters/     # playable characters: scene + script + assets together
  monsters/       # monsters and bosses
  projectiles/
  rooms/          # dungeon rooms, hub, vault
  ui/
  systems/        # shared systems, autoloads, the one constants file
  gear/           # weapons, sets, fragments, stash, drop tables
  tests/          # GUT tests, mirroring the source layout
  addons/         # third-party (GUT)
  docs/           # repo docs, with a .gdignore so Godot does not import them
```

- Node names in scenes use PascalCase. A node a script reaches by path is a named child, not an anonymous one.
- Prefer `@onready` variables to cache child node references. Do not call `get_node()` with the same path in several functions. Do not hardcode a node path as a string in more than one place.
- Use `$NodePath` only for a direct child with a short, stable path. Use `get_node()` with an explicit type when the path is longer or built at runtime.
- Values the designer tunes in the editor go in `@export` variables (`@export_range` for numeric values with a meaningful minimum and maximum, `@export_group` / `@export_category` to group them). Values tuned in code go in constants; tunable numbers for a feature go in that feature's tunable constants file. Never the same value in both an export and a constant.
- No magic numbers in logic. A number that means something gets a named constant, an `@export`, or a place in the tunable constants file. Only 0, 1, and -1 may appear bare, and only where their meaning is obvious.
- Autoloads are limited to cross-cutting services: an event bus, save and load, audio, input mapping. Game state lives in the scene or node that owns it. Never hold mutable game state in an autoload.
- Read input through Input Map actions, never hardcoded key codes. Actions, snake_case: `switch_1`, `switch_2`, `switch_3`, `switch_4`, `ability`, `ult`, `pickup`, `recall`.
- Do not reach into another node's private (`_`-prefixed) members. If another node needs the value, the owner exposes it as a public variable, a public function, or a signal.
- Logic lives in scripts. A scene is the tree of nodes and their configured properties.
- Prefer `preload()` over `load()`. Use `load()` only when the path is determined at runtime. Do not call `load()` for the same resource in several places or in a loop: load it once, cache it, reuse it.

### Structure (AI readability)

- One responsibility per class. A class whose name needs `and` in it is two classes.
- Files under 500 lines; aim for 300–500 for a substantial class. To split, extract the subsystem that has its own state and its own tests into its own file with its own `class_name`.
- Keep the public interface small and stable (more than about ten public methods is a sign the class does more than one job). Private members can change freely; public members cannot.
- One class per file, grouped by feature, per the file layout above. Tests mirror the source layout.
- Contain the change: one change, one place. If the same edit is needed in two files, extract the shared part.
- When a change crosses files, search first: list every use of a changed public method or signal, then change them all in the same commit.
- Similar problems use the same pattern. If a second way of doing something is introduced, migrate the old one; if that cannot happen yet, say so in a comment that names the old pattern and why this one differs.
- A system talks to another system through its public interface or through signals, not by reaching into the other system's internals. The dependency direction is one way.

## Testing conventions


- GUT 9.7.1 with Godot 4.7.2. The test directory is `res://tests/` — GUT's default is `res://test/`, singular, so it must be configured explicitly. Configuration lives in `.gutconfig.json` at the project root and in the GUT panel settings; the two must agree.
- Test files are named `test_<script_under_test>.gd` and extend `GutTest`. One test file per script under test. The test layout mirrors the source layout: a script at `characters/player.gd` has its test at `tests/characters/test_player.gd`.
- Test functions are named `test_<behavior>_<condition>`, snake_case, one behavior per test. Multiple asserts on the same behavior are fine.
- Structure each test as arrange, act, assert, separated by blank lines. A test that needs a long setup has a `_before_each()` that builds the shared objects.
- Tests cover deterministic logic only. Visual feel, projectile readability, and whether the game is fun are judged by playing (the manual playtest checklist), not by a test. Godot engine internals are not tested. Do not test the engine's behavior.
- Test via public APIs. Prefer real objects over test doubles (real > fake > stub > mock). A test does not depend on another test having run, and does not depend on the order tests run in. Each test builds its own objects.
- No logic in tests; DAMP over DRY — a little duplication in tests is fine if it keeps each test readable on its own.
- Determinism: randomness in code under test goes through a seeded `RandomNumberGenerator`, so a test can seed it and reproduce the result. A flaky test is a broken test: fix it, do not re-run it until it passes.
- A test must fail before the code exists and pass after it. Run the test and confirm it fails in the test runner output before writing any implementation. Do not write the test and the implementation in the same step. A test for a criterion marked `(no-change)` in the task's Acceptance is the one exception: it is seen failing against a deliberate, temporary break of the code instead, and the break is removed.
- Do not use a test to lock in a bug. If a test fails and the code is wrong, fix the code. If the test is wrong, fix the test and say so in the commit. Never change the code to hide a failure.
- Test files follow the same formatting, naming, and typing rules as game code.
- A run that reports zero tests is a setup failure, not a pass. GUT 9.7.x silently skips test files with parse errors, and silently skips a test that references a class that does not exist. Check the test COUNT, not just the pass/fail color. To see red, the code under test must at least parse: prove red with a stub class whose method exists but is not yet implemented (an assertion failure is visible red), not with a missing class.
