"""Process domain object."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

if TYPE_CHECKING:
    from ..services.process import ProcessService
    from .task import Task


@dataclass(frozen=True, slots=True)
class Process:
    """Handle for an executable process within an Anaplan model."""

    id: str
    workspace_id: str
    model_id: str
    name: str | None = None
    _service: ProcessService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the process metadata."""
        return dict(self._raw)

    def run(
        self,
        *,
        locale_name: str = "en_US",
        wait: bool = False,
        timeout: float | None = None,
        poll_interval: float = 1.0,
    ) -> Task:
        """Start this process remotely and optionally wait for completion."""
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
        """List tasks recorded for this process."""
        return self._service.tasks(self.workspace_id, self.model_id, self.id)
