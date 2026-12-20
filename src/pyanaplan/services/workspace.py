"""Workspace API service."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ._base import ServiceBase


class WorkspaceService(ServiceBase):
    """Read and resolve workspaces through Integration API v2.0."""

    def list(self) -> list[Any]:
        records = self._get_paginated_records(
            "/workspaces", "workspaces", params={"tenantDetails": "true"}
        )
        return [self._make(record) for record in records]

    def get(self, workspace_id: str) -> Any:
        self._validate_identifier(workspace_id)
        payload = self._get_json(
            f"/workspaces/{quote(workspace_id, safe='')}", params={"tenantDetails": "true"}
        )
        record = self._single(payload, "workspace")
        return self._make(record)

    def resolve(self, name_or_id: str) -> Any:
        self._validate_identifier(name_or_id)
        try:
            return self.get(name_or_id)
        except PyanaplanNotFoundError:
            pass
        matches = [workspace for workspace in self.list() if workspace.name == name_or_id]
        if not matches:
            raise PyanaplanNotFoundError(f"Workspace {name_or_id!r} was not found")
        if len(matches) > 1:
            raise PyanaplanValidationError(f"Workspace name {name_or_id!r} is ambiguous; use its ID")
        return matches[0]

    @staticmethod
    def _validate_identifier(value: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise PyanaplanValidationError("Workspace identifier must be a non-empty string")

    @staticmethod
    def _single(payload: Any, key: str) -> dict[str, Any]:
        if isinstance(payload, dict) and isinstance(payload.get(key), dict):
            return payload[key]
        if isinstance(payload, dict) and "id" in payload:
            return payload
        raise PyanaplanValidationError("Anaplan resource response has an unexpected shape")

    def _make(self, record: dict[str, Any]) -> Workspace:
        from ..models.workspace import Workspace
        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Workspace response is missing a valid ID")
        from .model import ModelService

        return Workspace(
            id=identifier,
            name=name if isinstance(name, str) else None,
            _service=self,
            _model_service=ModelService(self._transport),
            _raw=record,
        )