"""List domain object."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..common.exceptions import PyanaplanValidationError

if TYPE_CHECKING:
    from ..services.list import ListService


@dataclass(frozen=True, slots=True)
class List:
    """Handle for a list within an Anaplan model."""

    id: str
    workspace_id: str
    model_id: str
    name: str | None = None
    _service: ListService = field(repr=False, compare=False, default=None)  # type: ignore[assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the list metadata."""
        return dict(self._raw)

    def _require_service(self) -> ListService:
        if self._service is None:
            raise PyanaplanValidationError("List handle is not bound to a ListService")
        return self._service

    def items(self, *, include_all: bool = False) -> list[dict[str, Any]]:
        """Retrieve list items as JSON records."""
        return self._require_service().items(
            self.workspace_id,
            self.model_id,
            self.id,
            include_all=include_all,
        )

    def items_csv(self, *, include_all: bool = False) -> bytes:
        """Retrieve list items as raw CSV bytes."""
        return self._require_service().items_csv(
            self.workspace_id,
            self.model_id,
            self.id,
            include_all=include_all,
        )

    def to_dataframe(
        self, *, include_all: bool = False, **read_csv_kwargs: Any
    ) -> Any:
        """Retrieve list items and parse them into a pandas DataFrame."""
        return self._require_service().to_dataframe(
            self.workspace_id,
            self.model_id,
            self.id,
            include_all=include_all,
            **read_csv_kwargs,
        )

    def add_items(self, items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Add items transactionally to this list."""
        return self._require_service().add_items(
            self.workspace_id,
            self.model_id,
            self.id,
            items,
        )

    def update_items(self, items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Update existing items transactionally in this list."""
        return self._require_service().update_items(
            self.workspace_id,
            self.model_id,
            self.id,
            items,
        )

    def delete_items(self, items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Delete items transactionally from this list."""
        return self._require_service().delete_items(
            self.workspace_id,
            self.model_id,
            self.id,
            items,
        )
