"""HTTP transport implementation for pyanaplan."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import requests
from requests import Response
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .exceptions import (
    TransportConnectionError,
    TransportProtocolError,
    TransportSSLError,
    TransportTimeoutError,
)
from .protocols import AuthProvider, HttpTransport
from .response import HttpResponse, StreamingHttpResponse


class RequestsHttpTransport:
    """HTTP transport implementation based on requests.Session.

    The transport is responsible for HTTP communication only. It does not
    interpret API-specific status codes or implement authentication
    mechanisms. Authentication is supplied through an AuthProvider.
    """

    _RETRYABLE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
    _RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

    def __init__(
        self,
        *,
        base_url: str,
        auth_provider: AuthProvider | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | tuple[float, float] = 30.0,
        max_retries: int = 3,
        verify: bool = True,
    ) -> None:
        """Initialize the HTTP transport.

        Args:
            base_url: Base URL used to resolve relative request URLs.
            auth_provider: Optional provider of authentication headers.
            headers: Headers applied to every request.
            timeout: Default request timeout in seconds. A tuple can be
                provided as ``(connect_timeout, read_timeout)``.
            max_retries: Maximum number of retries for retryable requests.
            verify: Whether TLS certificates should be verified.
        """

        self._base_url = base_url.rstrip("/")
        self._auth_provider = auth_provider
        self._timeout = timeout
        self._verify = verify
        self._closed = False

        self._session = requests.Session()

        if headers:
            self._session.headers.update(headers)

        self._configure_retries(max_retries)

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
        """Send an HTTP request.

        Args:
            method: HTTP method such as ``GET`` or ``POST``.
            url: Absolute URL or path relative to ``base_url``.
            params: Query-string parameters.
            headers: Headers specific to this request.
            data: Request body sent as raw/form data.
            json: Request body serialized as JSON.
            timeout: Request-specific timeout overriding the default.

        Returns:
            A normalized :class:`HttpResponse`.

        Raises:
            TransportConnectionError: If a connection cannot be established.
            TransportTimeoutError: If the request times out.
            TransportProtocolError: If a protocol-level HTTP error occurs.
        """

        response = self._perform_raw_request(
            method,
            url,
            params=params,
            headers=headers,
            data=data,
            json=json,
            timeout=timeout,
            stream=False,
        )
        return self._build_response(response)

    def stream(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
        json: Any = None,
        timeout: float | tuple[float, float] | None = None,
    ) -> StreamingHttpResponse:
        """Send an HTTP request and return a streaming response."""
        response = self._perform_raw_request(
            method,
            url,
            params=params,
            headers=headers,
            data=data,
            json=json,
            timeout=timeout,
            stream=True,
        )
        return StreamingHttpResponse(
            status_code=response.status_code,
            headers=dict(response.headers),
            url=response.url,
            iter_chunks=lambda size: response.iter_content(chunk_size=size),
            close=response.close,
            read_body=lambda: response.content,
        )

    def _perform_raw_request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
        json: Any = None,
        timeout: float | tuple[float, float] | None = None,
        stream: bool = False,
    ) -> Response:
        request_headers = self._build_headers(headers)
        request_url = self._build_url(url)
        request_timeout = timeout if timeout is not None else self._timeout
        try:
            return self._session.request(
                method=method.upper(),
                url=request_url,
                params=params,
                headers=request_headers,
                data=data,
                json=json,
                timeout=request_timeout,
                verify=self._verify,
                stream=stream,
            )
        except requests.exceptions.SSLError as exc:
            raise TransportSSLError("TLS request failed; verify the server certificate and TLS settings") from exc
        except requests.exceptions.Timeout as exc:
            raise TransportTimeoutError(
                f"HTTP request timed out: {method.upper()} {self._safe_url(request_url)}"
            ) from exc
        except requests.exceptions.ConnectionError as exc:
            raise TransportConnectionError(
                f"Failed to connect to: {self._safe_url(request_url)}"
            ) from exc
        except requests.exceptions.RequestException as exc:
            raise TransportProtocolError(
                f"HTTP request failed: {method.upper()} {self._safe_url(request_url)}"
            ) from exc

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | tuple[float, float] | None = None,
    ) -> HttpResponse:
        """Send an HTTP GET request."""

        return self.request(
            "GET",
            url,
            params=params,
            headers=headers,
            timeout=timeout,
        )

    def post(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
        json: Any = None,
        timeout: float | tuple[float, float] | None = None,
    ) -> HttpResponse:
        """Send an HTTP POST request."""

        return self.request(
            "POST",
            url,
            params=params,
            headers=headers,
            data=data,
            json=json,
            timeout=timeout,
        )

    def put(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
        json: Any = None,
        timeout: float | tuple[float, float] | None = None,
    ) -> HttpResponse:
        """Send an HTTP PUT request."""

        return self.request(
            "PUT",
            url,
            params=params,
            headers=headers,
            data=data,
            json=json,
            timeout=timeout,
        )

    def patch(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
        json: Any = None,
        timeout: float | tuple[float, float] | None = None,
    ) -> HttpResponse:
        """Send an HTTP PATCH request."""

        return self.request(
            "PATCH",
            url,
            params=params,
            headers=headers,
            data=data,
            json=json,
            timeout=timeout,
        )

    def delete(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | tuple[float, float] | None = None,
    ) -> HttpResponse:
        """Send an HTTP DELETE request."""

        return self.request(
            "DELETE",
            url,
            params=params,
            headers=headers,
            timeout=timeout,
        )

    def close(self) -> None:
        """Close the underlying HTTP session."""
        if not self._closed:
            self._closed = True
            self._session.close()

    def set_auth_provider(self, auth_provider: AuthProvider | None) -> None:
        """Set or replace the provider used to build authentication headers."""
        self._auth_provider = auth_provider

    def __enter__(self) -> RequestsHttpTransport:
        """Enter the transport context manager."""

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: Any,
    ) -> None:
        """Close the transport when leaving the context manager."""

        self.close()

    def _configure_retries(self, max_retries: int) -> None:
        """Configure retries for safe HTTP methods."""

        if max_retries < 0:
            raise ValueError("max_retries must be greater than or equal to 0")

        retry = Retry(
            total=max_retries,
            connect=max_retries,
            read=max_retries,
            status=max_retries,
            allowed_methods=self._RETRYABLE_METHODS,
            status_forcelist=self._RETRYABLE_STATUS_CODES,
            backoff_factor=0.5,
            respect_retry_after_header=True,
            raise_on_status=False,
        )

        adapter = HTTPAdapter(max_retries=retry)

        self._session.mount("http://", adapter)
        self._session.mount("https://", adapter)

    def _build_headers(
        self,
        headers: Mapping[str, str] | None,
    ) -> dict[str, str]:
        """Build request headers including authentication headers."""

        request_headers: dict[str, str] = {}

        supplied_headers = dict(headers or {})
        skip_auth = supplied_headers.pop("_pyanaplan_skip_auth", None) == "1"
        if "_pyanaplan_skip_auth" in supplied_headers:
            raise ValueError("_pyanaplan_skip_auth is reserved for internal authentication requests")
        if self._auth_provider is not None and not skip_auth:
            request_headers.update(
                self._auth_provider.get_auth_headers()
            )

        request_headers.update(supplied_headers)

        return request_headers

    def _build_url(self, url: str) -> str:
        """Resolve a relative URL against the configured base URL."""

        if url.startswith(("http://", "https://")):
            return url

        return f"{self._base_url}/{url.lstrip('/')}"

    @staticmethod
    def _safe_url(url: str) -> str:
        """Strip user-info and query/fragment data from diagnostic URLs."""
        from urllib.parse import urlsplit, urlunsplit

        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if parsed.port is not None:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, "", ""))

    @staticmethod
    def _build_response(response: Response) -> HttpResponse:
        """Convert a requests response into a normalized response."""

        return HttpResponse(
            status_code=response.status_code,
            headers=dict(response.headers),
            content=response.content,
            url=response.url,
            reason=response.reason,
        )