"""Task domain object and status enum for remote asynchronous operations."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping

if TYPE_CHECKING:
    from ..services.task import TaskService


class TaskStatus(str, Enum):
    """Normalized lifecycle states for Anaplan asynchronous tasks."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class Task:
    """Handle for an asynchronous Anaplan task bound to an executable owner."""

    __slots__ = (
        "_id",
        "_workspace_id",
        "_model_id",
        "_owner_type",
        "_owner_id",
        "_service",
        "_status",
        "_raw_state",
        "_progress",
        "_current_step",
        "_result",
        "_error",
        "_raw",
    )

    def __init__(
        self,
        *,
        id: str,
        workspace_id: str,
        model_id: str,
        owner_type: str,
        owner_id: str,
        service: TaskService,
        status: TaskStatus = TaskStatus.PENDING,
        raw_state: str | None = None,
        progress: float | None = None,
        current_step: str | None = None,
        result: Mapping[str, Any] | None = None,
        error: str | None = None,
        raw: Mapping[str, Any] | None = None,
    ) -> None:
        self._id = id
        self._workspace_id = workspace_id
        self._model_id = model_id
        self._owner_type = owner_type
        self._owner_id = owner_id
        self._service = service
        self._status = status
        self._raw_state = raw_state
        self._progress = progress
        self._current_step = current_step
        self._result = dict(result) if result is not None else None
        self._error = error
        self._raw = dict(raw) if raw is not None else {}

    @property
    def id(self) -> str:
        return self._id

    @property
    def workspace_id(self) -> str:
        return self._workspace_id

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def owner_type(self) -> str:
        return self._owner_type

    @property
    def owner_id(self) -> str:
        return self._owner_id

    @property
    def status(self) -> TaskStatus:
        return self._status

    @property
    def raw_state(self) -> str | None:
        return self._raw_state

    @property
    def progress(self) -> float | None:
        return self._progress

    @property
    def current_step(self) -> str | None:
        return self._current_step

    @property
    def result(self) -> Mapping[str, Any] | None:
        return dict(self._result) if self._result is not None else None

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def raw(self) -> Mapping[str, Any]:
        return dict(self._raw)

    @property
    def is_finished(self) -> bool:
        """Return whether the task has reached a terminal state."""
        return self._status in {
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        }

    def _apply_snapshot(
        self,
        *,
        status: TaskStatus,
        raw_state: str | None,
        progress: float | None,
        current_step: str | None,
        result: Mapping[str, Any] | None,
        error: str | None,
        raw: Mapping[str, Any],
    ) -> None:
        self._status = status
        self._raw_state = raw_state
        self._progress = progress
        self._current_step = current_step
        self._result = dict(result) if result is not None else None
        self._error = error
        self._raw = dict(raw)

    def refresh(self) -> Task:
        """Perform a single explicit remote status retrieval for this task."""
        return self._service.refresh(self)

    @property
    def has_failure_dump(self) -> bool:
        """Return whether Anaplan reported an import failure dump for this task."""
        return bool(self._result and self._result.get("failureDumpAvailable"))

    def download_failure_dump(
        self,
        destination: str | Path,
        *,
        overwrite: bool = False,
        read_chunk_size: int = 65536,
    ) -> Path:
        """Download import failure-dump chunks safely into a local file."""
        return self._service.download_failure_dump(
            self,
            destination,
            overwrite=overwrite,
            read_chunk_size=read_chunk_size,
        )

    def wait(
        self,
        *,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> Task:
        """Poll this task until it reaches a terminal state or times out."""
        return self._service.wait(self, timeout=timeout, poll_interval=poll_interval)

    def __repr__(self) -> str:
        return (
            f"Task(id={self._id!r}, owner_type={self._owner_type!r}, "
            f"owner_id={self._owner_id!r}, status={self._status.value!r})"
        )
