"""Module API service."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ._base import ServiceBase
from .line_item import LineItemService
from .view import ViewService


class ModuleService(ServiceBase):
    """List, resolve, and write data to model modules through Integration API v2.0."""

    def __init__(self, transport: Any) -> None:
        super().__init__(transport)
        self._line_item_service = LineItemService(transport)
        self._view_service = ViewService(transport)

    def list(self, workspace_id: str, model_id: str, *, model: Any = None) -> list[Any]:
        self._validate(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/modules", "modules"
        )
        return [self._make(record, workspace_id, model_id) for record in records]

    def resolve(
        self, workspace_id: str, model_id: str, name_or_id: str, *, model: Any = None
    ) -> Any:
        self._validate(workspace_id, model_id)
        self._validate_identifier(name_or_id)
        matches = [
            module
            for module in self.list(workspace_id, model_id, model=model)
            if module.id == name_or_id or module.name == name_or_id
        ]
        if not matches:
            raise PyanaplanNotFoundError(
                f"Module {name_or_id!r} was not found in model {model_id!r}"
            )
        if len(matches) > 1:
            raise PyanaplanValidationError(f"Module name or ID {name_or_id!r} is ambiguous")
        return matches[0]

    def write_data(
        self,
        workspace_id: str,
        model_id: str,
        module_id: str,
        cells: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Write cell data by coordinate or name to a module."""
        self._validate(workspace_id, model_id)
        self._validate_identifier(module_id)
        normalized_cells = self._normalize_cell_writes(cells)
        payload = self._post_json(
            f"/models/{quote(model_id, safe='')}/modules/{quote(module_id, safe='')}/data",
            json=normalized_cells,
            headers={"Accept": "application/json"},
        )
        if not isinstance(payload, Mapping):
            raise PyanaplanValidationError("Anaplan cell write response has an unexpected shape")
        return dict(payload)

    @staticmethod
    def _normalize_cell_writes(cells: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        if isinstance(cells, (str, bytes)) or not isinstance(cells, Sequence):
            raise PyanaplanValidationError("cells must be a non-empty sequence of mappings")
        if not cells:
            raise PyanaplanValidationError("cells must not be empty")

        normalized: list[dict[str, Any]] = []
        for index, cell in enumerate(cells):
            if not isinstance(cell, Mapping):
                raise PyanaplanValidationError(f"Cell write at index {index} must be a mapping")
            if "value" not in cell:
                raise PyanaplanValidationError(
                    f"Cell write at index {index} is missing required 'value'"
                )
            has_line_item = any(
                isinstance(cell.get(key), str) and bool(cell.get(key, "").strip())
                for key in ("lineItemId", "lineItemName", "lineItem")
            )
            if not has_line_item:
                raise PyanaplanValidationError(
                    f"Cell write at index {index} must include a non-empty 'lineItemId', "
                    "'lineItemName', or 'lineItem'"
                )
            if "dimensions" in cell and cell["dimensions"] is not None:
                dimensions = cell["dimensions"]
                if isinstance(dimensions, (str, bytes)) or not isinstance(dimensions, Sequence):
                    raise PyanaplanValidationError(
                        f"Cell write at index {index} 'dimensions' must be a sequence of mappings"
                    )
                if not all(isinstance(dim, Mapping) for dim in dimensions):
                    raise PyanaplanValidationError(
                        f"Cell write at index {index} 'dimensions' entries must be mappings"
                    )
            entry = dict(cell)
            if "dimensions" in entry and entry["dimensions"] is not None:
                entry["dimensions"] = [dict(dim) for dim in entry["dimensions"]]
            normalized.append(entry)
        return normalized

    @staticmethod
    def _validate(workspace_id: str, model_id: str) -> None:
        ModuleService._validate_identifier(workspace_id, "Workspace")
        ModuleService._validate_identifier(model_id, "Model")

    @staticmethod
    def _validate_identifier(value: str, resource: str = "Module") -> None:
        if not isinstance(value, str) or not value.strip():
            raise PyanaplanValidationError(f"{resource} identifier must be a non-empty string")

    def _make(self, record: Any, workspace_id: str, model_id: str) -> Any:
        from ..models.module import Module

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Module response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("Module response contains an invalid name")
        return Module(
            id=identifier,
            model_id=model_id,
            workspace_id=workspace_id,
            name=name,
            _service=self,
            _line_item_service=self._line_item_service,
            _view_service=self._view_service,
            _raw=record,
        )
