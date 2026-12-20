"""Export domain object."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

if TYPE_CHECKING:
    from ..services.export import ExportService
    from .task import Task


@dataclass(frozen=True, slots=True)
class Export:
    """Handle for an executable export within an Anaplan model."""

    id: str
    workspace_id: str
    model_id: str
    name: str | None = None
    _service: ExportService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the export metadata."""
        return dict(self._raw)

    def run(
        self,
        *,
        locale_name: str = "en_US",
        wait: bool = False,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> Task:
        """Start this export remotely and optionally wait for completion."""
        return self._service.run(
            self.workspace_id,
            self.model_id,
            self.id,
            locale_name=locale_name,
            wait=wait,
            timeout=timeout,
            poll_interval=poll_interval,
        )

    def tasks(self) -> list[Task]:
        """List tasks recorded for this export."""
        return self._service.tasks(self.workspace_id, self.model_id, self.id)

    def to_dataframe(
        self,
        *,
        locale_name: str = "en_US",
        timeout: float | None = None,
        poll_interval: float = 1.0,
        encoding: str = "utf-8",
        dtype: Any = str,
        keep_default_na: bool = False,
        **read_csv_kwargs: Any,
    ) -> Any:
        """Run this export, download its output file, and return a pandas DataFrame."""
        return self._service.to_dataframe(
            self.workspace_id,
            self.model_id,
            self.id,
            locale_name=locale_name,
            timeout=timeout,
            poll_interval=poll_interval,
            encoding=encoding,
            dtype=dtype,
            keep_default_na=keep_default_na,
            **read_csv_kwargs,
        )
