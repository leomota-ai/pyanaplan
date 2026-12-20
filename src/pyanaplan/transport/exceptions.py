"""Exceptions raised by the pyanaplan HTTP transport layer."""

from __future__ import annotations

from ..common.exceptions import (
    PyanaplanConnectionError,
    PyanaplanRequestTimeoutError,
    PyanaplanSSLError,
    PyanaplanTransportError,
)


class TransportError(PyanaplanTransportError):
    """Base exception for errors raised by the HTTP transport."""


class TransportConnectionError(PyanaplanConnectionError, TransportError):
    """Raised when a connection to the remote server cannot be established."""


class TransportTimeoutError(PyanaplanRequestTimeoutError, TransportError):
    """Raised when an HTTP request exceeds its configured timeout."""


class TransportProtocolError(TransportError):
    """Raised when an HTTP protocol-level error occurs."""


class TransportSSLError(PyanaplanSSLError, TransportError):
    """Raised when TLS negotiation or certificate verification fails."""