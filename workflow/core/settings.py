"""What a person can change about the workflow, and where each value comes from.

Four layers, each over the one before: the defaults below, a preset, the
project's workflow.json ("settings"), and the person's own
.workflow/settings.json, which git ignores. An unknown name or a wrong type is
an error that names the setting, never a silent default.

The safety rules are not here on purpose: that a run cannot approve its own
work, commit unchecked code, or edit the workflow is what the workflow is.
"""

import copy
import difflib
import json
import os
from dataclasses import dataclass

from workflow.core.files import read_text
from workflow.core.paths import PERSONAL_SETTINGS, PROJECT_FILE

REVIEW = {"enabled": True, "reviewers": 2, "recheck_reviewers": 1, "max_rounds": 3}
DEFAULTS = {
    "models": {"build": "sonnet", "review": "opus", "plan": "opus"},
    "reviews": {"spec": dict(REVIEW), "build": dict(REVIEW), "documentation": dict(REVIEW)},
    "release_check": {"enabled": True},
    "usage_limit": {"action": "wait", "max_waits": 6},
    "budget": {"tokens_per_feature": 0},
    "runs": {"max_turns": 100, "retries": 2, "suite_timeout_seconds": 600},
    "notifications": {"desktop": True},
    "status_window": True,
    "keep_awake": True,
    "main_branch": "main",
}
PRESETS = {
    "light": {
        "reviews": {
            "spec": {"reviewers": 1, "max_rounds": 1},
            "build": {"reviewers": 1, "max_rounds": 2},
            "documentation": {"enabled": False},
        },
        "release_check": {"enabled": False},
    },
    "standard": {},
    "thorough": {
        "models": {"build": "opus"},
        "reviews": {name: {"reviewers": 3, "recheck_reviewers": 2} for name in ("spec", "build", "documentation")},
    },
}
CHOICES = {"usage_limit.action": ("wait", "stop")}
# The smallest value that makes sense. 0 tokens means no budget.
MINIMUM = {"budget.tokens_per_feature": 0, "usage_limit.max_waits": 0, "runs.retries": 0}


class SettingsError(Exception):
    """A setting is unknown or wrong; the message names it and where it is."""


@dataclass(frozen=True)
class Settings:
    """The settings in force, and the layer each came from."""

    values: dict
    sources: dict
    preset: str

    def get(self, name: str):
        """One value by its dotted name, such as "reviews.spec.reviewers"."""
        found = self.values
        for part in name.split("."):
            if not isinstance(found, dict) or part not in found:
                raise SettingsError(f"There is no setting '{name}'.{_suggest(name, self.sources)}")
            found = found[part]
        return found


def _suggest(name: str, known) -> str:
    close = difflib.get_close_matches(name, list(known), 1)
    return f" Did you mean '{close[0]}'?" if close else ""


def _flat(values: dict, prefix: str = "") -> dict:
    flat = {}
    for key, value in values.items():
        name = f"{prefix}{key}"
        flat.update(_flat(value, f"{name}.") if isinstance(value, dict) else {name: value})
    return flat


KNOWN = _flat(DEFAULTS)


def _check(name: str, value, where: str) -> None:
    if name not in KNOWN:
        raise SettingsError(f"{where}: there is no setting '{name}'.{_suggest(name, KNOWN)}")
    expected = type(KNOWN[name])
    if type(value) is not expected:
        words = {bool: "true or false", int: "a whole number", str: "text"}
        raise SettingsError(f"{where}: '{name}' must be {words[expected]}, not {json.dumps(value)}.")
    if name in CHOICES and value not in CHOICES[name]:
        raise SettingsError(f"{where}: '{name}' must be one of: {', '.join(CHOICES[name])}.")
    if expected is int and value < MINIMUM.get(name, 1):
        raise SettingsError(f"{where}: '{name}' must be {MINIMUM.get(name, 1)} or more.")
    if expected is str and not value.strip():
        raise SettingsError(f"{where}: '{name}' is empty.")


def _layer(path: str, where: str, section: str = "") -> dict:
    text = read_text(path)
    try:
        found = json.loads(text) if text else {}
    except ValueError as error:
        raise SettingsError(f"{where} is not valid JSON: {error}") from error
    found = found.get(section, {}) if section and isinstance(found, dict) else found
    if not isinstance(found, dict):
        raise SettingsError(f"{where}: the settings must be an object.")
    return found


def load(root: str) -> Settings:
    """The settings in force for the project at root. Raises SettingsError."""
    project = _layer(os.path.join(root, PROJECT_FILE), PROJECT_FILE, "settings")
    personal = _layer(os.path.join(root, PERSONAL_SETTINGS), PERSONAL_SETTINGS)
    preset = personal.get("preset", project.get("preset", "standard"))
    if preset not in PRESETS:
        raise SettingsError(f"There is no preset '{preset}'. The presets are: {', '.join(PRESETS)}.")
    values, sources = copy.deepcopy(DEFAULTS), dict.fromkeys(KNOWN, "default")
    for where, layer in ((f"preset {preset}", PRESETS[preset]), (PROJECT_FILE, project), (PERSONAL_SETTINGS, personal)):
        for name, value in _flat({key: value for key, value in layer.items() if key != "preset"}).items():
            _check(name, value, where)
            *parents, last = name.split(".")
            place = values
            for part in parents:
                place = place[part]
            place[last] = value
            sources[name] = where
    return Settings(values, sources, preset)
