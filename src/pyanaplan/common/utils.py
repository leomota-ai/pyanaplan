"""Security-focused utility helpers."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

_SENSITIVE_KEY = re.compile(
    r"(?:authorization|password|passwd|secret|access[_-]?token|refresh[_-]?token|private[_-]?key|credential|api[_-]?key)",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(?i)(\bBearer\s+)[^\s,;]+")
_ASSIGNMENT = re.compile(
    r"(?i)(\b(?:password|passwd|client_secret|access_token|refresh_token|api_key)\b\s*[:=]\s*)([^\s,;&]+)"
)


def redact(value: Any) -> Any:
    """Return a recursively sanitized copy of diagnostic data."""
    if isinstance(value, Mapping):
        return {
            key: "[REDACTED]" if _SENSITIVE_KEY.search(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return _ASSIGNMENT.sub(r"\1[REDACTED]", _BEARER.sub(r"\1[REDACTED]", value))
    return value
