"""The project's own settings: workflow.json in its root, and the adapter it names.

    {
      "name": "My Game",
      "adapter": "godot",
      "conventions": ".claude/workflow/conventions/godot.md",
      "version": {"file": "project.godot", "pattern": "^config/version=\\"([^\\"]+)\\""},
      "godot": {"executable": "tools/godot/Godot_console.exe"}
    }

Everything the workflow needs to know about a kind of project is behind the
adapter (adapters/base.py); no other module names an engine or a language.
"""

import functools
import importlib
import json
import os
import re
from dataclasses import dataclass

from workflow.core.files import GitError, git, read_text
from workflow.core.paths import PROJECT_FILE


class ConfigError(Exception):
    """workflow.json is missing or wrong."""


@dataclass(frozen=True)
class Project:
    """What workflow.json says."""

    name: str
    adapter: object
    conventions: str
    version_file: str
    version_pattern: str
    protected: tuple = ()

    def version_on(self, root: str, ref: str) -> str:
        """The version the version file holds on a branch or tag, or ""."""
        try:
            text = git(root, "show", f"{ref}:{self.version_file}")
        except GitError:
            return ""
        found = re.search(self.version_pattern, text, re.MULTILINE)
        return found.group(1) if found else ""


@functools.cache
def load(root: str) -> Project:
    """Reads workflow.json. Raises ConfigError with the reason when it cannot be used."""
    text = read_text(os.path.join(root, PROJECT_FILE))
    if not text:
        raise ConfigError(f"{PROJECT_FILE} is missing from the project root.")
    try:
        config = json.loads(text)
        kind = config["adapter"]
        version = config["version"]
        if not re.fullmatch(r"[a-z_]+", kind):
            raise ConfigError(f"{PROJECT_FILE} names a bad adapter: {kind!r}.")
        module = importlib.import_module(f"workflow.adapters.{kind}")
        return Project(
            name=config["name"],
            adapter=module.Adapter(root, config.get(kind, {})),
            conventions=config["conventions"],
            version_file=version["file"],
            version_pattern=version["pattern"],
            protected=tuple(path.replace("\\", "/").rstrip("/") for path in config.get("protected", [])),
        )
    except ModuleNotFoundError as error:
        raise ConfigError(f"{PROJECT_FILE}: there is no adapter '{kind}'.") from error
    except (ValueError, KeyError, TypeError) as error:
        raise ConfigError(f"{PROJECT_FILE} is wrong: {type(error).__name__}: {error}") from error
