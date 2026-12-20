"""User domain object."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class User:
    """Handle for an Anaplan user."""

    id: str
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    active: bool | None = None
    email_opt_in: bool | None = None
    customer_id: str | None = None
    last_login_date: str | None = None
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the user metadata."""
        return dict(self._raw)
