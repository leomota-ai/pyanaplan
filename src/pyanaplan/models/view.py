"""View domain object."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

from ..common.exceptions import PyanaplanValidationError
from .read_request import ViewReadRequest

if TYPE_CHECKING:
    from ..services.dimension import DimensionService
    from ..services.view import ViewService


@dataclass(frozen=True, slots=True)
class View:
    """Handle for a view within an Anaplan model or module."""

    id: str
    workspace_id: str
    model_id: str
    name: str | None = None
    module_id: str | None = None
    _service: ViewService = field(repr=False, compare=False, default=None)  # type: ignore[assignment]
    _dimension_service: DimensionService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the view metadata."""
        return dict(self._raw)

    def _require_service(self) -> ViewService:
        if self._service is None:
            raise PyanaplanValidationError("View handle is not bound to a ViewService")
        return self._service

    def dimension(self, dimension_id: str) -> Any:
        """Return a Dimension handle scoped to this view."""
        return self._dimension_service.handle(
            self.workspace_id, self.model_id, dimension_id, view_id=self.id
        )

    def data(
        self,
        *,
        pages: Mapping[str, str] | str | None = None,
        format: str = "v1",
    ) -> dict[str, Any]:
        """Retrieve cell data for this view (<= 1,000,000 cells) as JSON."""
        return self._require_service().data(
            self.model_id,
            self.id,
            pages=pages,
            format=format,
        )

    def data_csv(
        self,
        *,
        pages: Mapping[str, str] | str | None = None,
    ) -> bytes:
        """Retrieve cell data for this view (<= 1,000,000 cells) as raw CSV bytes."""
        return self._require_service().data_csv(
            self.model_id,
            self.id,
            pages=pages,
        )

    def to_dataframe(
        self,
        *,
        pages: Mapping[str, str] | str | None = None,
        **read_csv_kwargs: Any,
    ) -> Any:
        """Retrieve cell data for this view and parse it into a pandas DataFrame."""
        return self._require_service().to_dataframe(
            self.model_id,
            self.id,
            pages=pages,
            **read_csv_kwargs,
        )

    def read(self, *, export_type: str = "TABULAR_MULTI_COLUMN") -> ViewReadRequest:
        """Initiate an asynchronous large-volume readRequest for this view."""
        return self._require_service().create_read_request(
            self.workspace_id,
            self.model_id,
            self.id,
            export_type=export_type,
        )
