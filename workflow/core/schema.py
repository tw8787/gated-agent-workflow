"""The JSON Schemas in workflow/schemas/, and a check for the part of the language they use.

Python has no JSON Schema in its library, and this package has no dependencies.
The schemas keep to: type, properties, required, additionalProperties, enum,
items, minimum, pattern, and minLength.
"""

import functools
import json
import os
import re

from workflow import PACKAGE

FOLDER = os.path.join(PACKAGE, "schemas")
TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}


@functools.cache
def load(name: str) -> dict:
    """A schema by its file name without .schema.json."""
    with open(os.path.join(FOLDER, f"{name}.schema.json"), encoding="utf-8") as handle:
        return json.load(handle)


def for_agent(name: str) -> str:
    """The schema on one line, without what only a person reads."""

    def plain(value):
        if isinstance(value, dict):  # a property may be called title too: only the note, a text, goes
            notes = {key for key in ("$schema", "title") if isinstance(value.get(key), str)}
            return {key: plain(one) for key, one in value.items() if key not in notes}
        return [plain(one) for one in value] if isinstance(value, list) else value

    return json.dumps(plain(load(name)), separators=(",", ":"))


def event_problems(event: dict) -> list[str]:
    """Every way an event breaks its schema, its data included. A field the schema does not name is one."""
    whole = load("event")
    data = whole["$defs"].get(event.get("type"), {})
    unknown = [f"data has an unknown '{name}'" for name in event.get("data", {}) if name not in data["properties"]]
    return [*problems(event, whole, "event"), *problems(event.get("data"), data, "data"), *unknown]


def problems(value, schema: dict, where: str = "result") -> list[str]:
    """Every way the value breaks the schema, or []."""
    allowed = schema.get("type")
    if allowed:
        names = [allowed] if isinstance(allowed, str) else allowed
        is_bool = isinstance(value, bool)
        if not any(isinstance(value, TYPES[name]) and (not is_bool or name == "boolean") for name in names):
            return [f"{where} is not {' or '.join(names)}"]
    found = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where} is {value!r}, not one of {', '.join(map(str, schema['enum']))}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            found.append(f"{where} is empty")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            found.append(f"{where} does not match {schema['pattern']}")
    if "minimum" in schema and isinstance(value, (int, float)) and value < schema["minimum"]:
        found.append(f"{where} is below {schema['minimum']}")
    if isinstance(value, dict):
        known = schema.get("properties", {})
        found += [f"{where} has no '{name}'" for name in schema.get("required", []) if name not in value]
        if schema.get("additionalProperties") is False:
            found += [f"{where} has an unknown '{name}'" for name in value if name not in known]
        for name, one in value.items():
            if name in known:
                found += problems(one, known[name], f"{where}.{name}")
    if isinstance(value, list) and "items" in schema:
        for index, one in enumerate(value):
            found += problems(one, schema["items"], f"{where}[{index}]")
    return found
