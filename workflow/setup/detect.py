"""Says what kind of project a folder holds, and proposes its workflow.json.

A proposal, not a decision: /setup-workflow shows it to the user, asks about
what is listed under "unsure", and proves the commands by running them.
"""

import json
import os
import re

from workflow.core import layout
from workflow.core.files import current_branch, git, git_ok, read_text

STARTER_CONVENTIONS = "docs/conventions.md"
CONVENTIONS = (
    STARTER_CONVENTIONS, "CONVENTIONS.md", "docs/style-guide.md", "docs/styleguide.md", "STYLEGUIDE.md", "STYLE_GUIDE.md",
    "docs/coding-standards.md", "docs/coding-style.md", "CODING_STANDARDS.md",
)  # fmt: skip
# Files that only say how strictly the code is checked. An unattended run changes none of them, wherever they are.
_SCRIPTS = ("js", "cjs", "mjs", "ts", "cts", "mts")
TOOL_SETTINGS = frozenset(
    (
        "ruff.toml", ".ruff.toml", ".flake8", ".pylintrc", "pylintrc", "mypy.ini", ".mypy.ini", "pyrightconfig.json",
        "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", ".coveragerc",
        ".eslintrc", ".eslintrc.json", ".eslintrc.yml", ".eslintrc.yaml", ".eslintignore", "biome.json", "biome.jsonc",
        ".prettierrc", ".prettierrc.json", ".prettierrc.yml", ".prettierrc.yaml", ".prettierignore", "jest.config.json",
        *(f"{tool}.config.{kind}" for tool in ("eslint", "prettier", "jest", "vitest") for kind in _SCRIPTS),
        ".eslintrc.js", ".eslintrc.cjs", ".prettierrc.js", ".prettierrc.cjs",
        ".golangci.yml", ".golangci.yaml", ".golangci.toml", ".golangci.json",
        "gdlintrc", ".gdlintrc", "gdformatrc", ".gdformatrc", ".gutconfig.json",
    )
)  # fmt: skip
# Files that hold such settings beside other things, so a task may need to change them. The reviewers are told.
SHARED_SETTINGS = frozenset(
    ("pyproject.toml", "setup.cfg", "tox.ini", "conftest.py", "package.json", "vite.config.js", "vite.config.ts",
     "tsconfig.json", ".editorconfig", "Makefile")
)  # fmt: skip
CONTRIBUTING = ("CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md")


class _Folder:
    """The files of a project that say what it is."""

    def __init__(self, root: str):
        self.root = root
        self.unsure: list[str] = []

    def text(self, name: str) -> str:
        return read_text(os.path.join(self.root, name))

    def has(self, *names: str) -> str:
        """The first of the files that exists, or ""."""
        return next((name for name in names if os.path.exists(os.path.join(self.root, name))), "")


def _python(at: _Folder) -> dict | None:
    pyproject = at.text("pyproject.toml")
    if not pyproject and not at.has("setup.py", "setup.cfg", "requirements.txt", "tox.ini", "pytest.ini"):
        return None
    everything = "\n".join(at.text(name) for name in ("pyproject.toml", "requirements.txt", "requirements-dev.txt"))
    lint = []
    if "ruff" in everything or at.has("ruff.toml", ".ruff.toml"):
        lint = [["ruff", "check", "{files}"], ["ruff", "format", "--check", "{files}"]]
    elif "flake8" in everything or at.has(".flake8"):
        lint = [["flake8", "{files}"]]
    else:
        at.unsure.append("No linter was found. ruff is a good one for Python.")
    if "pytest" not in everything and not at.has("pytest.ini", "tests/conftest.py", "conftest.py"):
        at.unsure.append("pytest was not found. The workflow needs tests that write a JUnit report, and pytest does.")
    tests = at.has("tests", "test") or "tests"
    return {
        "adapter": "command",
        "version": {"file": "pyproject.toml", "pattern": '^version = "([^"]+)"'},
        "command": {
            "test": ["pytest", "--junitxml={junit}"],
            "test_name": ["-k", "{name}"],
            "lint": lint,
            "lint_files": r"\.py$",
            "test_files": rf"^{tests}/.+\.py$",
            "test_function": r"(?:async )?def\s+(\w+)\s*\(",
        },
    }


def _node(at: _Folder) -> dict | None:
    if not at.has("package.json"):
        return None
    try:
        package = json.loads(at.text("package.json"))
    except ValueError:
        package = {}
    needs = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    lint = []
    if "eslint" in needs:
        lint.append(["npx", "eslint", "{files}"])
    if "@biomejs/biome" in needs:
        lint.append(["npx", "biome", "check", "{files}"])
    if "prettier" in needs:
        lint.append(["npx", "prettier", "--check", "{files}"])
    if not lint:
        at.unsure.append("No linter was found. eslint with prettier, or biome, are good ones.")
    if "vitest" in needs:
        test, name = ["npx", "vitest", "run", "--reporter=junit", "--outputFile={junit}"], ["-t", "{name}"]
    elif "jest" in needs:
        test, name = ["npx", "jest", "--reporters=jest-junit"], ["-t", "{name}"]
        at.unsure.append(
            "jest writes a JUnit report with the jest-junit package, which takes its path from JEST_JUNIT_OUTPUT_FILE, "
            "not from an argument. Wrap both in a script that takes the path."
        )
    else:
        test, name = ["npx", "vitest", "run", "--reporter=junit", "--outputFile={junit}"], ["-t", "{name}"]
        at.unsure.append("Neither vitest nor jest was found. The workflow needs tests that write a JUnit report.")
    locks = {
        "package-lock.json": ["npm", "ci"],
        "pnpm-lock.yaml": ["pnpm", "install", "--frozen-lockfile"],
        "yarn.lock": ["yarn", "install"],
    }
    install = next((command for lock, command in locks.items() if at.has(lock)), ["npm", "install"])
    return {
        "adapter": "command",
        "version": {"file": "package.json", "pattern": r'^\s*"version":\s*"([^"]+)"'},
        "command": {
            "test": test,
            "test_name": name,
            "prepare": [install],
            "lint": lint,
            "lint_files": r"\.(js|jsx|ts|tsx|mjs|cjs)$",
            "test_files": r"(^|/)(tests?|__tests__)/|\.(test|spec)\.[jt]sx?$",
        },
    }


