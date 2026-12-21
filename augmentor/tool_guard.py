"""Tool preflight, schema checks, and strict responding-model assertions."""

from __future__ import annotations

from typing import Any

from .routing import model_matches


class ToolGuardError(ValueError):
    pass


def _schema_errors(value: Any, schema: dict, path: str = "$" ) -> list[str]:
    if not isinstance(schema, dict):
        return []
    expected = schema.get("type")
    actual = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}.get(expected)
    if actual and (not isinstance(value, actual) or expected == "integer" and isinstance(value, bool)):
        return [f"{path}: expected {expected}"]
    errors: list[str] = []
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required {key}")
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        if schema.get("additionalProperties") is False:
            errors.extend(f"{path}: unknown property {key}" for key in value if key not in props)
        for key, child in props.items():
            if key in value:
                errors.extend(_schema_errors(value[key], child, f"{path}.{key}"))
    if isinstance(value, list) and schema.get("items"):
        for i, item in enumerate(value):
            errors.extend(_schema_errors(item, schema["items"], f"{path}[{i}]"))
    return errors


class ToolGuard:
    def __init__(self, *, expected_model: str | None = None, allow_fallback: bool = False):
        self.expected_model = expected_model
        self.allow_fallback = bool(allow_fallback)

    def preflight(self, available: dict[str, Any] | list[str], required: list[str] | None = None,
                  calls: list[dict] | None = None) -> dict:
        names = set(available if isinstance(available, list) else available.keys())
        missing = [name for name in (required or []) if name not in names]
        errors = list(f"missing tool: {name}" for name in missing)
        for call in calls or []:
            name = str(call.get("name") or "")
            if name not in names:
                errors.append(f"unknown tool call: {name}")
                continue
            schema = available.get(name) if isinstance(available, dict) else None
            if isinstance(schema, dict):
                errors.extend(_schema_errors(call.get("arguments", {}), schema, f"tool.{name}"))
        return {"ok": not errors, "missing": missing, "errors": errors}

    def assert_response(self, response: dict, *, requested_model: str | None = None) -> dict:
        if not isinstance(response, dict):
            raise ToolGuardError("provider response is not an object")
        returned = str(response.get("model") or "")
        expected = requested_model or self.expected_model
        if expected and not model_matches(expected, returned):
            raise ToolGuardError(f"model echo mismatch: requested={expected} returned={returned or '<missing>'}")
        choices = response.get("choices") or []
        message = choices[0].get("message") if isinstance(choices[0], dict) else {}
        message = message if isinstance(message, dict) else {}
        content = message.get("content")
        calls = message.get("tool_calls") or []
        if not str(content or "").strip() and not calls:
            raise ToolGuardError("empty provider response")
        return {"model": returned, "content": str(content or ""), "tool_calls": calls, "ok": True}
