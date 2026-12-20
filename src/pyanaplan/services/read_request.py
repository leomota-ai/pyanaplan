"""ReadRequest API service for large-volume asynchronous view reads."""

from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..common.exceptions import (
    PyanaplanDownloadError,
    PyanaplanError,
    PyanaplanTaskCancellationError,
    PyanaplanTaskFailedError,
    PyanaplanTaskTimeoutError,
    PyanaplanValidationError,
)
from ..common.pandas_adapter import csv_bytes_to_dataframe
from ..models.read_request import ViewReadRequest
from ..models.task import TaskStatus
from ..transport.protocols import HttpTransport
from ._base import ServiceBase


class ReadRequestService(ServiceBase):
    """Manage asynchronous large-volume view readRequests through Integration API v2.0."""

    ALLOWED_EXPORT_TYPES = frozenset(
        {
            "GRID_CURRENT_PAGE",
            "GRID_ALL_PAGES",
            "TABULAR_SINGLE_COLUMN",
            "TABULAR_MULTI_COLUMN",
        }
    )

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

    def create(
        self,
        workspace_id: str,
        model_id: str,
        view_id: str,
        *,
        export_type: str = "TABULAR_MULTI_COLUMN",
    ) -> ViewReadRequest:
        """Initiate an asynchronous large-volume view read request."""
        self._validate_scope(workspace_id, model_id, view_id)
        if not isinstance(export_type, str) or export_type not in self.ALLOWED_EXPORT_TYPES:
            raise PyanaplanValidationError(
                f"Unsupported readRequest export_type {export_type!r}; "
                f"expected one of {sorted(self.ALLOWED_EXPORT_TYPES)}"
            )
        payload = self._post_json(
            self._collection_path(workspace_id, model_id, view_id),
            json={"exportType": export_type},
            headers={"Accept": "application/json"},
        )
        record = self._single_record(payload)
        return self._make(
            record,
            workspace_id,
            model_id,
            view_id,
            export_type=export_type,
        )

    def get(
        self,
        workspace_id: str,
        model_id: str,
        view_id: str,
        request_id: str,
        *,
        export_type: str | None = None,
    ) -> ViewReadRequest:
        """Retrieve the current status of a view read request."""
        self._validate_scope(workspace_id, model_id, view_id)
        self._validate_non_empty(request_id, "Read request")
        payload = self._get_json(
            self._item_path(workspace_id, model_id, view_id, request_id),
            headers={"Accept": "application/json"},
        )
        record = self._single_record(payload)
        return self._make(
            record,
            workspace_id,
            model_id,
            view_id,
            export_type=export_type,
        )

    def refresh(self, request: ViewReadRequest) -> ViewReadRequest:
        """Refresh a ViewReadRequest instance in place from Anaplan."""
        payload = self._get_json(
            self._item_path(
                request.workspace_id,
                request.model_id,
                request.view_id,
                request.id,
            ),
            headers={"Accept": "application/json"},
        )
        record = self._single_record(payload)
        snapshot = self._parse_snapshot(record)
        request._apply_snapshot(**snapshot)
        return request

    def wait(
        self,
        request: ViewReadRequest,
        *,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> ViewReadRequest:
        """Poll a ViewReadRequest until completion, failure, cancellation, or timeout."""
        if (
            isinstance(poll_interval, bool)
            or not isinstance(poll_interval, (int, float))
            or poll_interval < 0
        ):
            raise PyanaplanValidationError(
                "Read request poll_interval must be a non-negative number"
            )
        if timeout is not None and (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or timeout < 0
        ):
            raise PyanaplanValidationError(
                "Read request timeout must be a non-negative number or None"
            )

        started = self._clock()
        while not request.is_finished:
            elapsed = self._clock() - started
            if timeout is not None and elapsed >= timeout:
                raise PyanaplanTaskTimeoutError(
                    f"Read request {request.id!r} timed out after {timeout}s in state {request.status.value}"
                )
            delay = float(poll_interval)
            if timeout is not None:
                delay = min(delay, float(timeout) - elapsed)
            if delay > 0:
                self._sleep(delay)
            self.refresh(request)

        if request.status is TaskStatus.FAILED:
            raise PyanaplanTaskFailedError(
                f"Read request {request.id!r} failed"
            )
        if request.status is TaskStatus.CANCELLED:
            raise PyanaplanTaskCancellationError(
                f"Read request {request.id!r} was cancelled"
            )
        return request

    def download_page(
        self,
        workspace_id: str,
        model_id: str,
        view_id: str,
        request_id: str,
        page_no: int,
    ) -> bytes:
        """Download a single 0-indexed CSV page of a read request."""
        self._validate_scope(workspace_id, model_id, view_id)
        self._validate_non_empty(request_id, "Read request")
        self._validate_page_no(page_no, "page_no")
        response = self._request(
            "GET",
            self._page_path(workspace_id, model_id, view_id, request_id, page_no),
            headers={"Accept": "text/csv"},
        )
        return response.content

    def iter_pages(
        self,
        request: ViewReadRequest,
        *,
        start: int = 0,
        end: int | None = None,
    ) -> Iterator[bytes]:
        """Yield CSV page payloads in order from start up to end (or available_pages)."""
        self._validate_page_no(start, "start")
        stop = request.available_pages if end is None else end
        self._validate_page_no(stop, "end")
        if stop < start:
            raise PyanaplanValidationError("end page index must be >= start")
        for page_no in range(start, stop):
            yield self.download_page(
                request.workspace_id,
                request.model_id,
                request.view_id,
                request.id,
                page_no,
            )

    def download_to(
        self,
        request: ViewReadRequest,
        destination: str | Path,
        *,
        overwrite: bool = False,
        read_chunk_size: int = 65536,
        deduplicate_headers: bool = True,
    ) -> Path:
        """Atomically stream all available pages into a single local CSV file."""
        dest = self._prepare_destination(
            destination, overwrite=overwrite, read_chunk_size=read_chunk_size
        )
        tmp_path: Path | None = None
        handle = None
        try:
            handle = tempfile.NamedTemporaryFile(
                mode="wb",
                dir=dest.parent,
                prefix=".pyanaplan-",
                suffix=".tmp",
                delete=False,
            )
            tmp_path = Path(handle.name)
            for chunk in self._iter_combined_csv_chunks(
                request,
                deduplicate_headers=deduplicate_headers,
                read_chunk_size=read_chunk_size,
            ):
                handle.write(chunk)
            handle.close()
            handle = None
            if dest.exists() and not overwrite:
                raise PyanaplanDownloadError(f"Destination already exists: {dest}")
            os.replace(tmp_path, dest)
            tmp_path = None
            return dest
        except PyanaplanError:
            raise
        except OSError as exc:
            raise PyanaplanDownloadError(f"Failed to write downloaded file: {exc}") from exc
        finally:
            if handle is not None and not handle.closed:
                handle.close()
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def to_dataframe(
        self,
        request: ViewReadRequest,
        *,
        deduplicate_headers: bool = True,
        **read_csv_kwargs: Any,
    ) -> Any:
        """Combine all available pages and parse them into a pandas DataFrame."""
        if request.available_pages <= 0:
            raise PyanaplanValidationError(
                "Read request has no available pages to load into a DataFrame"
            )
        combined = b"".join(
            self._iter_combined_csv_chunks(
                request,
                deduplicate_headers=deduplicate_headers,
                read_chunk_size=65536,
            )
        )
        return csv_bytes_to_dataframe(combined, **read_csv_kwargs)

    def delete(self, request: ViewReadRequest) -> None:
        """Delete a ViewReadRequest on Anaplan and mark the handle as deleted."""
        self.delete_by_id(
            request.workspace_id,
            request.model_id,
            request.view_id,
            request.id,
        )
        request._mark_deleted()

    def delete_by_id(
        self,
        workspace_id: str,
        model_id: str,
        view_id: str,
        request_id: str,
    ) -> None:
        """Delete a view read request by ID."""
        self._validate_scope(workspace_id, model_id, view_id)
        self._validate_non_empty(request_id, "Read request")
        self._delete(
            self._item_path(workspace_id, model_id, view_id, request_id),
            headers={"Accept": "application/json"},
        )

    def _iter_page_stream(
        self,
        workspace_id: str,
        model_id: str,
        view_id: str,
        request_id: str,
        page_no: int,
        *,
        read_chunk_size: int,
    ) -> Iterator[bytes]:
        path = self._page_path(workspace_id, model_id, view_id, request_id, page_no)
        stream_fn = getattr(self._transport, "stream", None)
        if callable(stream_fn):
            stream_resp = stream_fn(
                "GET",
                f"{self._base_path}{path}",
                headers={"Accept": "text/csv"},
            )
            with stream_resp:
                stream_resp.raise_for_status()
                yield from stream_resp.iter_bytes(read_chunk_size)
            return
        content = self.download_page(workspace_id, model_id, view_id, request_id, page_no)
        if content:
            yield content

    def _iter_combined_csv_chunks(
        self,
        request: ViewReadRequest,
        *,
        deduplicate_headers: bool,
        read_chunk_size: int,
    ) -> Iterator[bytes]:
        normalized_header: bytes | None = None
        last_ended_with_newline = True
        has_written_any = False

        for page_no in range(request.available_pages):
            page_chunks = self._iter_page_stream(
                request.workspace_id,
                request.model_id,
                request.view_id,
                request.id,
                page_no,
                read_chunk_size=read_chunk_size,
            )
            if not deduplicate_headers:
                for part in page_chunks:
                    if not part:
                        continue
                    if has_written_any and not last_ended_with_newline:
                        yield b"\n"
                    yield part
                    has_written_any = True
                    last_ended_with_newline = part.endswith(b"\n")
                continue

            buffer = b""
            header_handled = False
            for part in page_chunks:
                if not part:
                    continue
                if header_handled:
                    yield part
                    has_written_any = True
                    last_ended_with_newline = part.endswith(b"\n")
                    continue

                buffer += part
                newline_idx = buffer.find(b"\n")
                if newline_idx == -1:
                    continue

                first_line = buffer[: newline_idx + 1]
                rest = buffer[newline_idx + 1 :]
                buffer = b""
                header_handled = True

                if page_no == 0:
                    normalized_header = first_line.rstrip(b"\r\n")
                    to_emit = first_line + rest
                elif normalized_header is not None and first_line.rstrip(b"\r\n") == normalized_header:
                    to_emit = rest
                else:
                    to_emit = first_line + rest

                if to_emit:
                    if has_written_any and not last_ended_with_newline:
                        yield b"\n"
                    yield to_emit
                    has_written_any = True
                    last_ended_with_newline = to_emit.endswith(b"\n")

            if not header_handled and buffer:
                if page_no == 0:
                    normalized_header = buffer.rstrip(b"\r\n")
                    to_emit = buffer
                elif normalized_header is not None and buffer.rstrip(b"\r\n") == normalized_header:
                    to_emit = b""
                else:
                    to_emit = buffer
                if to_emit:
                    if has_written_any and not last_ended_with_newline:
                        yield b"\n"
                    yield to_emit
                    has_written_any = True
                    last_ended_with_newline = to_emit.endswith(b"\n")

    @staticmethod
    def _collection_path(workspace_id: str, model_id: str, view_id: str) -> str:
        return (
            f"/workspaces/{quote(workspace_id, safe='')}"
            f"/models/{quote(model_id, safe='')}"
            f"/views/{quote(view_id, safe='')}/readRequests"
        )

    @classmethod
    def _item_path(
        cls, workspace_id: str, model_id: str, view_id: str, request_id: str
    ) -> str:
        return f"{cls._collection_path(workspace_id, model_id, view_id)}/{quote(request_id, safe='')}"

    @classmethod
    def _page_path(
        cls,
        workspace_id: str,
        model_id: str,
        view_id: str,
        request_id: str,
        page_no: int,
    ) -> str:
        return f"{cls._item_path(workspace_id, model_id, view_id, request_id)}/pages/{page_no}"

    @classmethod
    def _validate_scope(cls, workspace_id: str, model_id: str, view_id: str) -> None:
        cls._validate_non_empty(workspace_id, "Workspace")
        cls._validate_non_empty(model_id, "Model")
        cls._validate_non_empty(view_id, "View")

    @staticmethod
    def _validate_page_no(value: int, name: str) -> None:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise PyanaplanValidationError(f"{name} must be a non-negative integer")

    @staticmethod
    def _prepare_destination(
        destination: str | Path, *, overwrite: bool, read_chunk_size: int
    ) -> Path:
        if (
            isinstance(read_chunk_size, bool)
            or not isinstance(read_chunk_size, int)
            or read_chunk_size <= 0
        ):
            raise PyanaplanValidationError("read_chunk_size must be a positive integer")
        dest = Path(destination)
        if dest.exists():
            if dest.is_dir():
                raise PyanaplanDownloadError(
                    f"Destination is a directory, not a file: {dest}"
                )
            if not overwrite:
                raise PyanaplanDownloadError(f"Destination already exists: {dest}")
        if not dest.parent.exists():
            raise PyanaplanDownloadError(
                f"Destination parent directory does not exist: {dest.parent}"
            )
        return dest

    @staticmethod
    def _single_record(payload: Any) -> Mapping[str, Any]:
        if isinstance(payload, Mapping):
            candidate = payload.get("viewReadRequest")
            if isinstance(candidate, Mapping):
                return candidate
            if "requestId" in payload:
                return payload
        raise PyanaplanValidationError(
            "Anaplan viewReadRequest response has an unexpected shape"
        )

    @classmethod
    def _parse_snapshot(cls, record: Mapping[str, Any]) -> dict[str, Any]:
        raw_state = record.get("requestState")
        if raw_state is not None and not isinstance(raw_state, str):
            raise PyanaplanValidationError(
                "ViewReadRequest response contains an invalid requestState"
            )

        available_pages = record.get("availablePages", 0)
        if (
            isinstance(available_pages, bool)
            or not isinstance(available_pages, int)
            or available_pages < 0
        ):
            raise PyanaplanValidationError(
                "ViewReadRequest response contains an invalid availablePages value"
            )

        successful = record.get("successful")
        if successful is not None and not isinstance(successful, bool):
            raise PyanaplanValidationError(
                "ViewReadRequest response contains an invalid successful flag"
            )

        url = record.get("url")
        if url is not None and not isinstance(url, str):
            raise PyanaplanValidationError(
                "ViewReadRequest response contains an invalid url"
            )

        status = cls._map_status(raw_state, successful)
        return {
            "status": status,
            "raw_state": raw_state,
            "available_pages": available_pages,
            "successful": successful,
            "url": url,
            "raw": record,
        }

    @staticmethod
    def _map_status(raw_state: str | None, successful: bool | None) -> TaskStatus:
        state = (raw_state or "").upper()
        if state in {"NOT_STARTED", "PENDING", "QUEUED"}:
            return TaskStatus.PENDING
        if state in {"IN_PROGRESS", "RUNNING", "CANCELLING"}:
            return TaskStatus.RUNNING
        if state == "COMPLETE":
            if successful is False:
                return TaskStatus.FAILED
            return TaskStatus.COMPLETED
        if state in {"FAILED", "ERROR"}:
            return TaskStatus.FAILED
        if state in {"CANCELLED", "CANCELED"}:
            return TaskStatus.CANCELLED
        return TaskStatus.UNKNOWN

    def _make(
        self,
        record: Mapping[str, Any],
        workspace_id: str,
        model_id: str,
        view_id: str,
        *,
        export_type: str | None = None,
    ) -> ViewReadRequest:
        request_id = record.get("requestId")
        if not isinstance(request_id, str) or not request_id:
            raise PyanaplanValidationError(
                "ViewReadRequest response is missing a valid requestId"
            )
        snapshot = self._parse_snapshot(record)
        return ViewReadRequest(
            id=request_id,
            workspace_id=workspace_id,
            model_id=model_id,
            view_id=view_id,
            export_type=export_type,
            service=self,
            **snapshot,
        )
