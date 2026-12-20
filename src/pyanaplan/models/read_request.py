"""ViewReadRequest domain object for large-volume asynchronous view reads."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..common.exceptions import PyanaplanError
from .task import TaskStatus

if TYPE_CHECKING:
    from ..services.read_request import ReadRequestService


class ViewReadRequest:
    """Handle for an asynchronous Anaplan view readRequest lifecycle."""

    __slots__ = (
        "_id",
        "_workspace_id",
        "_model_id",
        "_view_id",
        "_export_type",
        "_service",
        "_status",
        "_raw_state",
        "_available_pages",
        "_successful",
        "_url",
        "_deleted",
        "_raw",
    )

    def __init__(
        self,
        *,
        id: str,
        workspace_id: str,
        model_id: str,
        view_id: str,
        export_type: str | None,
        service: ReadRequestService,
        status: TaskStatus = TaskStatus.PENDING,
        raw_state: str | None = None,
        available_pages: int = 0,
        successful: bool | None = None,
        url: str | None = None,
        deleted: bool = False,
        raw: Mapping[str, Any] | None = None,
    ) -> None:
        self._id = id
        self._workspace_id = workspace_id
        self._model_id = model_id
        self._view_id = view_id
        self._export_type = export_type
        self._service = service
        self._status = status
        self._raw_state = raw_state
        self._available_pages = available_pages
        self._successful = successful
        self._url = url
        self._deleted = deleted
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
    def view_id(self) -> str:
        return self._view_id

    @property
    def export_type(self) -> str | None:
        return self._export_type

    @property
    def status(self) -> TaskStatus:
        return self._status

    @property
    def raw_state(self) -> str | None:
        return self._raw_state

    @property
    def available_pages(self) -> int:
        return self._available_pages

    @property
    def successful(self) -> bool | None:
        return self._successful

    @property
    def url(self) -> str | None:
        return self._url

    @property
    def deleted(self) -> bool:
        return self._deleted

    @property
    def raw(self) -> Mapping[str, Any]:
        return dict(self._raw)

    @property
    def is_finished(self) -> bool:
        """Return whether the read request has reached a terminal state."""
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
        available_pages: int,
        successful: bool | None,
        url: str | None,
        raw: Mapping[str, Any],
    ) -> None:
        self._status = status
        self._raw_state = raw_state
        self._available_pages = available_pages
        self._successful = successful
        if url is not None:
            self._url = url
        self._raw = dict(raw)

    def _mark_deleted(self) -> None:
        self._deleted = True

    def refresh(self) -> ViewReadRequest:
        """Perform a single explicit remote status retrieval for this read request."""
        return self._service.refresh(self)

    def wait(
        self,
        *,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> ViewReadRequest:
        """Poll this read request until completion, failure, cancellation, or timeout."""
        return self._service.wait(self, timeout=timeout, poll_interval=poll_interval)

    def download_page(self, page_no: int) -> bytes:
        """Download a single 0-indexed CSV page for this read request."""
        return self._service.download_page(
            self._workspace_id,
            self._model_id,
            self._view_id,
            self._id,
            page_no,
        )

    def iter_pages(
        self, *, start: int = 0, end: int | None = None
    ) -> Iterator[bytes]:
        """Yield CSV page payloads in order from start up to end (or available_pages)."""
        return self._service.iter_pages(self, start=start, end=end)

    def pages(
        self, *, start: int = 0, end: int | None = None
    ) -> list[bytes]:
        """Download and return a list of CSV page payloads."""
        return list(self.iter_pages(start=start, end=end))

    def download_to(
        self,
        destination: str | Path,
        *,
        overwrite: bool = False,
        read_chunk_size: int = 65536,
        deduplicate_headers: bool = True,
    ) -> Path:
        """Atomically stream all available pages into a single local CSV file."""
        return self._service.download_to(
            self,
            destination,
            overwrite=overwrite,
            read_chunk_size=read_chunk_size,
            deduplicate_headers=deduplicate_headers,
        )

    def to_dataframe(
        self, *, deduplicate_headers: bool = True, **read_csv_kwargs: Any
    ) -> Any:
        """Combine all available pages and parse them into a pandas DataFrame."""
        return self._service.to_dataframe(
            self,
            deduplicate_headers=deduplicate_headers,
            **read_csv_kwargs,
        )

    def delete(self) -> None:
        """Delete this read request on Anaplan and free server-side resources."""
        self._service.delete(self)

    def __enter__(self) -> ViewReadRequest:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._deleted:
            return
        if exc_type is not None:
            try:
                self.delete()
            except PyanaplanError:
                pass
            return
        self.delete()

    def __repr__(self) -> str:
        return (
            f"ViewReadRequest(id={self._id!r}, view_id={self._view_id!r}, "
            f"status={self._status.value!r}, available_pages={self._available_pages})"
        )
