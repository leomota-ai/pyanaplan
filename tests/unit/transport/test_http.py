"""Unit tests for the pyanaplan HTTP transport."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from pyanaplan.transport.exceptions import (
    TransportConnectionError,
    TransportProtocolError,
    TransportTimeoutError,
)
from pyanaplan.transport.http import RequestsHttpTransport
from pyanaplan.transport.response import HttpResponse


class TestAuthProvider:
    """Test authentication header integration."""

    def test_auth_headers_are_added_to_request(self) -> None:
        auth_provider = MagicMock()
        auth_provider.get_auth_headers.return_value = {
            "Authorization": "Bearer test-token",
        }

        transport = RequestsHttpTransport(
            base_url="https://api.example.com",
            auth_provider=auth_provider,
        )

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {"Content-Type": "application/json"}
        mock_response.content = b'{"success": true}'
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.get("/test")

        mock_request.assert_called_once()

        request_headers = mock_request.call_args.kwargs["headers"]

        assert request_headers["Authorization"] == "Bearer test-token"


class TestRequestsHttpTransport:
    """Test the RequestsHttpTransport implementation."""

    @pytest.fixture
    def transport(self) -> RequestsHttpTransport:
        """Create a transport for testing."""

        return RequestsHttpTransport(
            base_url="https://api.example.com",
        )

    def test_relative_url_is_resolved_against_base_url(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Relative URLs should be resolved against the configured base URL."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://api.example.com/users"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.get("/users")

        assert mock_request.call_args.kwargs["url"] == (
            "https://api.example.com/users"
        )

    def test_absolute_url_is_not_modified(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Absolute URLs should not be modified by the base URL."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://other.example.com/users"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.get("https://other.example.com/users")

        assert mock_request.call_args.kwargs["url"] == (
            "https://other.example.com/users"
        )

    def test_request_method_is_normalized_to_uppercase(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """HTTP methods should be sent in uppercase."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.request("get", "/test")

        assert mock_request.call_args.kwargs["method"] == "GET"

    def test_default_timeout_is_used(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """The configured timeout should be passed to requests."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.get("/test")

        assert mock_request.call_args.kwargs["timeout"] == 30.0

    def test_request_timeout_overrides_default(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """A request-specific timeout should override the default timeout."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.get("/test", timeout=10.0)

        assert mock_request.call_args.kwargs["timeout"] == 10.0

    def test_request_parameters_are_forwarded(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Request parameters should be forwarded unchanged."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        params = {
            "offset": 100,
            "limit": 50,
        }

        payload = {
            "name": "Test",
        }

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.post(
                "/test",
                params=params,
                json=payload,
            )

        assert mock_request.call_args.kwargs["params"] == params
        assert mock_request.call_args.kwargs["json"] == payload

    def test_request_headers_are_forwarded(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Request-specific headers should be forwarded."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        headers = {
            "Accept": "application/json",
            "X-Test": "true",
        }

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.get(
                "/test",
                headers=headers,
            )

        assert mock_request.call_args.kwargs["headers"] == headers

    def test_response_is_converted_to_http_response(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Requests responses should be converted to HttpResponse."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {
            "Content-Type": "application/json",
        }
        mock_response.content = b'{"success": true}'
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ):
            response = transport.get("/test")

        assert isinstance(response, HttpResponse)
        assert response.status_code == 200
        assert response.content == b'{"success": true}'
        assert response.url == "https://api.example.com/test"
        assert response.reason == "OK"
        assert response.headers["Content-Type"] == "application/json"

    def test_get_method_uses_request(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """GET should delegate to the generic request method."""

        with patch.object(
            transport,
            "request",
            return_value=MagicMock(spec=HttpResponse),
        ) as mock_request:
            transport.get(
                "/users",
                params={"limit": 10},
            )

        mock_request.assert_called_once_with(
            "GET",
            "/users",
            params={"limit": 10},
            headers=None,
            timeout=None,
        )

    def test_post_method_uses_request(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """POST should delegate to the generic request method."""

        payload = {"name": "Test"}

        with patch.object(
            transport,
            "request",
            return_value=MagicMock(spec=HttpResponse),
        ) as mock_request:
            transport.post(
                "/users",
                json=payload,
            )

        mock_request.assert_called_once_with(
            "POST",
            "/users",
            params=None,
            headers=None,
            data=None,
            json=payload,
            timeout=None,
        )

    def test_connection_error_is_translated(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Requests connection errors should become TransportConnectionError."""

        import requests

        with patch.object(
            transport._session,
            "request",
            side_effect=requests.exceptions.ConnectionError(
                "connection failed"
            ),
        ):
            with pytest.raises(TransportConnectionError):
                transport.get("/test")

    def test_timeout_error_is_translated(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Requests timeout errors should become TransportTimeoutError."""

        import requests

        with patch.object(
            transport._session,
            "request",
            side_effect=requests.exceptions.Timeout(
                "request timed out"
            ),
        ):
            with pytest.raises(TransportTimeoutError):
                transport.get("/test")

    def test_other_requests_error_is_translated(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Other Requests errors should become TransportProtocolError."""

        import requests

        with patch.object(
            transport._session,
            "request",
            side_effect=requests.exceptions.RequestException(
                "request failed"
            ),
        ):
            with pytest.raises(TransportProtocolError):
                transport.get("/test")

    def test_retry_configuration_uses_safe_methods_only(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Retries should be configured only for safe HTTP methods."""

        adapter = transport._session.get_adapter(
            "https://api.example.com"
        )

        retry = adapter.max_retries

        assert retry.total == 3
        assert retry.connect == 3
        assert retry.read == 3
        assert retry.status == 3

        assert retry.allowed_methods == {
            "GET",
            "HEAD",
            "OPTIONS",
        }

    def test_retry_configuration_uses_expected_status_codes(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """Retryable HTTP status codes should be explicitly configured."""

        adapter = transport._session.get_adapter(
            "https://api.example.com"
        )

        retry = adapter.max_retries

        assert retry.status_forcelist == {
            429,
            500,
            502,
            503,
            504,
        }

        assert retry.respect_retry_after_header is True

    def test_post_is_not_configured_for_automatic_retry(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """POST should not be included in automatic retry methods."""

        adapter = transport._session.get_adapter(
            "https://api.example.com"
        )

        retry = adapter.max_retries

        assert "POST" not in retry.allowed_methods

    def test_max_retries_cannot_be_negative(self) -> None:
        """Negative retry counts should be rejected."""

        with pytest.raises(ValueError, match="max_retries"):
            RequestsHttpTransport(
                base_url="https://api.example.com",
                max_retries=-1,
            )

    def test_tls_verification_is_enabled_by_default(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """TLS certificate verification should be enabled by default."""

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.content = b""
        mock_response.url = "https://api.example.com/test"
        mock_response.reason = "OK"

        with patch.object(
            transport._session,
            "request",
            return_value=mock_response,
        ) as mock_request:
            transport.get("/test")

        assert mock_request.call_args.kwargs["verify"] is True

    def test_context_manager_closes_session(self) -> None:
        """The context manager should close the HTTP session."""

        with RequestsHttpTransport(
            base_url="https://api.example.com",
        ) as transport:
            with patch.object(
                transport._session,
                "close",
            ) as mock_close:
                transport.close()

            mock_close.assert_called_once()

    def test_close_closes_session(
        self,
        transport: RequestsHttpTransport,
    ) -> None:
        """close() should close the underlying session."""

        with patch.object(
            transport._session,
            "close",
        ) as mock_close:
            transport.close()

        mock_close.assert_called_once()