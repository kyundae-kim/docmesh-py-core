from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from typing import Any

from .security import mask_sensitive_value


def exception_reason_code(exc: BaseException) -> str:
    """Convert an exception class name to the existing snake-case reason code."""
    name = exc.__class__.__name__
    characters: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index > 0:
            characters.append("_")
        characters.append(char.lower())
    return "".join(characters) or "error"


def serialize_error(error: BaseException) -> dict[str, object]:
    """Serialize any public SDK error through one JSON-safe, secret-safe contract."""
    payload: dict[str, object] = {
        "error_type": type(error).__name__,
        "message": mask_sensitive_value(str(error)) or "***",
        "service": getattr(error, "service", None),
        "reason_code": getattr(error, "reason_code", exception_reason_code(error)),
        "remediation": getattr(error, "remediation", None),
    }
    details: dict[str, object] = {}
    for attribute in ("issues", "result", "failures", "status", "diagnosis"):
        value = getattr(error, attribute, None)
        if value is not None:
            details[attribute] = _json_safe(value)
    if details:
        payload["details"] = details
    return payload


def _json_safe(value: Any) -> object:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return mask_sensitive_value(value) or "***"
    if isinstance(value, BaseException):
        return {
            "error_type": type(value).__name__,
            "message": mask_sensitive_value(str(value)) or "***",
        }
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _json_safe(to_dict())
    if is_dataclass(value):
        serialized = {
            item.name: getattr(value, item.name)
            for item in fields(value)
            if item.name != "client"
        }
        return _json_safe(serialized)
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_json_safe(item) for item in value]
    return mask_sensitive_value(str(value)) or "***"
