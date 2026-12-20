"""View API service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ..common.pandas_adapter import csv_bytes_to_dataframe
from ..models.read_request import ViewReadRequest
from .dimension import DimensionService
from .read_request import ReadRequestService
from ._base import ServiceBase


class ViewService(ServiceBase):
    """List, resolve, and read model and module views through Integration API v2.0."""

    def __init__(
        self,
        transport: Any,
        *,
        read_request_service: ReadRequestService | None = None,
    ) -> None:
        super().__init__(transport)
        self._dimension_service = DimensionService(transport)
        self._read_request_service = (
            read_request_service
            if read_request_service is not None
            else ReadRequestService(transport)
        )

    def list_for_model(
        self,
        workspace_id: str,
        model_id: str,
        *,
        include_subsidiary_views: bool = False,
    ) -> list[Any]:
        """List all views in a model."""
        self._validate_scope(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/views",
            "views",
            params={"includesubsidiaryviews": "true"} if include_subsidiary_views else None,
        )
        return [self._make(record, workspace_id, model_id) for record in records]

    def list_for_module(
        self,
        workspace_id: str,
        model_id: str,
        module_id: str,
        *,
        include_subsidiary_views: bool = False,
    ) -> list[Any]:
        """List all views belonging to a specific module."""
        self._validate_scope(workspace_id, model_id)
        self._validate_identifier(module_id, "Module")
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/modules/{quote(module_id, safe='')}/views",
            "views",
            params={"includesubsidiaryviews": "true"} if include_subsidiary_views else None,
        )
        return [
            self._make(record, workspace_id, model_id, expected_module_id=module_id)
            for record in records
        ]

    def get(self, workspace_id: str, model_id: str, view_id: str) -> Any:
        """Retrieve dimension metadata for a single view by ID."""
        self._validate_scope(workspace_id, model_id)
        self._validate_identifier(view_id, "View")
        payload = self._get_json(
            f"/models/{quote(model_id, safe='')}/views/{quote(view_id, safe='')}"
        )
        record = self._single_view(payload)
        self._validate_axes(record)
        return self._make(record, workspace_id, model_id)

    def resolve_for_model(
        self,
        workspace_id: str,
        model_id: str,
        name_or_id: str,
        *,
        include_subsidiary_views: bool = False,
    ) -> Any:
        """Resolve a view by ID or name within a model."""
        self._validate_scope(workspace_id, model_id)
        self._validate_identifier(name_or_id, "View")
        try:
            return self.get(workspace_id, model_id, name_or_id)
        except PyanaplanNotFoundError:
            pass
        items = self.list_for_model(
            workspace_id,
            model_id,
            include_subsidiary_views=include_subsidiary_views,
        )
        return self._select_unique(items, name_or_id, scope_label=f"model {model_id!r}")

    def resolve_for_module(
        self,
        workspace_id: str,
        model_id: str,
        module_id: str,
        name_or_id: str,
        *,
        include_subsidiary_views: bool = False,
    ) -> Any:
        """Resolve a view by ID or name within a module."""
        self._validate_scope(workspace_id, model_id)
        self._validate_identifier(module_id, "Module")
        self._validate_identifier(name_or_id, "View")
        items = self.list_for_module(
            workspace_id,
            model_id,
            module_id,
            include_subsidiary_views=include_subsidiary_views,
        )
        return self._select_unique(items, name_or_id, scope_label=f"module {module_id!r}")

    def data(
        self,
        model_id: str,
        view_id: str,
        *,
        pages: Mapping[str, str] | str | None = None,
        format: str = "v1",
    ) -> dict[str, Any]:
        """Retrieve cell data for a view (<= 1,000,000 cells) as JSON."""
        self._validate_identifier(model_id, "Model")
        self._validate_identifier(view_id, "View")
        if format != "v1":
            raise PyanaplanValidationError(
                f"Unsupported view data format {format!r}; expected 'v1'"
            )
        params: dict[str, str] = {"format": format}
        formatted_pages = self._format_pages_param(pages)
        if formatted_pages is not None:
            params["pages"] = formatted_pages
        payload = self._get_json(
            self._data_path(model_id, view_id),
            params=params,
            headers={"Accept": "application/json"},
        )
        if not isinstance(payload, Mapping):
            raise PyanaplanValidationError(
                "Anaplan view data response has an unexpected shape"
            )
        return dict(payload)

    def data_csv(
        self,
        model_id: str,
        view_id: str,
        *,
        pages: Mapping[str, str] | str | None = None,
    ) -> bytes:
        """Retrieve cell data for a view (<= 1,000,000 cells) as raw CSV bytes."""
        self._validate_identifier(model_id, "Model")
        self._validate_identifier(view_id, "View")
        formatted_pages = self._format_pages_param(pages)
        params = {"pages": formatted_pages} if formatted_pages is not None else None
        response = self._request(
            "GET",
            self._data_path(model_id, view_id),
            params=params,
            headers={"Accept": "text/csv"},
        )
        return response.content

    def to_dataframe(
        self,
        model_id: str,
        view_id: str,
        *,
        pages: Mapping[str, str] | str | None = None,
        **read_csv_kwargs: Any,
    ) -> Any:
        """Retrieve cell data for a view and parse it into a pandas DataFrame."""
        payload = self.data_csv(model_id, view_id, pages=pages)
        return csv_bytes_to_dataframe(payload, **read_csv_kwargs)

    def create_read_request(
        self,
        workspace_id: str,
        model_id: str,
        view_id: str,
        *,
        export_type: str = "TABULAR_MULTI_COLUMN",
    ) -> ViewReadRequest:
        """Initiate an asynchronous large-volume readRequest for a view."""
        return self._read_request_service.create(
            workspace_id,
            model_id,
            view_id,
            export_type=export_type,
        )

    @staticmethod
    def _data_path(model_id: str, view_id: str) -> str:
        return f"/models/{quote(model_id, safe='')}/views/{quote(view_id, safe='')}/data"

    @staticmethod
    def _format_pages_param(pages: Mapping[str, str] | str | None) -> str | None:
        if pages is None:
            return None
        if isinstance(pages, str):
            stripped = pages.strip()
            if not stripped:
                raise PyanaplanValidationError("pages filter string must be non-empty")
            return stripped
        if isinstance(pages, Mapping):
            if not pages:
                raise PyanaplanValidationError("pages mapping must not be empty")
            pairs: list[str] = []
            for dim_id, item_id in pages.items():
                if not isinstance(dim_id, str) or not dim_id.strip():
                    raise PyanaplanValidationError(
                        "pages dimension IDs must be non-empty strings"
                    )
                if not isinstance(item_id, str) or not item_id.strip():
                    raise PyanaplanValidationError(
                        "pages item IDs must be non-empty strings"
                    )
                pairs.append(f"{dim_id.strip()}:{item_id.strip()}")
            return ",".join(pairs)
        raise PyanaplanValidationError(
            "pages must be a Mapping[str, str], a non-empty string, or None"
        )

    @staticmethod
    def _select_unique(items: list[Any], name_or_id: str, *, scope_label: str) -> Any:
        matches = [
            item for item in items if item.id == name_or_id or item.name == name_or_id
        ]
        if not matches:
            raise PyanaplanNotFoundError(
                f"View {name_or_id!r} was not found in {scope_label}"
            )
        id_matches = [item for item in matches if item.id == name_or_id]
        if id_matches:
            if len(id_matches) > 1:
                raise PyanaplanValidationError(
                    f"View ID {name_or_id!r} is duplicated in the response"
                )
            return id_matches[0]
        if len(matches) > 1:
            raise PyanaplanValidationError(
                f"View name {name_or_id!r} is ambiguous; use its ID"
            )
        return matches[0]

    @staticmethod
    def _validate_scope(workspace_id: str, model_id: str) -> None:
        ViewService._validate_identifier(workspace_id, "Workspace")
        ViewService._validate_identifier(model_id, "Model")

    @staticmethod
    def _validate_identifier(value: str, resource: str = "View") -> None:
        if not isinstance(value, str) or not value.strip():
            raise PyanaplanValidationError(
                f"{resource} identifier must be a non-empty string"
            )

    @staticmethod
    def _single_view(payload: Any) -> Mapping[str, Any]:
        if isinstance(payload, Mapping) and isinstance(payload.get("view"), Mapping):
            return payload["view"]
        if isinstance(payload, Mapping) and ("viewId" in payload or "id" in payload):
            return payload
        raise PyanaplanValidationError("Anaplan view response has an unexpected shape")

    @staticmethod
    def _validate_axes(record: Mapping[str, Any]) -> None:
        for axis in ("columns", "rows", "pages"):
            value = record.get(axis)
            if value is None:
                continue
            if not isinstance(value, list) or not all(
                isinstance(entry, Mapping) for entry in value
            ):
                raise PyanaplanValidationError(
                    f"View response contains an invalid '{axis}' axis"
                )

    def _make(
        self,
        record: Any,
        workspace_id: str,
        model_id: str,
        *,
        expected_module_id: str | None = None,
    ) -> Any:
        from ..models.view import View

        identifier = record.get("id") if "id" in record else record.get("viewId")
        name = record.get("name") if "name" in record else record.get("viewName")
        record_module_id = record.get("moduleId")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("View response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("View response contains an invalid name")
        if record_module_id is not None and (
            not isinstance(record_module_id, str)
            or (expected_module_id is not None and record_module_id != expected_module_id)
        ):
            raise PyanaplanValidationError(
                "View response contains an invalid or mismatched moduleId"
            )
        resolved_module_id = (
            record_module_id if record_module_id is not None else expected_module_id
        )
        return View(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=name,
            module_id=resolved_module_id,
            _service=self,
            _dimension_service=self._dimension_service,
            _raw=record,
        )
