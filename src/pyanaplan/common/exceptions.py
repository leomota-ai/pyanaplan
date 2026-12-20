"""Public exception hierarchy for pyanaplan."""

from __future__ import annotations


class PyanaplanError(Exception):
    """Base class for all public pyanaplan exceptions."""


class PyanaplanAuthenticationError(PyanaplanError):
    """Base class for authentication failures."""

    def __init__(self, message: str, *, status_code: int | None = None,
                 request_id: str | None = None, details: object = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.details = details


class PyanaplanAuthenticationFailedError(PyanaplanAuthenticationError):
    """Raised when authentication cannot be established."""


class PyanaplanTokenRefreshError(PyanaplanAuthenticationError):
    """Raised when authentication token refresh fails."""


class PyanaplanAuthorizationError(PyanaplanError):
    """Raised when the authenticated user is not authorized."""

    def __init__(self, message: str, *, status_code: int | None = None,
                 request_id: str | None = None, details: object = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.details = details


class PyanaplanAPIError(PyanaplanError):
    """Base class for errors returned by an Anaplan API."""

    def __init__(self, message: str, *, status_code: int | None = None,
                 request_id: str | None = None, details: object = None,
                 retry_after: float | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.details = details
        self.retry_after = retry_after


class PyanaplanBadRequestError(PyanaplanAPIError):
    """Raised when an API rejects an invalid request."""


class PyanaplanNotFoundError(PyanaplanAPIError):
    """Raised when an API resource cannot be found."""


class PyanaplanConflictError(PyanaplanAPIError):
    """Raised when an API operation conflicts with remote state."""


class PyanaplanRateLimitError(PyanaplanAPIError):
    """Raised when an API rate limit is exhausted."""


class PyanaplanServerError(PyanaplanAPIError):
    """Raised when an API server fails to complete a request."""


class PyanaplanValidationError(PyanaplanError, ValueError):
    """Raised when local configuration or input is invalid."""


class PyanaplanTimeoutError(PyanaplanError, TimeoutError):
    """Base class for pyanaplan timeout errors."""


class PyanaplanRequestTimeoutError(PyanaplanTimeoutError):
    """Raised when an HTTP request exceeds its timeout."""


class PyanaplanTaskTimeoutError(PyanaplanTimeoutError):
    """Raised when waiting for a remote task exceeds its timeout."""


class PyanaplanTransportError(PyanaplanError):
    """Base class for network and HTTP transport errors."""


class PyanaplanConnectionError(PyanaplanTransportError):
    """Raised when a connection cannot be established."""


class PyanaplanSSLError(PyanaplanTransportError):
    """Raised when TLS negotiation or certificate verification fails."""


class PyanaplanTaskError(PyanaplanError):
    """Base class for remote task errors."""


class PyanaplanTaskFailedError(PyanaplanTaskError):
    """Raised when a remote task reports failure."""


class PyanaplanTaskCancellationError(PyanaplanTaskError):
    """Raised when a remote task is cancelled."""


class PyanaplanUploadError(PyanaplanError):
    """Raised when an SDK upload workflow fails."""


class PyanaplanDownloadError(PyanaplanError):
    """Raised when an SDK download workflow fails."""
