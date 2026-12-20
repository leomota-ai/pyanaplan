"""Dimension API service."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanValidationError
from ._base import ServiceBase


class DimensionService(ServiceBase):
    """Inspect model, view, and line-item dimensions through Integration API v2.0."""

    def handle(
        self,
        workspace_id: str,
        model_id: str,
        dimension_id: str,
        *,
        view_id: str | None = None,
        line_item_id: str | None = None,
    ) -> Any:
        """Return a lazy Dimension handle without performing a network request."""
        from ..models.dimension import Dimension

        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(dimension_id, "Dimension")
        if view_id is not None:
            self._validate_non_empty(view_id, "View")
        if line_item_id is not None:
            self._validate_non_empty(line_item_id, "Line item")
        return Dimension(
            id=dimension_id,
            workspace_id=workspace_id,
            model_id=model_id,
            view_id=view_id,
            line_item_id=line_item_id,
            _service=self,
        )

    def items_for_model(
        self, workspace_id: str, model_id: str, dimension_id: str
    ) -> list[dict[str, Any]]:
        """Retrieve all items in a model-level dimension."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(dimension_id, "Dimension")
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/dimensions/{quote(dimension_id, safe='')}/items",
            "items",
        )
        return [self._validate_item(record) for record in records]

    def lookup_items(
        self,
        workspace_id: str,
        model_id: str,
        dimension_id: str,
        *,
        names: Sequence[str] | None = None,
        codes: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Look up dimension items by name and/or code."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(dimension_id, "Dimension")
        body: dict[str, list[str]] = {}
        if names is not None:
            body["names"] = self._validate_lookup_terms(names, "names")
        if codes is not None:
            body["codes"] = self._validate_lookup_terms(codes, "codes")
        if not body:
            raise PyanaplanValidationError(
                "At least one non-empty 'names' or 'codes' sequence must be provided"
            )
        payload = self._post_json(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/dimensions/{quote(dimension_id, safe='')}/items",
            json=body,
        )
        return [self._validate_item(record) for record in self._records(payload, "items")]

    def items_for_view(
        self, workspace_id: str, model_id: str, view_id: str, dimension_id: str
    ) -> list[dict[str, Any]]:
        """Retrieve selected items for a dimension on a view."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(view_id, "View")
        self._validate_non_empty(dimension_id, "Dimension")
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/views/{quote(view_id, safe='')}/dimensions/{quote(dimension_id, safe='')}/items",
            "items",
        )
        return [self._validate_item(record) for record in records]

    def list_for_line_item(
        self, workspace_id: str, model_id: str, line_item_id: str
    ) -> list[Any]:
        """Retrieve dimensions applying to a line item."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(line_item_id, "Line item")
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/lineItems/{quote(line_item_id, safe='')}/dimensions",
            "dimensions",
        )
        return [
            self._make_line_item_dimension(record, workspace_id, model_id, line_item_id)
            for record in records
        ]

    def resolve_for_line_item(
        self, workspace_id: str, model_id: str, line_item_id: str, name_or_id: str
    ) -> Any:
        """Resolve a dimension on a line item by ID or name."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(line_item_id, "Line item")
        self._validate_non_empty(name_or_id, "Dimension")
        items = self.list_for_line_item(workspace_id, model_id, line_item_id)
        return self._select_unique(
            items,
            name_or_id,
            resource="Dimension",
            scope_label=f"line item {line_item_id!r}",
        )

    def items_for_line_item(
        self, workspace_id: str, model_id: str, line_item_id: str, dimension_id: str
    ) -> list[dict[str, Any]]:
        """Retrieve items for a dimension on a line item."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(line_item_id, "Line item")
        self._validate_non_empty(dimension_id, "Dimension")
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/lineItems/{quote(line_item_id, safe='')}/dimensions/{quote(dimension_id, safe='')}/items",
            "items",
        )
        return [self._validate_item(record) for record in records]

    @staticmethod
    def _validate_scope(workspace_id: str, model_id: str) -> None:
        DimensionService._validate_non_empty(workspace_id, "Workspace")
        DimensionService._validate_non_empty(model_id, "Model")

    @staticmethod
    def _validate_lookup_terms(values: Sequence[str], field_name: str) -> list[str]:
        if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
            raise PyanaplanValidationError(
                f"Lookup parameter '{field_name}' must be a sequence of non-empty strings"
            )
        cleaned: list[str] = []
        for entry in values:
            if not isinstance(entry, str) or not entry.strip():
                raise PyanaplanValidationError(
                    f"Lookup parameter '{field_name}' must contain non-empty strings"
                )
            cleaned.append(entry)
        if not cleaned:
            raise PyanaplanValidationError(
                f"Lookup parameter '{field_name}' must not be empty"
            )
        return cleaned

    @staticmethod
    def _validate_item(record: Mapping[str, Any]) -> dict[str, Any]:
        identifier = record.get("id")
        name = record.get("name")
        code = record.get("code")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Dimension item response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("Dimension item response contains an invalid name")
        if code is not None and not isinstance(code, str):
            raise PyanaplanValidationError("Dimension item response contains an invalid code")
        return dict(record)

    def _make_line_item_dimension(
        self,
        record: Mapping[str, Any],
        workspace_id: str,
        model_id: str,
        line_item_id: str,
    ) -> Any:
        from ..models.dimension import Dimension

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Dimension response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("Dimension response contains an invalid name")
        return Dimension(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=name,
            line_item_id=line_item_id,
            _service=self,
            _raw=record,
        )
