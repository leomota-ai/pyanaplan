"""Line item API service."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from .dimension import DimensionService
from ._base import ServiceBase


class LineItemService(ServiceBase):
    """List and resolve model or module line items through Integration API v2.0."""

    def __init__(self, transport: Any) -> None:
        super().__init__(transport)
        self._dimension_service = DimensionService(transport)

    def list(
        self,
        workspace_id: str,
        model_id: str,
        module_id: str,
        *,
        include_all: bool = False,
    ) -> list[Any]:
        """List line items belonging to a specific module."""
        self._validate(workspace_id, model_id, module_id)
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/modules/{quote(module_id, safe='')}/lineItems",
            "items",
            params={"includeAll": "true"} if include_all else None,
        )
        return [
            self._make(record, workspace_id, model_id, module_id)
            for record in records
        ]

    def resolve(
        self,
        workspace_id: str,
        model_id: str,
        module_id: str,
        name_or_id: str,
        *,
        include_all: bool = False,
    ) -> Any:
        """Resolve a line item by ID or name within a module."""
        self._validate(workspace_id, model_id, module_id)
        self._validate_identifier(name_or_id, "Line item")
        matches = [
            item
            for item in self.list(workspace_id, model_id, module_id, include_all=include_all)
            if item.id == name_or_id or item.name == name_or_id
        ]
        if not matches:
            raise PyanaplanNotFoundError(
                f"Line item {name_or_id!r} was not found in module {module_id!r}"
            )
        id_matches = [item for item in matches if item.id == name_or_id]
        if id_matches:
            if len(id_matches) > 1:
                raise PyanaplanValidationError(
                    f"Line item ID {name_or_id!r} is duplicated in the module response"
                )
            return id_matches[0]
        if len(matches) > 1:
            raise PyanaplanValidationError(f"Line item name {name_or_id!r} is ambiguous")
        return matches[0]

    def list_for_model(
        self,
        workspace_id: str,
        model_id: str,
        *,
        include_all: bool = False,
    ) -> list[Any]:
        """List all line items across a model."""
        self._validate_identifier(workspace_id, "Workspace")
        self._validate_identifier(model_id, "Model")
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/lineItems",
            "items",
            params={"includeAll": "true"} if include_all else None,
        )
        return [
            self._make(record, workspace_id, model_id)
            for record in records
        ]

    def resolve_for_model(
        self,
        workspace_id: str,
        model_id: str,
        name_or_id: str,
        *,
        include_all: bool = False,
    ) -> Any:
        """Resolve a line item by ID or name across a model."""
        self._validate_identifier(workspace_id, "Workspace")
        self._validate_identifier(model_id, "Model")
        self._validate_identifier(name_or_id, "Line item")
        return self._select_unique(
            self.list_for_model(workspace_id, model_id, include_all=include_all),
            name_or_id,
            resource="Line item",
            scope_label=f"model {model_id!r}",
        )

    @staticmethod
    def _validate(*identifiers: str) -> None:
        for label, value in zip(("Workspace", "Model", "Module"), identifiers):
            LineItemService._validate_identifier(value, label)

    @staticmethod
    def _validate_identifier(value: str, resource: str = "Line item") -> None:
        if not isinstance(value, str) or not value.strip():
            raise PyanaplanValidationError(f"{resource} identifier must be a non-empty string")

    def _make(
        self,
        record: Any,
        workspace_id: str,
        model_id: str,
        module_id: str | None = None,
    ) -> Any:
        from ..models.line_item import LineItem

        identifier = record.get("id")
        name = record.get("name")
        record_module_id = record.get("moduleId")
        module_name = record.get("moduleName")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Line item response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("Line item response contains an invalid name")
        if module_id is not None:
            if record_module_id is not None and (
                not isinstance(record_module_id, str) or record_module_id != module_id
            ):
                raise PyanaplanValidationError(
                    "Line item response contains an invalid or mismatched moduleId"
                )
            resolved_module_id: str | None = module_id
        else:
            if record_module_id is not None and (
                not isinstance(record_module_id, str) or not record_module_id
            ):
                raise PyanaplanValidationError("Line item response contains an invalid moduleId")
            resolved_module_id = record_module_id
        if module_name is not None and not isinstance(module_name, str):
            raise PyanaplanValidationError("Line item response contains an invalid module name")
        return LineItem(
            id=identifier,
            name=name,
            workspace_id=workspace_id,
            model_id=model_id,
            module_id=resolved_module_id,
            module_name=module_name,
            _dimension_service=self._dimension_service,
            _raw=record,
        )
