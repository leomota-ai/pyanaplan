"""HTTP response abstraction used by the pyanaplan transport layer."""

from __future__ import annotations

import json as json_module
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from ..common.exceptions import (
    PyanaplanAPIError,
    PyanaplanAuthenticationError,
    PyanaplanAuthorizationError,
    PyanaplanBadRequestError,
    PyanaplanConflictError,
    PyanaplanNotFoundError,
    PyanaplanRateLimitError,
    PyanaplanServerError,
)
from ..common.utils import redact


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """Normalized HTTP response returned by the transport layer.

    This class intentionally does not depend on any HTTP client library.
    It provides a stable response interface for the rest of pyanaplan.
    """

    status_code: int
    headers: Mapping[str, str]
    content: bytes
    url: str
    reason: str | None = None

    @property
    def ok(self) -> bool:
        """Return True when the HTTP status code indicates success."""
        return 200 <= self.status_code < 400

    @property
    def text(self) -> str:
        """Return the response body decoded as text.

        UTF-8 is used by default. If the response declares a charset
        through the Content-Type header, that charset is preferred.
        """

        encoding = self._get_encoding()

        try:
            return self.content.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        """Deserialize the response body as JSON.

        Raises:
            ValueError: If the response body is not valid JSON.
        """

        return json_module.loads(self.text)

    def raise_for_status(self) -> None:
        """Raise the corresponding public pyanaplan exception for HTTP errors."""

        if self.status_code < 400:
            return

        message = f"Anaplan API returned HTTP {self.status_code}"
        payload: Any = None
        try:
            payload = self.json()
        except (ValueError, UnicodeError):
            pass
        if isinstance(payload, dict):
            api_message = payload.get("message") or payload.get("statusMessage")
            if isinstance(api_message, str) and api_message:
                safe = redact(api_message)
                message = f"{message}: {safe}"
        request_id = self.headers.get("X-Anaplan-Request-Id") or self.headers.get("X-Request-Id")
        kwargs = {"status_code": self.status_code, "request_id": request_id}
        mapping: dict[int, type[PyanaplanAPIError]] = {
            400: PyanaplanBadRequestError,
            403: PyanaplanAuthorizationError,
            404: PyanaplanNotFoundError,
            409: PyanaplanConflictError,
            429: PyanaplanRateLimitError,
        }
        error_type = PyanaplanAuthenticationError if self.status_code == 401 else mapping.get(self.status_code)
        if error_type is None:
            error_type = PyanaplanServerError if self.status_code >= 500 else PyanaplanAPIError
        if self.status_code == 429:
            retry_after = self.headers.get("Retry-After")
            try:
                kwargs["retry_after"] = float(retry_after) if retry_after is not None else None
            except ValueError:
                kwargs["retry_after"] = None
        raise error_type(message, **kwargs)

    def _get_encoding(self) -> str:
        """Return the character encoding declared by the response."""

        content_type = self.headers.get("Content-Type", "")

        for part in content_type.split(";"):
            part = part.strip()

            if part.lower().startswith("charset="):
                encoding = part.split("=", 1)[1].strip()

                if encoding:
                    return encoding

        return "utf-8"


class StreamingHttpResponse:
    """Streaming HTTP response wrapper preserving error mapping and cleanup."""

    __slots__ = (
        "status_code",
        "headers",
        "url",
        "_iter_chunks",
        "_close",
        "_read_body",
        "_closed",
    )

    def __init__(
        self,
        status_code: int,
        headers: Mapping[str, str],
        url: str,
        iter_chunks: Callable[[int], Iterator[bytes]],
        *,
        close: Callable[[], None] | None = None,
        read_body: Callable[[], bytes] | None = None,
    ) -> None:
        self.status_code = status_code
        self.headers = headers
        self.url = url
        self._iter_chunks = iter_chunks
        self._close = close
        self._read_body = read_body
        self._closed = False

    def raise_for_status(self) -> None:
        """Raise the corresponding public pyanaplan exception for HTTP errors."""
        if self.status_code < 400:
            return
        body = self._read_body() if self._read_body is not None else b"".join(self.iter_bytes())
        HttpResponse(self.status_code, self.headers, body, self.url).raise_for_status()

    def iter_bytes(self, chunk_size: int = 65536) -> Iterator[bytes]:
        """Yield non-empty byte chunks from the underlying stream."""
        for chunk in self._iter_chunks(chunk_size):
            if chunk:
                yield chunk

    def close(self) -> None:
        """Close the underlying HTTP stream idempotently."""
        if not self._closed:
            self._closed = True
            if self._close is not None:
                self._close()

    def __enter__(self) -> StreamingHttpResponse:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: Any,
    ) -> None:
        self.close()