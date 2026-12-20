"""Shared response parsing for domain services."""

from __future__ import annotations

from typing import Any, Mapping

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ..transport.protocols import HttpTransport
from ._pagination import next_page_offset


class ServiceBase:
    def __init__(self, transport: HttpTransport, *, base_path: str = "/2/0") -> None:
        self._transport = transport
        self._base_path = "/" + base_path.strip("/")

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        json: Any = None,
    ) -> Any:
        kwargs: dict[str, Any] = {"params": params}
        if headers is not None:
            kwargs["headers"] = headers
        if method in ("POST", "PUT"):
            kwargs["json"] = json
        response = self._transport.request(method, f"{self._base_path}{path}", **kwargs)
        response.raise_for_status()
        return response

    def _get_json(
        self,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        response = self._request("GET", path, params=params, headers=headers)
        try:
            return response.json()
        except (ValueError, UnicodeError) as exc:
            raise PyanaplanValidationError("Anaplan returned a malformed JSON response") from exc

    def _post_json(
        self,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        response = self._request("POST", path, json=json, params=params, headers=headers)
        try:
            return response.json()
        except (ValueError, UnicodeError) as exc:
            raise PyanaplanValidationError("Anaplan returned a malformed JSON response") from exc

    def _put_json(
        self,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        response = self._request("PUT", path, json=json, params=params, headers=headers)
        try:
            return response.json()
        except (ValueError, UnicodeError) as exc:
            raise PyanaplanValidationError("Anaplan returned a malformed JSON response") from exc

    def _delete(
        self,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> None:
        self._request("DELETE", path, params=params, headers=headers)

    def _get_paginated_records(
        self,
        path: str,
        *keys: str,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> list[Mapping[str, Any]]:
        """Fetch all pages for a collection endpoint using offset pagination."""
        current_offset: int | None = None
        records: list[Mapping[str, Any]] = []
        while True:
            request_params = (
                params
                if current_offset is None
                else {**(params or {}), "offset": current_offset}
            )
            payload = self._get_json(path, params=request_params, headers=headers)
            page_records = self._records(payload, *keys)
            records.extend(page_records)
            next_offset = next_page_offset(
                payload,
                previous_offset=current_offset,
                page_record_count=len(page_records),
            )
            if next_offset is None:
                break
            current_offset = next_offset
        return records

    @staticmethod
    def _records(payload: Any, *keys: str) -> list[Mapping[str, Any]]:
        if isinstance(payload, list):
            values = payload
        elif isinstance(payload, dict):
            values = None
            for key in keys:
                candidate = payload.get(key)
                if isinstance(candidate, list):
                    values = candidate
                    break
            if values is None:
                if ServiceBase._is_empty_collection_envelope(payload, keys):
                    return []
                raise PyanaplanValidationError("Anaplan collection response has an unexpected shape")
        else:
            raise PyanaplanValidationError("Anaplan collection response has an unexpected shape")
        if not all(isinstance(item, Mapping) for item in values):
            raise PyanaplanValidationError("Anaplan collection contains an invalid resource record")
        return values

    @staticmethod
    def _is_empty_collection_envelope(
        payload: Mapping[str, Any], keys: tuple[str, ...]
    ) -> bool:
        """Return True when Anaplan omits the collection key for an empty result."""
        if any(key in payload for key in keys):
            return False
        meta = payload.get("meta")
        if not isinstance(meta, Mapping):
            return False
        paging = meta.get("paging")
        if not isinstance(paging, Mapping):
            return False
        total_size = paging.get("totalSize")
        current_page_size = paging.get("currentPageSize")
        return (
            (not isinstance(total_size, bool) and total_size == 0)
            or (not isinstance(current_page_size, bool) and current_page_size == 0)
        )

    @staticmethod
    def _validate_non_empty(value: str, resource: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise PyanaplanValidationError(f"{resource} identifier must be a non-empty string")

    @staticmethod
    def _select_unique(
        items: list[Any],
        name_or_id: str,
        *,
        resource: str,
        scope_label: str,
    ) -> Any:
        matches = [
            item for item in items if item.id == name_or_id or item.name == name_or_id
        ]
        if not matches:
            raise PyanaplanNotFoundError(
                f"{resource} {name_or_id!r} was not found in {scope_label}"
            )
        id_matches = [item for item in matches if item.id == name_or_id]
        if id_matches:
            if len(id_matches) > 1:
                raise PyanaplanValidationError(
                    f"{resource} ID {name_or_id!r} is duplicated in the response"
                )
            return id_matches[0]
        if len(matches) > 1:
            raise PyanaplanValidationError(
                f"{resource} name {name_or_id!r} is ambiguous; use its ID"
            )
        return matches[0]
