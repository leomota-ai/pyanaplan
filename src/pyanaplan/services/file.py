"""File API service for chunked uploads, safe streaming downloads, and failure dumps."""

from __future__ import annotations

import io
import os
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import quote

from ..common.exceptions import (
    PyanaplanDownloadError,
    PyanaplanError,
    PyanaplanUploadError,
    PyanaplanValidationError,
)
from ._base import ServiceBase


class FileService(ServiceBase):
    """Manage model files, chunks, and import failure dumps through Integration API v2.0."""

    def list(self, workspace_id: str, model_id: str) -> list[Any]:
        """List all files registered in a model."""
        self._validate_scope(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/files",
            "files",
        )
        return [self._make(record, workspace_id, model_id) for record in records]

    def resolve(self, workspace_id: str, model_id: str, name_or_id: str) -> Any:
        """Resolve a file by ID or name within a model."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(name_or_id, "File")
        items = self.list(workspace_id, model_id)
        return self._select_unique(
            items, name_or_id, resource="File", scope_label=f"model {model_id!r}"
        )

    def chunks(self, workspace_id: str, model_id: str, file_id: str) -> list[dict[str, Any]]:
        """List download chunks for a file."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(file_id, "File")
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/files/{quote(file_id, safe='')}/chunks",
            "chunks",
        )
        return [self._validate_chunk(record) for record in records]

    def upload(
        self,
        workspace_id: str,
        model_id: str,
        file_id: str,
        source: str | Path | bytes | BinaryIO,
        *,
        chunk_size: int = 10 * 1024 * 1024,
        content_type: str = "application/octet-stream",
    ) -> Any:
        """Upload content to a file using Anaplan's chunked upload protocol."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(file_id, "File")
        if isinstance(chunk_size, bool) or not isinstance(chunk_size, int) or chunk_size <= 0:
            raise PyanaplanValidationError("Upload chunk_size must be a positive integer")
        if not isinstance(content_type, str) or not content_type.strip():
            raise PyanaplanValidationError("Upload content_type must be a non-empty string")

        file_base = (
            f"/workspaces/{quote(workspace_id, safe='')}"
            f"/models/{quote(model_id, safe='')}"
            f"/files/{quote(file_id, safe='')}"
        )
        stream, should_close = self._open_upload_source(source)
        try:
            self._post_optional_json(file_base, json={"chunkCount": -1})
            uploaded_chunks = 0
            while True:
                chunk = stream.read(chunk_size)
                if not chunk:
                    if uploaded_chunks == 0:
                        self._put_chunk(f"{file_base}/chunks/0", b"", content_type)
                        uploaded_chunks = 1
                    break
                if not isinstance(chunk, (bytes, bytearray)):
                    raise PyanaplanValidationError("Upload source stream must yield bytes")
                self._put_chunk(
                    f"{file_base}/chunks/{uploaded_chunks}",
                    bytes(chunk),
                    content_type,
                )
                uploaded_chunks += 1
            complete_payload = self._post_optional_json(
                f"{file_base}/complete",
                json={"id": file_id, "chunkCount": uploaded_chunks},
            )
        except PyanaplanError:
            raise
        except OSError as exc:
            raise PyanaplanUploadError(f"Failed to read upload source: {exc}") from exc
        finally:
            if should_close:
                stream.close()

        if isinstance(complete_payload, Mapping):
            candidate = complete_payload.get("file") if isinstance(complete_payload.get("file"), Mapping) else complete_payload
            if isinstance(candidate, Mapping) and isinstance(candidate.get("id"), str) and candidate.get("id"):
                return self._make(candidate, workspace_id, model_id)
        from ..models.file import File

        return File(id=file_id, workspace_id=workspace_id, model_id=model_id, _service=self)

    def download(
        self,
        workspace_id: str,
        model_id: str,
        file_id: str,
        destination: str | Path,
        *,
        overwrite: bool = False,
        read_chunk_size: int = 65536,
    ) -> Path:
        """Stream all file chunks into a temporary file and atomically promote it."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(file_id, "File")
        dest = self._prepare_destination(destination, overwrite=overwrite, read_chunk_size=read_chunk_size)
        chunk_records = self.chunks(workspace_id, model_id, file_id)
        chunk_paths = [
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/files/{quote(file_id, safe='')}/chunks/{quote(record['id'], safe='')}"
            for record in chunk_records
        ]
        return self._stream_chunks_to_file(
            chunk_paths, dest, overwrite=overwrite, read_chunk_size=read_chunk_size
        )

    def download_bytes(
        self,
        workspace_id: str,
        model_id: str,
        file_id: str,
        *,
        read_chunk_size: int = 65536,
    ) -> bytes:
        """Download all chunks of a file into an in-memory bytes buffer."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(file_id, "File")
        self._validate_read_chunk_size(read_chunk_size)
        chunk_records = self.chunks(workspace_id, model_id, file_id)
        chunk_paths = [
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/files/{quote(file_id, safe='')}/chunks/{quote(record['id'], safe='')}"
            for record in chunk_records
        ]
        buffer = bytearray()
        for chunk_path in chunk_paths:
            for part in self._iter_download_chunk(chunk_path, read_chunk_size=read_chunk_size):
                buffer.extend(part)
        return bytes(buffer)

    def delete(self, workspace_id: str, model_id: str, file_id: str) -> None:
        """Delete private file content from the model."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(file_id, "File")
        response = self._transport.request(
            "DELETE",
            f"{self._base_path}/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/files/{quote(file_id, safe='')}",
        )
        response.raise_for_status()

    def dump_chunks(
        self,
        workspace_id: str,
        model_id: str,
        import_id: str,
        task_id: str,
    ) -> list[dict[str, Any]]:
        """List failure-dump chunks for an import task."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(import_id, "Import")
        self._validate_non_empty(task_id, "Task")
        records = self._get_paginated_records(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/imports/{quote(import_id, safe='')}/tasks/{quote(task_id, safe='')}/dump/chunks",
            "chunks",
        )
        return [self._validate_chunk(record) for record in records]

    def download_dump(
        self,
        workspace_id: str,
        model_id: str,
        import_id: str,
        task_id: str,
        destination: str | Path,
        *,
        overwrite: bool = False,
        read_chunk_size: int = 65536,
    ) -> Path:
        """Stream all import failure-dump chunks safely into a local destination."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(import_id, "Import")
        self._validate_non_empty(task_id, "Task")
        dest = self._prepare_destination(destination, overwrite=overwrite, read_chunk_size=read_chunk_size)
        chunk_records = self.dump_chunks(workspace_id, model_id, import_id, task_id)
        chunk_paths = [
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/imports/{quote(import_id, safe='')}/tasks/{quote(task_id, safe='')}/dump/chunks/{quote(record['id'], safe='')}"
            for record in chunk_records
        ]
        return self._stream_chunks_to_file(
            chunk_paths, dest, overwrite=overwrite, read_chunk_size=read_chunk_size
        )

    def download_dump_bytes(
        self,
        workspace_id: str,
        model_id: str,
        import_id: str,
        task_id: str,
        *,
        read_chunk_size: int = 65536,
    ) -> bytes:
        """Download all import failure-dump chunks into an in-memory bytes buffer."""
        self._validate_scope(workspace_id, model_id)
        self._validate_non_empty(import_id, "Import")
        self._validate_non_empty(task_id, "Task")
        self._validate_read_chunk_size(read_chunk_size)
        chunk_records = self.dump_chunks(workspace_id, model_id, import_id, task_id)
        chunk_paths = [
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/imports/{quote(import_id, safe='')}/tasks/{quote(task_id, safe='')}/dump/chunks/{quote(record['id'], safe='')}"
            for record in chunk_records
        ]
        buffer = bytearray()
        for chunk_path in chunk_paths:
            for part in self._iter_download_chunk(chunk_path, read_chunk_size=read_chunk_size):
                buffer.extend(part)
        return bytes(buffer)

    def _post_optional_json(self, path: str, *, json: Any = None) -> Any:
        response = self._transport.request("POST", f"{self._base_path}{path}", json=json)
        response.raise_for_status()
        if not response.content or not response.content.strip():
            return None
        try:
            return response.json()
        except (ValueError, UnicodeError) as exc:
            raise PyanaplanValidationError("Anaplan returned a malformed JSON response") from exc

    def _put_chunk(self, path: str, data: bytes, content_type: str) -> None:
        response = self._transport.request(
            "PUT",
            f"{self._base_path}{path}",
            headers={"Content-Type": content_type},
            data=data,
        )
        response.raise_for_status()

    def _iter_download_chunk(self, path: str, *, read_chunk_size: int) -> Iterator[bytes]:
        stream_fn = getattr(self._transport, "stream", None)
        if callable(stream_fn):
            stream_resp = stream_fn(
                "GET",
                f"{self._base_path}{path}",
                headers={"Accept": "application/octet-stream"},
            )
            with stream_resp:
                stream_resp.raise_for_status()
                yield from stream_resp.iter_bytes(read_chunk_size)
            return
        response = self._transport.request(
            "GET",
            f"{self._base_path}{path}",
            headers={"Accept": "application/octet-stream"},
        )
        response.raise_for_status()
        if response.content:
            yield response.content

    def _stream_chunks_to_file(
        self,
        chunk_paths: list[str],
        destination: Path,
        *,
        overwrite: bool,
        read_chunk_size: int,
    ) -> Path:
        tmp_path: Path | None = None
        handle = None
        try:
            handle = tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=".pyanaplan-",
                suffix=".tmp",
                delete=False,
            )
            tmp_path = Path(handle.name)
            for chunk_path in chunk_paths:
                for part in self._iter_download_chunk(chunk_path, read_chunk_size=read_chunk_size):
                    handle.write(part)
            handle.close()
            handle = None
            if destination.exists() and not overwrite:
                raise PyanaplanDownloadError(f"Destination already exists: {destination}")
            os.replace(tmp_path, destination)
            tmp_path = None
            return destination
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

    @staticmethod
    def _prepare_destination(
        destination: str | Path, *, overwrite: bool, read_chunk_size: int
    ) -> Path:
        FileService._validate_read_chunk_size(read_chunk_size)
        dest = Path(destination)
        if dest.exists() and not overwrite:
            raise PyanaplanDownloadError(f"Destination already exists: {dest}")
        if not dest.parent.exists():
            raise PyanaplanDownloadError(
                f"Destination directory does not exist: {dest.parent}"
            )
        return dest

    @staticmethod
    def _validate_read_chunk_size(read_chunk_size: int) -> None:
        if (
            isinstance(read_chunk_size, bool)
            or not isinstance(read_chunk_size, int)
            or read_chunk_size <= 0
        ):
            raise PyanaplanValidationError(
                "Download read_chunk_size must be a positive integer"
            )

    @staticmethod
    def _open_upload_source(
        source: str | Path | bytes | BinaryIO,
    ) -> tuple[BinaryIO, bool]:
        if isinstance(source, (str, Path)):
            try:
                return Path(source).open("rb"), True
            except OSError as exc:
                raise PyanaplanUploadError(f"Cannot open upload source {source!r}: {exc}") from exc
        if isinstance(source, (bytes, bytearray)):
            return io.BytesIO(bytes(source)), True
        if hasattr(source, "read") and callable(source.read):
            return source, False
        raise PyanaplanValidationError(
            "Upload source must be a file path, bytes, or binary readable stream"
        )

    @staticmethod
    def _validate_scope(workspace_id: str, model_id: str) -> None:
        FileService._validate_non_empty(workspace_id, "Workspace")
        FileService._validate_non_empty(model_id, "Model")

    @staticmethod
    def _validate_chunk(record: Mapping[str, Any]) -> dict[str, Any]:
        chunk_id = record.get("id")
        if not isinstance(chunk_id, str) or not chunk_id:
            raise PyanaplanValidationError("Chunk response is missing a valid ID")
        return dict(record)

    def _make(self, record: Mapping[str, Any], workspace_id: str, model_id: str) -> Any:
        from ..models.file import File

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("File response is missing a valid ID")
        if name is not None and not isinstance(name, str):
            raise PyanaplanValidationError("File response contains an invalid name")
        return File(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=name,
            _service=self,
            _raw=record,
        )