def _go(at: _Folder) -> dict | None:
    if not at.has("go.mod"):
        return None
    at.unsure.append("Go has no version file: name one that holds the version, such as VERSION.")
    return {
        "adapter": "command",
        "version": {"file": "VERSION", "pattern": r"^(\S+)"},
        "command": {
            "test": ["gotestsum", "--junitfile={junit}", "--", "./..."],
            "test_name": ["-run", "{name}"],
            "lint": [["golangci-lint", "run"]],
            "lint_files": r"\.go$",
            "test_files": r"_test\.go$",
            "test_function": r"func\s+(\w+)\s*\(",
        },
    }


def _unknown(at: _Folder) -> dict:
    at.unsure.append(
        "The kind of project was not recognised. Any project works whose tests can write a JUnit report: give the "
        "test command, with {junit} where the report's path goes, and the lint commands, with {files}. When commands "
        "are not enough, the project can bring its own adapter: docs/configuration.md of the workflow says how."
    )
    return {
        "adapter": "command",
        "version": {"file": "VERSION", "pattern": r"^(\S+)"},
        "command": {"test": [], "lint": [], "lint_files": ".", "test_files": "^tests/"},
    }


KINDS = (("Python", _python), ("JavaScript or TypeScript", _node), ("Go", _go))


def _documents(at: _Folder) -> dict:
    """Where the documents go, when the project already keeps its own somewhere else than docs/."""
    here = at.has("docs", "doc", "documentation")
    if here in ("", "docs"):
        taken = [place for place in layout.DOCUMENTS.values() if at.has(place)]
        if taken and not at.has("workflow.json"):
            at.unsure.append(
                f"The project already has {', '.join(taken)}. Choose other places under documents if it is not for this."
            )
        return {}
    at.unsure.append(f"The project keeps its documents in {here}/, so the workflow's are proposed there.")
    return {name: here + place.removeprefix("docs") for name, place in layout.DOCUMENTS.items()}


def _main_branch(root: str) -> str:
    if not git_ok(root, "rev-parse", "--is-inside-work-tree"):
        return ""
    names = git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
    return next((name for name in ("main", "master", "trunk") if name in names), current_branch(root))


def detect(root: str) -> dict:
    """The kind of project, a proposed workflow.json, and what a person should confirm."""
    at = _Folder(root)
    kind, config = "unknown", None
    for name, look in KINDS:
        config = look(at)
        if config:
            kind = name
            break
    config = config or _unknown(at)
    if not at.has(config["version"]["file"]):
        at.unsure.append(f"{config['version']['file']} does not exist. A release writes the version there.")
    elif not re.search(config["version"]["pattern"], at.text(config["version"]["file"]), re.MULTILINE):
        at.unsure.append(f"No version was found in {config['version']['file']}.")
    documents = _documents(at)
    starter = f"{documents['decisions'].rpartition('/')[0]}/conventions.md" if documents else STARTER_CONVENTIONS
    conventions = at.has(starter, *CONVENTIONS)
    contributing = "" if conventions else at.has(*CONTRIBUTING)
    if contributing:
        conventions = contributing
        at.unsure.append(
            f"{contributing} is proposed as the conventions. Every build and review reads the whole file: when little of "
            f"it is about code and tests, put those rules in {starter} instead."
        )
    if not conventions:
        at.unsure.append(
            f"No conventions were found. They shape the code more than any other file. {starter} will be "
            "started from a short template, unless the project's rules are somewhere else."
        )
    branch = _main_branch(root)
    if not branch:
        at.unsure.append("This is not a git repository. The workflow needs one, with a first commit.")
    elif not git(root, "remote").strip():
        at.unsure.append(
            "There is no remote called origin, so nothing is pushed and the work stays on this computer. That is fine to start with."
        )
    settings = {"preset": "standard", **({"main_branch": branch} if branch not in ("", "main") else {})}
    proposal = {
        "name": os.path.basename(os.path.abspath(root)),
        "adapter": config.pop("adapter"),
        "conventions": conventions or starter,
        "version": config.pop("version"),
        "protected": [],
        **({"documents": documents} if documents else {}),
        "settings": settings,
        **config,
    }
    return {"kind": kind, "set_up": bool(at.has("workflow.json")), "proposal": proposal, "unsure": at.unsure}
