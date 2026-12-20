"""Import API service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ..models.task import Task
from ._base import ServiceBase
from .task import TaskService


class ImportService(ServiceBase):
    """List, resolve, and execute model imports through Integration API v2.0."""

    def __init__(self, transport: Any, *, task_service: TaskService | None = None) -> None:
        super().__init__(transport)
        self._task_service = task_service or TaskService(transport)

    def list(self, workspace_id: str, model_id: str) -> list[Any]:
        """List all imports in a model."""
        self._validate_scope(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/imports",
            "imports",
        )
        return [self._make(record, workspace_id, model_id) for record in records]

    def get(self, workspace_id: str, model_id: str, resource_id: str) -> Any:
        """Retrieve metadata for a single import by ID."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(resource_id, "Import")
        payload = self._get_json(f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/imports/{quote(resource_id, safe='')}")
        if isinstance(payload, Mapping) and isinstance(payload.get("import"), Mapping):
            record = payload["import"]
        elif isinstance(payload, Mapping) and "id" in payload:
            record = payload
        else:
            raise PyanaplanValidationError("Anaplan import response has an unexpected shape")
        return self._make(record, workspace_id, model_id)

    def resolve(self, workspace_id: str, model_id: str, name_or_id: str) -> Any:
        """Resolve a import by ID or name within a model."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(name_or_id, "Import")
        try:
            return self.get(workspace_id, model_id, name_or_id)
        except PyanaplanNotFoundError:
            pass
        items = self.list(workspace_id, model_id)
        return self._select_unique(
            items, name_or_id, resource="Import", scope_label=f"model {model_id!r}"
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
        """Start a import task and optionally wait for completion."""
        task = self._task_service.start(
            workspace_id, model_id, "imports", resource_id, locale_name=locale_name
        )
        if wait:
            return task.wait(timeout=timeout, poll_interval=poll_interval)
        return task

    def tasks(self, workspace_id: str, model_id: str, resource_id: str) -> list[Task]:
        """List tasks recorded for a import."""
        return self._task_service.list(workspace_id, model_id, "imports", resource_id)

    @staticmethod
    def _validate_scope(workspace_id: str, model_id: str) -> None:
        ImportService._validate_non_empty(workspace_id, "Workspace")
        ImportService._validate_non_empty(model_id, "Model")

    def _make(self, record: Mapping[str, Any], workspace_id: str, model_id: str) -> Any:
        from ..models.import_ import Import

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Import response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("Import response contains an invalid name")
        return Import(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=name,
            _service=self,
            _raw=record,
        )
