"""Workspace domain object."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

if TYPE_CHECKING:
    from ..services.model import ModelService
    from ..services.workspace import WorkspaceService


@dataclass(frozen=True, slots=True)
class Workspace:
    """Handle for an Anaplan workspace and its contextual models."""

    id: str
    name: str | None = None
    _service: WorkspaceService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _model_service: ModelService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of source metadata."""
        return dict(self._raw)

    def models(self) -> list[Any]:
        """List models in this workspace."""
        return self._model_service.list(self.id, workspace=self)

    def model(self, name_or_id: str) -> Any:
        """Resolve a model by ID or name within this workspace."""
        return self._model_service.resolve(self.id, name_or_id, workspace=self)