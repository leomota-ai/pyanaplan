"""Version domain object."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..common.exceptions import PyanaplanValidationError

if TYPE_CHECKING:
    from ..services.model import ModelService


@dataclass(frozen=True, slots=True)
class Version:
    """Handle for a version within an Anaplan model."""

    id: str
    workspace_id: str
    model_id: str
    name: str | None = None
    code: str | None = None
    is_actual: bool | None = None
    is_current: bool | None = None
    switchover_date: str | None = None
    switchover_period: str | None = None
    formula: str | None = None
    notes: str | None = None
    _service: ModelService = field(repr=False, compare=False, default=None)  # type: ignore[assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the version metadata."""
        return dict(self._raw)

    def _require_service(self) -> ModelService:
        if self._service is None:
            raise PyanaplanValidationError("Version handle is not bound to a ModelService")
        return self._service

    def set_switchover(self, date: str = "") -> Version:
        """Set or clear the switchover date for this version."""
        return self._require_service().set_version_switchover(
            self.workspace_id,
            self.model_id,
            self.id,
            date,
        )
