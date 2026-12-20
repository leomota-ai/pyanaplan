"""File domain object for Anaplan model import/export files."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, Mapping

if TYPE_CHECKING:
    from ..services.file import FileService


@dataclass(frozen=True, slots=True)
class File:
    """Handle for a file resource within an Anaplan model."""

    id: str
    workspace_id: str
    model_id: str
    name: str | None = None
    _service: FileService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the file metadata."""
        return dict(self._raw)

    def chunks(self) -> list[dict[str, Any]]:
        """List available download chunks for this file."""
        return self._service.chunks(self.workspace_id, self.model_id, self.id)

    def upload(
        self,
        source: str | Path | bytes | BinaryIO,
        *,
        chunk_size: int = 10 * 1024 * 1024,
        content_type: str = "application/octet-stream",
    ) -> File:
        """Upload binary or text content to this Anaplan file in chunks."""
        return self._service.upload(
            self.workspace_id,
            self.model_id,
            self.id,
            source,
            chunk_size=chunk_size,
            content_type=content_type,
        )

    def download(
        self,
        destination: str | Path,
        *,
        overwrite: bool = False,
        read_chunk_size: int = 65536,
    ) -> Path:
        """Stream all file chunks safely into a local filesystem destination."""
        return self._service.download(
            self.workspace_id,
            self.model_id,
            self.id,
            destination,
            overwrite=overwrite,
            read_chunk_size=read_chunk_size,
        )

    def download_bytes(self, *, read_chunk_size: int = 65536) -> bytes:
        """Download all file chunks into an in-memory bytes buffer."""
        return self._service.download_bytes(
            self.workspace_id,
            self.model_id,
            self.id,
            read_chunk_size=read_chunk_size,
        )

    def delete(self) -> None:
        """Delete private content for this file from the model."""
        self._service.delete(self.workspace_id, self.model_id, self.id)

    def to_dataframe(
        self,
        *,
        encoding: str = "utf-8",
        dtype: Any = str,
        keep_default_na: bool = False,
        **read_csv_kwargs: Any,
    ) -> Any:
        """Download CSV content and parse it into a pandas DataFrame (optional dependency)."""
        from ..common.pandas_adapter import csv_bytes_to_dataframe

        return csv_bytes_to_dataframe(
            self.download_bytes(),
            encoding=encoding,
            dtype=dtype,
            keep_default_na=keep_default_na,
            **read_csv_kwargs,
        )

    def upload_dataframe(
        self,
        df: Any,
        *,
        encoding: str = "utf-8",
        index: bool = False,
        chunk_size: int = 10 * 1024 * 1024,
        **to_csv_kwargs: Any,
    ) -> File:
        """Serialize a pandas DataFrame to CSV bytes and upload it to this file."""
        from ..common.pandas_adapter import dataframe_to_csv_bytes

        payload = dataframe_to_csv_bytes(
            df, encoding=encoding, index=index, **to_csv_kwargs
        )
        return self.upload(payload, chunk_size=chunk_size, content_type="text/csv")
