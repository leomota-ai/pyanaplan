"""Action API service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanValidationError
from ..models.task import Task
from ._base import ServiceBase
from .task import TaskService


class ActionService(ServiceBase):
    """List, resolve, and execute model actions through Integration API v2.0."""

    def __init__(self, transport: Any, *, task_service: TaskService | None = None) -> None:
        super().__init__(transport)
        self._task_service = task_service or TaskService(transport)

    def list(self, workspace_id: str, model_id: str) -> list[Any]:
        """List all actions in a model."""
        self._validate_scope(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/actions",
            "actions",
        )
        return [self._make(record, workspace_id, model_id) for record in records]

    def resolve(self, workspace_id: str, model_id: str, name_or_id: str) -> Any:
        """Resolve an action by ID or name within a model."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(name_or_id, "Action")
        items = self.list(workspace_id, model_id)
        return self._select_unique(
            items, name_or_id, resource="Action", scope_label=f"model {model_id!r}"
        )

    def run(
        self,
        workspace_id: str,
        model_id: str,
        action_id: str,
        *,
        locale_name: str = "en_US",
        wait: bool = False,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> Task:
        """Start an action task and optionally wait for completion."""
        task = self._task_service.start(
            workspace_id, model_id, "actions", action_id, locale_name=locale_name
        )
        if wait:
            return task.wait(timeout=timeout, poll_interval=poll_interval)
        return task

    def tasks(self, workspace_id: str, model_id: str, action_id: str) -> list[Task]:
        """List tasks recorded for an action."""
        return self._task_service.list(workspace_id, model_id, "actions", action_id)

    @staticmethod
    def _validate_scope(workspace_id: str, model_id: str) -> None:
        ActionService._validate_non_empty(workspace_id, "Workspace")
        ActionService._validate_non_empty(model_id, "Model")

    def _make(self, record: Mapping[str, Any], workspace_id: str, model_id: str) -> Any:
        from ..models.action import Action

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Action response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("Action response contains an invalid name")
        return Action(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=name,
            _service=self,
            _raw=record,
        )
