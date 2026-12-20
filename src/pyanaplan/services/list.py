"""List API service."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ..common.pandas_adapter import csv_bytes_to_dataframe
from ._base import ServiceBase


_MAX_LIST_MUTATION_ITEMS = 100_000


class ListService(ServiceBase):
    """List, resolve, and read model lists through Integration API v2.0."""

    def list(self, workspace_id: str, model_id: str) -> list[Any]:
        """List all lists in a model."""
        self._validate_scope(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/lists",
            "lists",
        )
        return [self._make(record, workspace_id, model_id) for record in records]

    def get(self, workspace_id: str, model_id: str, list_id: str) -> Any:
        """Retrieve detailed metadata for a single list by ID."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(list_id, "List")
        payload = self._get_json(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/lists/{quote(list_id, safe='')}"
        )
        record = self._single_list(payload)
        return self._make(record, workspace_id, model_id)

    def resolve(self, workspace_id: str, model_id: str, name_or_id: str) -> Any:
        """Resolve a list by ID or name within a model."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(name_or_id, "List")
        try:
            return self.get(workspace_id, model_id, name_or_id)
        except PyanaplanNotFoundError:
            pass
        items = self.list(workspace_id, model_id)
        return self._select_unique(
            items,
            name_or_id,
            resource="List",
            scope_label=f"model {model_id!r}",
        )

    def items(
        self,
        workspace_id: str,
        model_id: str,
        list_id: str,
        *,
        include_all: bool = False,
    ) -> list[dict[str, Any]]:
        """Retrieve list items as JSON records with automatic offset pagination."""
        self._validate_items_args(workspace_id, model_id, list_id, include_all)
        records = self._get_paginated_records(
            self._items_path(workspace_id, model_id, list_id),
            "listItems",
            "items",
            params={"includeAll": "true"} if include_all else None,
            headers={"Accept": "application/json"},
        )
        return [dict(record) for record in records]

    def items_csv(
        self,
        workspace_id: str,
        model_id: str,
        list_id: str,
        *,
        include_all: bool = False,
    ) -> bytes:
        """Retrieve list items as raw CSV bytes."""
        self._validate_items_args(workspace_id, model_id, list_id, include_all)
        response = self._request(
            "GET",
            self._items_path(workspace_id, model_id, list_id),
            params={"includeAll": "true"} if include_all else None,
            headers={"Accept": "text/csv"},
        )
        return response.content

    def to_dataframe(
        self,
        workspace_id: str,
        model_id: str,
        list_id: str,
        *,
        include_all: bool = False,
        **read_csv_kwargs: Any,
    ) -> Any:
        """Retrieve list items and parse them into a pandas DataFrame."""
        payload = self.items_csv(
            workspace_id,
            model_id,
            list_id,
            include_all=include_all,
        )
        return csv_bytes_to_dataframe(payload, **read_csv_kwargs)

    def add_items(
        self,
        workspace_id: str,
        model_id: str,
        list_id: str,
        items: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Add items transactionally to a list."""
        return self._mutate_items(
            workspace_id,
            model_id,
            list_id,
            items,
            method="POST",
            params={"action": "add"},
        )

    def update_items(
        self,
        workspace_id: str,
        model_id: str,
        list_id: str,
        items: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Update existing items transactionally in a list."""
        return self._mutate_items(
            workspace_id,
            model_id,
            list_id,
            items,
            method="PUT",
        )

    def delete_items(
        self,
        workspace_id: str,
        model_id: str,
        list_id: str,
        items: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Delete items transactionally from a list."""
        return self._mutate_items(
            workspace_id,
            model_id,
            list_id,
            items,
            method="POST",
            params={"action": "delete"},
        )

    def _mutate_items(
        self,
        workspace_id: str,
        model_id: str,
        list_id: str,
        items: Sequence[Mapping[str, Any]],
        *,
        method: str,
        params: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(list_id, "List")
        normalized = self._normalize_mutation_items(items)
        path = self._items_path(workspace_id, model_id, list_id)
        if method == "POST":
            payload = self._post_json(
                path,
                json={"items": normalized},
                params=params,
                headers={"Accept": "application/json"},
            )
        elif method == "PUT":
            payload = self._put_json(
                path,
                json={"items": normalized},
                params=params,
                headers={"Accept": "application/json"},
            )
        else:  # pragma: no cover - internal guard
            raise PyanaplanValidationError(f"Unsupported list mutation method: {method}")
        if not isinstance(payload, Mapping):
            raise PyanaplanValidationError("Anaplan list mutation response has an unexpected shape")
        return dict(payload)

    @staticmethod
    def _normalize_mutation_items(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        if isinstance(items, (str, bytes)) or not isinstance(items, Sequence):
            raise PyanaplanValidationError("items must be a non-empty sequence of mappings")
        if not items:
            raise PyanaplanValidationError("items must not be empty")
        if len(items) > _MAX_LIST_MUTATION_ITEMS:
            raise PyanaplanValidationError(
                f"items cannot exceed {_MAX_LIST_MUTATION_ITEMS} entries per request"
            )
        normalized: list[dict[str, Any]] = []
        for index, item in enumerate(items):
            if not isinstance(item, Mapping) or not item:
                raise PyanaplanValidationError(
                    f"List item at index {index} must be a non-empty mapping"
                )
            normalized.append(dict(item))
        return normalized

    @staticmethod
    def _items_path(workspace_id: str, model_id: str, list_id: str) -> str:
        return (
            f"/workspaces/{quote(workspace_id, safe='')}"
            f"/models/{quote(model_id, safe='')}"
            f"/lists/{quote(list_id, safe='')}/items"
        )

    @staticmethod
    def _validate_items_args(
        workspace_id: str, model_id: str, list_id: str, include_all: bool
    ) -> None:
        ListService._validate_scope(workspace_id, model_id)
        ListService._validate_non_empty(list_id, "List")
        if not isinstance(include_all, bool):
            raise PyanaplanValidationError("include_all must be a boolean")

    @staticmethod
    def _validate_scope(workspace_id: str, model_id: str) -> None:
        ListService._validate_non_empty(workspace_id, "Workspace")
        ListService._validate_non_empty(model_id, "Model")

    @staticmethod
    def _single_list(payload: Any) -> Mapping[str, Any]:
        if isinstance(payload, Mapping):
            for key in ("metadata", "list"):
                candidate = payload.get(key)
                if isinstance(candidate, Mapping):
                    return candidate
            if "id" in payload:
                return payload
        raise PyanaplanValidationError("Anaplan list response has an unexpected shape")

    def _make(self, record: Any, workspace_id: str, model_id: str) -> Any:
        from ..models.list import List

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("List response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("List response contains an invalid name")
        return List(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=name,
            _service=self,
            _raw=record,
        )
