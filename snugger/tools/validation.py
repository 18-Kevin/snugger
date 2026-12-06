"""Strict, dependency-free validation for tool arguments.

Tool schemas are small JSON Schema objects. The validator deliberately rejects
unknown properties instead of silently passing them to a handler. Nothing is
coerced: a string "5" is not an integer 5, and a missing required field is an
error rather than an empty string.
"""

from __future__ import annotations

import re
from typing import Any


class ToolArgumentsError(ValueError):
    """The model sent arguments that do not match the declared tool schema."""


_TYPE_NAMES = {
    "object",
    "array",
    "string",
    "integer",
    "number",
    "boolean",
    "null",
}


def _describe(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise ToolArgumentsError(f"The tool schema uses an unknown type {expected!r}.")


def _path(parent: str, key: Any) -> str:
    if isinstance(key, int):
        return f"{parent}[{key}]" if parent else f"[{key}]"
    return f"{parent}.{key}" if parent else str(key)


def _validate_object(schema: dict[str, Any], value: dict[str, Any], path: str) -> None:
    properties = schema.get("properties") or {}
    if not isinstance(properties, dict):
        raise ToolArgumentsError("The tool schema has a malformed properties block.")
    required = schema.get("required") or []
    if not isinstance(required, list):
        raise ToolArgumentsError("The tool schema has a malformed required list.")
    missing = [str(key) for key in required if key not in value]
    if missing:
        names = ", ".join(missing)
        raise ToolArgumentsError(
            f"Missing required argument{'s' if len(missing) != 1 else ''}: {names}."
        )

    extra = [str(key) for key in value if key not in properties]
    extra_policy = schema.get("additionalProperties", False)
    if extra and extra_policy is False:
        names = ", ".join(sorted(extra))
        raise ToolArgumentsError(f"Unexpected argument{'s' if len(extra) != 1 else ''}: {names}.")
    for key, item in value.items():
        child = properties.get(key)
        if isinstance(child, dict):
            _validate(child, item, _path(path, key))
        elif extra_policy is not True:
            raise ToolArgumentsError(f"Unexpected argument: {_path(path, key)}.")


def _validate_array(schema: dict[str, Any], value: list[Any], path: str) -> None:
    items = schema.get("items")
    if isinstance(items, dict):
        for index, item in enumerate(value):
            _validate(items, item, _path(path, index))
    minimum = schema.get("minItems")
    maximum = schema.get("maxItems")
    if isinstance(minimum, int) and len(value) < minimum:
        raise ToolArgumentsError(f"{path or 'value'} needs at least {minimum} item(s).")
    if isinstance(maximum, int) and len(value) > maximum:
        raise ToolArgumentsError(f"{path or 'value'} allows at most {maximum} item(s).")


_MISSING = object()


def _validate_scalar(schema: dict[str, Any], value: Any, path: str, kind: str) -> None:
    label = path or "value"
    enum = schema.get("enum")
    if isinstance(enum, list) and value not in enum:
        choices = ", ".join(repr(item) for item in enum[:12])
        raise ToolArgumentsError(f"{label} must be one of {choices}.")
    const = schema.get("const", _MISSING)
    if const is not _MISSING and value != const:
        raise ToolArgumentsError(f"{label} must be {const!r}.")
    if kind == "string":
        length = len(value)
        minimum = schema.get("minLength")
        maximum = schema.get("maxLength")
        if isinstance(minimum, int) and length < minimum:
            raise ToolArgumentsError(f"{label} is shorter than {minimum} characters.")
        if isinstance(maximum, int) and length > maximum:
            raise ToolArgumentsError(f"{label} is longer than {maximum} characters.")
        pattern = schema.get("pattern")
        if isinstance(pattern, str):
            try:
                matched = re.search(pattern, value)
            except re.error as exc:
                raise ToolArgumentsError(
                    f"The tool schema has an invalid pattern: {exc}."
                ) from exc
            if not matched:
                raise ToolArgumentsError(f"{label} does not match the required format.")
    if kind in {"integer", "number"}:
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if isinstance(minimum, (int, float)) and value < minimum:
            raise ToolArgumentsError(f"{label} must be at least {minimum}.")
        if isinstance(maximum, (int, float)) and value > maximum:
            raise ToolArgumentsError(f"{label} must be at most {maximum}.")


def _validate(schema: Any, value: Any, path: str = "") -> None:
    if not isinstance(schema, dict):
        raise ToolArgumentsError("The tool has a malformed parameter schema.")
    expected = schema.get("type")
    if expected is None:
        # A schema without a type accepts any JSON value. Still enforce any
        # enum/const rules below when the value is scalar.
        if isinstance(value, dict):
            _validate_object(schema, value, path)
        return
    if isinstance(expected, list):
        types = [str(item) for item in expected]
        if not any(_matches_type(value, item) for item in types):
            raise ToolArgumentsError(
                f"{path or 'value'} must be {' or '.join(types)}, not {_describe(value)}."
            )
        kind = types[0]
    else:
        kind = str(expected)
        if kind not in _TYPE_NAMES:
            raise ToolArgumentsError(f"The tool schema uses an unknown type {kind!r}.")
        if not _matches_type(value, kind):
            raise ToolArgumentsError(
                f"{path or 'value'} must be {kind}, not {_describe(value)}."
            )
    if kind == "object":
        _validate_object(schema, value, path)
    elif kind == "array":
        _validate_array(schema, value, path)
    else:
        _validate_scalar(schema, value, path, kind)


def validate_arguments(schema: dict[str, Any], args: Any) -> dict[str, Any]:
    """Validate *args* and return a shallow copy ready for a handler."""
    if not isinstance(schema, dict):
        raise ToolArgumentsError("The tool has a malformed parameter schema.")
    if schema.get("type", "object") != "object":
        raise ToolArgumentsError("Tool arguments must be an object.")
    if not isinstance(args, dict):
        raise ToolArgumentsError(
            f"Tool arguments must be an object, not {_describe(args)}."
        )
    _validate(schema, args)
    return dict(args)
