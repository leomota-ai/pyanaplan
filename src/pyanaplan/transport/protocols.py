"""Protocols used by the pyanaplan HTTP transport layer."""

from __future__ import annotations

from typing import Any, Mapping, Protocol

from .response import HttpResponse


class AuthProvider(Protocol):
    """Provide authentication headers for HTTP requests."""

    def get_auth_headers(self) -> Mapping[str, str]:
        """Return the HTTP headers required for authentication."""
        ...


class HttpTransport(Protocol):
    """Protocol for the HTTP transport used by pyanaplan services."""

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
        json: Any = None,
        timeout: float | tuple[float, float] | None = None,
    ) -> HttpResponse:
        """Send an HTTP request and return a normalized HTTP response."""
        ...

    def close(self) -> None:
        """Close the underlying HTTP resources."""
        ...