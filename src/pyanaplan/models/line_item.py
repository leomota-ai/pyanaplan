"""Line item domain object."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

if TYPE_CHECKING:
    from ..services.dimension import DimensionService


@dataclass(frozen=True, slots=True)
class LineItem:
    """Handle for a line item within an Anaplan model or module."""

    id: str
    name: str | None
    workspace_id: str
    model_id: str
    module_id: str | None = None
    module_name: str | None = None
    _dimension_service: DimensionService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the line item metadata."""
        return dict(self._raw)

    def dimensions(self) -> list[Any]:
        """List dimensions applying to this line item."""
        return self._dimension_service.list_for_line_item(
            self.workspace_id, self.model_id, self.id
        )

    def dimension(self, name_or_id: str) -> Any:
        """Resolve a dimension on this line item by ID or name."""
        return self._dimension_service.resolve_for_line_item(
            self.workspace_id, self.model_id, self.id, name_or_id
        )