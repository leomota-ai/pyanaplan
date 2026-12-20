"""Task API service for starting, listing, refreshing, and polling Anaplan tasks."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..common.exceptions import (
    PyanaplanTaskCancellationError,
    PyanaplanTaskFailedError,
    PyanaplanTaskTimeoutError,
    PyanaplanValidationError,
)
from ..models.task import Task, TaskStatus
from ..transport.protocols import HttpTransport
from ._base import ServiceBase


class TaskService(ServiceBase):
    """Manage asynchronous task execution and polling for executable model resources."""

    _ALLOWED_OWNERS = frozenset({"processes", "imports", "exports", "actions"})

    def __init__(
        self,
        transport: HttpTransport,
        *,
        base_path: str = "/2/0",
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(transport, base_path=base_path)
        self._clock = clock
        self._sleep = sleep

    def start(
        self,
        workspace_id: str,
        model_id: str,
        owner_type: str,
        owner_id: str,
        *,
        locale_name: str = "en_US",
    ) -> Task:
        """Start an asynchronous task for a process, import, export, or action."""
        self._validate_owner(workspace_id, model_id, owner_type, owner_id)
        if not isinstance(locale_name, str) or not locale_name.strip():
            raise PyanaplanValidationError("Task locale_name must be a non-empty string")
        payload = self._post_json(
            self._tasks_path(workspace_id, model_id, owner_type, owner_id),
            json={"localeName": locale_name},
        )
        record = self._single_task(payload)
        return self._make(record, workspace_id, model_id, owner_type, owner_id)

    def list(
        self,
        workspace_id: str,
        model_id: str,
        owner_type: str,
        owner_id: str,
    ) -> list[Task]:
        """List tasks associated with an executable resource."""
        self._validate_owner(workspace_id, model_id, owner_type, owner_id)
        records = self._get_paginated_records(
            self._tasks_path(workspace_id, model_id, owner_type, owner_id),
            "tasks",
        )
        return [
            self._make(record, workspace_id, model_id, owner_type, owner_id)
            for record in records
        ]

    def get(
        self,
        workspace_id: str,
        model_id: str,
        owner_type: str,
        owner_id: str,
        task_id: str,
    ) -> Task:
        """Retrieve the current status of a specific task."""
        self._validate_owner(workspace_id, model_id, owner_type, owner_id)
        self._validate_non_empty(task_id, "Task")
        payload = self._get_json(
            f"{self._tasks_path(workspace_id, model_id, owner_type, owner_id)}/{quote(task_id, safe='')}"
        )
        record = self._single_task(payload)
        return self._make(record, workspace_id, model_id, owner_type, owner_id)

    def refresh(self, task: Task) -> Task:
        """Refresh a Task instance in place from its owner-specific status endpoint."""
        payload = self._get_json(
            f"{self._tasks_path(task.workspace_id, task.model_id, task.owner_type, task.owner_id)}/{quote(task.id, safe='')}"
        )
        record = self._single_task(payload)
        snapshot = self._parse_snapshot(record)
        task._apply_snapshot(**snapshot)
        return task

    def wait(
        self,
        task: Task,
        *,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> Task:
        """Poll a Task until completion, failure, cancellation, or timeout."""
        if isinstance(poll_interval, bool) or not isinstance(poll_interval, (int, float)) or poll_interval < 0:
            raise PyanaplanValidationError("Task poll_interval must be a non-negative number")
        if timeout is not None and (
            isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout < 0
        ):
            raise PyanaplanValidationError("Task timeout must be a non-negative number or None")

        started = self._clock()
        while not task.is_finished:
            elapsed = self._clock() - started
            if timeout is not None and elapsed >= timeout:
                raise PyanaplanTaskTimeoutError(
                    f"Task {task.id!r} timed out after {timeout}s in state {task.status.value}"
                )
            delay = float(poll_interval)
            if timeout is not None:
                delay = min(delay, float(timeout) - elapsed)
            if delay > 0:
                self._sleep(delay)
            self.refresh(task)

        if task.status is TaskStatus.FAILED:
            raise PyanaplanTaskFailedError(task.error or f"Task {task.id!r} failed")
        if task.status is TaskStatus.CANCELLED:
            raise PyanaplanTaskCancellationError(f"Task {task.id!r} was cancelled")
        return task

    def download_failure_dump(
        self,
        task: Task,
        destination: str | Path,
        *,
        overwrite: bool = False,
        read_chunk_size: int = 65536,
    ) -> Path:
        """Download failure-dump chunks for an import task."""
        if task.owner_type != "imports":
            raise PyanaplanValidationError(
                "Failure dump download is only supported for import tasks"
            )
        from .file import FileService

        return FileService(self._transport, base_path=self._base_path).download_dump(
            task.workspace_id,
            task.model_id,
            task.owner_id,
            task.id,
            destination,
            overwrite=overwrite,
            read_chunk_size=read_chunk_size,
        )

    @classmethod
    def _validate_owner(
        cls, workspace_id: str, model_id: str, owner_type: str, owner_id: str
    ) -> None:
        cls._validate_non_empty(workspace_id, "Workspace")
        cls._validate_non_empty(model_id, "Model")
        if owner_type not in cls._ALLOWED_OWNERS:
            raise PyanaplanValidationError(f"Unsupported task owner type {owner_type!r}")
        cls._validate_non_empty(owner_id, "Executable")

    @staticmethod
    def _tasks_path(
        workspace_id: str, model_id: str, owner_type: str, owner_id: str
    ) -> str:
        return (
            f"/workspaces/{quote(workspace_id, safe='')}"
            f"/models/{quote(model_id, safe='')}"
            f"/{owner_type}/{quote(owner_id, safe='')}/tasks"
        )

    @staticmethod
    def _single_task(payload: Any) -> Mapping[str, Any]:
        if isinstance(payload, Mapping):
            candidate = payload.get("task")
            if isinstance(candidate, Mapping):
                return candidate
            if "taskId" in payload or "id" in payload:
                return payload
        raise PyanaplanValidationError("Anaplan task response has an unexpected shape")

    @classmethod
    def _parse_snapshot(cls, record: Mapping[str, Any]) -> dict[str, Any]:
        raw_state = record.get("taskState")
        if raw_state is None and "state" in record:
            raw_state = record.get("state")
        if raw_state is not None and not isinstance(raw_state, str):
            raise PyanaplanValidationError("Task response contains an invalid taskState")

        progress = record.get("progress")
        if progress is not None and (
            isinstance(progress, bool) or not isinstance(progress, (int, float))
        ):
            raise PyanaplanValidationError("Task response contains an invalid progress value")

        current_step = record.get("currentStep")
        if current_step is not None and not isinstance(current_step, str):
            raise PyanaplanValidationError("Task response contains an invalid currentStep")

        result = record.get("result")
        if result is not None and not isinstance(result, Mapping):
            raise PyanaplanValidationError("Task response contains an invalid result block")

        status = cls._map_status(raw_state, result)
        error = cls._extract_error(status, result, current_step)
        return {
            "status": status,
            "raw_state": raw_state,
            "progress": float(progress) if progress is not None else None,
            "current_step": current_step,
            "result": result,
            "error": error,
            "raw": record,
        }

    @staticmethod
    def _map_status(
        raw_state: str | None, result: Mapping[str, Any] | None
    ) -> TaskStatus:
        normalized = (raw_state or "").strip().upper()
        if normalized in {"NOT_STARTED", "STARTING"}:
            return TaskStatus.PENDING
        if normalized in {"IN_PROGRESS", "CANCELLING"}:
            return TaskStatus.RUNNING
        if normalized == "CANCELLED":
            return TaskStatus.CANCELLED
        if normalized == "FAILED":
            return TaskStatus.FAILED
        if normalized == "COMPLETE":
            if result is not None and result.get("successful") is False:
                return TaskStatus.FAILED
            return TaskStatus.COMPLETED
        return TaskStatus.UNKNOWN

    @staticmethod
    def _extract_error(
        status: TaskStatus,
        result: Mapping[str, Any] | None,
        current_step: str | None,
    ) -> str | None:
        if status is not TaskStatus.FAILED:
            return None
        if result is not None:
            for key in ("message", "errorMessage", "failureMessage"):
                value = result.get(key)
                if isinstance(value, str) and value.strip():
                    return value
            details = result.get("details")
            if isinstance(details, list):
                for entry in details:
                    if isinstance(entry, Mapping):
                        text = entry.get("localMessageText") or entry.get("message")
                        if isinstance(text, str) and text.strip():
                            return text
        if current_step and current_step.strip():
            return current_step
        return "Remote task failed"

    def _make(
        self,
        record: Mapping[str, Any],
        workspace_id: str,
        model_id: str,
        owner_type: str,
        owner_id: str,
    ) -> Task:
        task_id = record.get("taskId") if "taskId" in record else record.get("id")
        if not isinstance(task_id, str) or not task_id:
            raise PyanaplanValidationError("Task response is missing a valid taskId")
        snapshot = self._parse_snapshot(record)
        return Task(
            id=task_id,
            workspace_id=workspace_id,
            model_id=model_id,
            owner_type=owner_type,
            owner_id=owner_id,
            service=self,
            **snapshot,
        )
