"""Dimension domain object."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

from ..common.exceptions import PyanaplanValidationError

if TYPE_CHECKING:
    from ..services.dimension import DimensionService


@dataclass(frozen=True, slots=True)
class Dimension:
    """Handle for a dimension within an Anaplan model, view, or line item."""

    id: str
    workspace_id: str
    model_id: str
    name: str | None = None
    view_id: str | None = None
    line_item_id: str | None = None
    _service: DimensionService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the dimension metadata."""
        return dict(self._raw)

    def items(
        self,
        *,
        names: Sequence[str] | None = None,
        codes: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve or look up items belonging to this dimension."""
        if names is not None or codes is not None:
            if self.view_id is not None or self.line_item_id is not None:
                raise PyanaplanValidationError(
                    "Dimension item lookup by names or codes is only supported on model-level dimensions"
                )
            return self._service.lookup_items(
                self.workspace_id,
                self.model_id,
                self.id,
                names=names,
                codes=codes,
            )
        if self.view_id is not None:
            return self._service.items_for_view(
                self.workspace_id, self.model_id, self.view_id, self.id
            )
        if self.line_item_id is not None:
            return self._service.items_for_line_item(
                self.workspace_id, self.model_id, self.line_item_id, self.id
            )
        return self._service.items_for_model(self.workspace_id, self.model_id, self.id)
