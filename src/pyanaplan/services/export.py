"""Export API service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ..models.task import Task
from ._base import ServiceBase
from .task import TaskService


class ExportService(ServiceBase):
    """List, resolve, and execute model exports through Integration API v2.0."""

    def __init__(self, transport: Any, *, task_service: TaskService | None = None) -> None:
        super().__init__(transport)
        self._task_service = task_service or TaskService(transport)

    def list(self, workspace_id: str, model_id: str) -> list[Any]:
        """List all exports in a model."""
        self._validate_scope(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/exports",
            "exports",
        )
        return [self._make(record, workspace_id, model_id) for record in records]

    def get(self, workspace_id: str, model_id: str, resource_id: str) -> Any:
        """Retrieve metadata for a single export by ID."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(resource_id, "Export")
        payload = self._get_json(f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/exports/{quote(resource_id, safe='')}")
        if isinstance(payload, Mapping) and isinstance(payload.get("export"), Mapping):
            record = payload["export"]
        elif isinstance(payload, Mapping) and "id" in payload:
            record = payload
        else:
            raise PyanaplanValidationError("Anaplan export response has an unexpected shape")
        return self._make(record, workspace_id, model_id)

    def resolve(self, workspace_id: str, model_id: str, name_or_id: str) -> Any:
        """Resolve a export by ID or name within a model."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(name_or_id, "Export")
        try:
            return self.get(workspace_id, model_id, name_or_id)
        except PyanaplanNotFoundError:
            pass
        items = self.list(workspace_id, model_id)
        return self._select_unique(
            items, name_or_id, resource="Export", scope_label=f"model {model_id!r}"
        )

    def run(
        self,
        workspace_id: str,
        model_id: str,
        resource_id: str,
        *,
        locale_name: str = "en_US",
        wait: bool = False,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> Task:
        """Start a export task and optionally wait for completion."""
        task = self._task_service.start(
            workspace_id, model_id, "exports", resource_id, locale_name=locale_name
        )
        if wait:
            return task.wait(timeout=timeout, poll_interval=poll_interval)
        return task

    def tasks(self, workspace_id: str, model_id: str, resource_id: str) -> list[Task]:
        """List tasks recorded for an export."""
        return self._task_service.list(workspace_id, model_id, "exports", resource_id)

    def to_dataframe(
        self,
        workspace_id: str,
        model_id: str,
        export_id: str,
        *,
        locale_name: str = "en_US",
        timeout: float | None = None,
        poll_interval: float = 1.0,
        encoding: str = "utf-8",
        dtype: Any = str,
        keep_default_na: bool = False,
        **read_csv_kwargs: Any,
    ) -> Any:
        """Execute an export, download its output chunks, and return a pandas DataFrame."""
        from ..common.pandas_adapter import csv_bytes_to_dataframe
        from .file import FileService

        task = self.run(
            workspace_id,
            model_id,
            export_id,
            locale_name=locale_name,
            wait=True,
            timeout=timeout,
            poll_interval=poll_interval,
        )
        file_id = (task.result or {}).get("objectId") or export_id
        if not isinstance(file_id, str) or not file_id:
            file_id = export_id
        payload = FileService(self._transport).download_bytes(
            workspace_id, model_id, file_id
        )
        return csv_bytes_to_dataframe(
            payload,
            encoding=encoding,
            dtype=dtype,
            keep_default_na=keep_default_na,
            **read_csv_kwargs,
        )

    @staticmethod
    def _validate_scope(workspace_id: str, model_id: str) -> None:
        ExportService._validate_non_empty(workspace_id, "Workspace")
        ExportService._validate_non_empty(model_id, "Model")

    def _make(self, record: Mapping[str, Any], workspace_id: str, model_id: str) -> Any:
        from ..models.export import Export

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Export response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("Export response contains an invalid name")
        return Export(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=name,
            _service=self,
            _raw=record,
        )
