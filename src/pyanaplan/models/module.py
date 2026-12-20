"""Module domain object."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..common.exceptions import PyanaplanValidationError

if TYPE_CHECKING:
    from ..services.line_item import LineItemService
    from ..services.module import ModuleService
    from ..services.view import ViewService


@dataclass(frozen=True, slots=True)
class Module:
    """Handle for a module within an Anaplan model."""

    id: str
    model_id: str
    workspace_id: str
    name: str | None = None
    _service: ModuleService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _line_item_service: LineItemService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _view_service: ViewService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the module metadata."""
        return dict(self._raw)

    def _require_service(self) -> ModuleService:
        if self._service is None:
            raise PyanaplanValidationError("Module handle is not bound to a ModuleService")
        return self._service

    def line_items(self, *, include_all: bool = False) -> list[Any]:
        """List line items belonging to this module."""
        return self._line_item_service.list(
            self.workspace_id, self.model_id, self.id, include_all=include_all
        )

    def line_item(self, name_or_id: str, *, include_all: bool = False) -> Any:
        """Resolve a line item by ID or name within this module."""
        return self._line_item_service.resolve(
            self.workspace_id, self.model_id, self.id, name_or_id, include_all=include_all
        )

    def views(self, *, include_subsidiary_views: bool = False) -> list[Any]:
        """List views belonging to this module."""
        return self._view_service.list_for_module(
            self.workspace_id,
            self.model_id,
            self.id,
            include_subsidiary_views=include_subsidiary_views,
        )

    def view(self, name_or_id: str, *, include_subsidiary_views: bool = False) -> Any:
        """Resolve a view by ID or name within this module."""
        return self._view_service.resolve_for_module(
            self.workspace_id,
            self.model_id,
            self.id,
            name_or_id,
            include_subsidiary_views=include_subsidiary_views,
        )

    def write_data(self, cells: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Write cell data by coordinate or name to this module."""
        return self._require_service().write_data(
            self.workspace_id,
            self.model_id,
            self.id,
            cells,
        )
