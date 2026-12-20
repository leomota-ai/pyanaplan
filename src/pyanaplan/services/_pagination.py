"""Shared offset-based pagination helpers for Anaplan Integration API v2.0."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..common.exceptions import PyanaplanValidationError


def _require_non_negative_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PyanaplanValidationError(
            f"Anaplan pagination field '{field_name}' must be a non-negative integer"
        )
    return value


def next_page_offset(
    payload: Any,
    *,
    previous_offset: int | None = None,
    page_record_count: int | None = None,
) -> int | None:
    """Return the next query offset from Anaplan's meta.paging block, or None if complete."""
    if not isinstance(payload, Mapping):
        return None
    meta = payload.get("meta")
    if meta is None:
        return None
    if not isinstance(meta, Mapping):
        raise PyanaplanValidationError("Anaplan pagination metadata has an unexpected shape")
    paging = meta.get("paging")
    if paging is None:
        return None
    if not isinstance(paging, Mapping):
        raise PyanaplanValidationError("Anaplan pagination metadata has an unexpected shape")

    offset = _require_non_negative_int(paging.get("offset"), "offset")
    current_page_size = _require_non_negative_int(
        paging.get("currentPageSize"), "currentPageSize"
    )
    total_size = _require_non_negative_int(paging.get("totalSize"), "totalSize")

    next_offset = offset + current_page_size
    if total_size == 0 or next_offset >= total_size:
        return None
    if current_page_size == 0 or (page_record_count is not None and page_record_count == 0):
        raise PyanaplanValidationError("Anaplan pagination did not advance")
    if previous_offset is not None and next_offset <= previous_offset:
        raise PyanaplanValidationError("Anaplan pagination did not advance")
    return next_offset
