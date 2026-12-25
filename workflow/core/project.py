"""The project's own settings: workflow.json in its root, and the adapter it names.

    {
      "name": "My project",
      "adapter": "command",
      "conventions": "docs/conventions.md",
      "version": {"file": "pyproject.toml", "pattern": "^version = \\"([^\\"]+)\\""},
      "command": {"test": ["pytest", "--junitxml={junit}"]}
    }

Everything the workflow needs to know about a kind of project is behind the
adapter (adapters/base.py). "command" is the one that comes with the workflow.
A path, such as "tools/workflow_adapter.py", names the project's own.
"""

import functools
import importlib
import json
import os
import re
import sys
import types
from dataclasses import dataclass

from workflow.core.files import GitError, git, read_text
from workflow.core.paths import PROJECT_FILE
from workflow.setup import detect


class ConfigError(Exception):
    """workflow.json is missing or wrong."""


def missing_fields(config: dict) -> str:
    """What a workflow.json lacks or has wrong, in words, or ""."""
    version = config.get("version")
    for name, about in (
        ("name", "the name of the project"),
        ("adapter", 'how to test it: "command", or the path of an adapter'),
        ("conventions", "the file with the coding conventions"),
    ):
        if not isinstance(config.get(name), str) or not config[name]:
            return f'{PROJECT_FILE} needs "{name}": {about}.'
    if not isinstance(version, dict) or not all(isinstance(version.get(part), str) for part in ("file", "pattern")):
        return f'{PROJECT_FILE} needs "version": the "file" that holds the version, and the "pattern" that finds it.'
    return ""


def judged_by(config: dict) -> tuple:
    """The project's files that say how a run's work is judged, which a run never changes.

    They are its conventions, its adapter, and what workflow.json lists under "judged_by". The
    settings of the common tools are known by name: see is_tool_settings.
    """
    own = [
        config.get("conventions", ""),
        config.get("adapter", "") if str(config.get("adapter")).endswith(".py") else "",
    ]
    listed = config.get("judged_by", [])
    if not isinstance(listed, list) or not all(isinstance(path, str) and path.strip("./\\ ") for path in listed):
        raise ValueError('"judged_by" must be a list of paths')
    return tuple(path.replace("\\", "/").removeprefix("./").rstrip("/") for path in [*own, *listed] if path)


def is_tool_settings(path: str) -> bool:
    """True for a file that only holds the settings of a linter, a formatter, or a test tool."""
    return path.replace("\\", "/").rpartition("/")[2] in detect.TOOL_SETTINGS


def shared_settings(paths: list[str]) -> list[str]:
    """Those of the paths that hold such settings beside other things."""
    return [path for path in paths if path.rpartition("/")[2] in detect.SHARED_SETTINGS]


@dataclass(frozen=True)
class Project:
    """What workflow.json says."""

    name: str
    adapter: object
    conventions: str
    version_file: str
    version_pattern: str
    protected: tuple = ()
    judged_by: tuple = ()

    def version_on(self, root: str, ref: str) -> str:
        """The version the version file holds on a branch or tag, or ""."""
        try:
            text = git(root, "show", f"{ref}:{self.version_file}")
        except GitError:
            return ""
        found = re.search(self.version_pattern, text, re.MULTILINE)
        return found.group(1) if found else ""


def _own_adapter(root: str, path: str) -> types.ModuleType:
    """The adapter a project brings: a Python file in it, with a class Adapter."""
    file = os.path.realpath(os.path.join(root, path))
    if not file.startswith(os.path.realpath(root) + os.sep):
        raise ConfigError(f"{PROJECT_FILE}: the adapter {path} is not in the project.")
    if not os.path.isfile(file):
        raise ConfigError(f"{PROJECT_FILE}: there is no adapter {path}.")
    module = types.ModuleType("project_adapter")
    module.__file__ = file
    sys.modules[module.__name__] = module
    try:
        # Not imported: that would leave a __pycache__ in the project, which the checks take for a change.
        exec(compile(read_text(file), file, "exec"), module.__dict__)
    except Exception as error:
        raise ConfigError(f"The adapter {path} cannot be loaded: {type(error).__name__}: {error}") from error
    if not hasattr(module, "Adapter"):
        raise ConfigError(f"The adapter {path} has no class Adapter.")
    return module


@functools.cache
def load(root: str) -> Project:
    """Reads workflow.json. Raises ConfigError with the reason when it cannot be used."""
    text = read_text(os.path.join(root, PROJECT_FILE))
    if not text:
        raise ConfigError(f"{PROJECT_FILE} is missing from the project root.")
    try:
        config = json.loads(text)
        lacks = missing_fields(config)
        if lacks:
            raise ConfigError(lacks)
        kind = config["adapter"]
        version = config["version"]
        if kind.endswith(".py"):
            module, given = _own_adapter(root, kind), config.get("adapter_options", {})
        elif re.fullmatch(r"[a-z_]+", kind):
            module, given = importlib.import_module(f"workflow.adapters.{kind}"), config.get(kind, {})
        else:
            raise ConfigError(f"{PROJECT_FILE} names a bad adapter: {kind!r}.")
        return Project(
            name=config["name"],
            adapter=module.Adapter(root, given),
            conventions=config["conventions"],
            version_file=version["file"],
            version_pattern=version["pattern"],
            protected=tuple(path.replace("\\", "/").rstrip("/") for path in config.get("protected", [])),
            judged_by=judged_by(config),
        )
    except ModuleNotFoundError as error:
        raise ConfigError(f"{PROJECT_FILE}: there is no adapter '{kind}'.") from error
    except (ValueError, KeyError, TypeError) as error:
        raise ConfigError(f"{PROJECT_FILE} is wrong: {type(error).__name__}: {error}") from error
