"""Model calendar and current period domain objects."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..common.exceptions import PyanaplanValidationError

if TYPE_CHECKING:
    from ..services.model import ModelService


@dataclass(frozen=True, slots=True)
class CurrentPeriod:
    """Handle for the current period configuration of an Anaplan model."""

    workspace_id: str
    model_id: str
    period_text: str | None = None
    last_day: str | None = None
    calendar_type: str | None = None
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the current period metadata."""
        return dict(self._raw)


@dataclass(frozen=True, slots=True)
class ModelCalendar:
    """Handle for the calendar configuration of an Anaplan model."""

    workspace_id: str
    model_id: str
    calendar_type: str | None = None
    fiscal_year: str | None = None
    fiscal_year_start_date: str | None = None
    fiscal_year_end_date: str | None = None
    past_years_count: int | None = None
    future_years_count: int | None = None
    current_period: CurrentPeriod | None = None
    _service: ModelService = field(repr=False, compare=False, default=None)  # type: ignore[assignment]
    _totals_selection: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def totals_selection(self) -> dict[str, Any]:
        """Return a copy of the calendar totals selection flags."""
        return dict(self._totals_selection)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the model calendar metadata."""
        return dict(self._raw)

    def _require_service(self) -> ModelService:
        if self._service is None:
            raise PyanaplanValidationError("ModelCalendar handle is not bound to a ModelService")
        return self._service

    def set_fiscal_year(self, year: str) -> ModelCalendar:
        """Update the current fiscal year for this model calendar."""
        return self._require_service().set_fiscal_year(
            self.workspace_id,
            self.model_id,
            year,
        )
