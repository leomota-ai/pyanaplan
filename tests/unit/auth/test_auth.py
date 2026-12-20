"""Unit tests for Anaplan authentication workflows."""

from __future__ import annotations

import base64
import json
import time
from urllib.parse import parse_qs
from unittest.mock import MagicMock

import pytest
import responses

from pyanaplan.auth.service import AuthenticationService
from pyanaplan.common.config import ClientConfig
from pyanaplan.common.exceptions import (
    PyanaplanAuthenticationFailedError,
    PyanaplanTokenRefreshError,
)
from pyanaplan.transport.response import HttpResponse
from pyanaplan.transport.http import RequestsHttpTransport


def response(status: int, payload: dict | None = None) -> HttpResponse:
    return HttpResponse(
        status_code=status,
        headers={"Content-Type": "application/json"},
        content=json.dumps(payload or {}).encode(),
        url="https://synthetic.example",
    )


def oauth_config() -> ClientConfig:
    return ClientConfig(
        auth_method="oauth",
        oauth_client_id="synthetic-client",
        oauth_client_secret="synthetic-secret",
        oauth_refresh_token="synthetic-refresh",
    )


def test_oauth_login_request_and_secret_safety() -> None:
    transport = MagicMock()
    transport.request.return_value = response(
        200, {"access_token": "synthetic-access", "expires_in": 3600,
              "refresh_token": "rotated-refresh"}
    )
    auth = AuthenticationService(oauth_config(), transport)

    auth.login()
    headers = auth.auth_provider.get_auth_headers()

    args = transport.request.call_args.kwargs
    assert transport.request.call_args.args == (
        "POST", "https://us1a.app.anaplan.com/oauth/token"
    )
    assert args["headers"] == {
        "Content-Type": "application/x-www-form-urlencoded",
        "_pyanaplan_skip_auth": "1",
    }
    assert "json" not in args
    assert args["data"] == {
        "grant_type": "refresh_token", "client_id": "synthetic-client",
        "client_secret": "synthetic-secret", "refresh_token": "synthetic-refresh",
    }
    assert headers == {"Authorization": "Bearer synthetic-access"}
    assert "synthetic-access" not in repr(auth._state)
    assert "synthetic-secret" not in repr(oauth_config())


def test_oauth_refresh_uses_rotated_refresh_token() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response(200, {"access_token": "access-1", "expires_in": 3600,
                       "refresh_token": "refresh-2"}),
        response(200, {"access_token": "access-2", "expires_in": 3600,
                       "refresh_token": "refresh-3"}),
    ]
    auth = AuthenticationService(oauth_config(), transport)
    auth.login()
    auth.refresh_token()

    assert transport.request.call_args.kwargs["data"]["refresh_token"] == "refresh-2"
    assert auth.auth_provider.get_auth_headers() == {"Authorization": "Bearer access-2"}
    assert auth._state is not None
    assert auth._state.refresh_token == "refresh-3"


def test_oauth_bad_response_is_public_auth_error() -> None:
    transport = MagicMock()
    transport.request.return_value = response(200, {"unexpected": "shape"})
    auth = AuthenticationService(oauth_config(), transport)

    with pytest.raises(PyanaplanAuthenticationFailedError, match="OAuth authentication failed") as caught:
        auth.login()

    assert "synthetic-secret" not in str(caught.value)
    assert "synthetic-refresh" not in str(caught.value)


def test_anaplan_token_parse_and_refresh_request() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response(200, {"tokenInfo": {"tokenValue": "anaplan-token",
                                    "expiresAt": int((time.time() + 7200) * 1000)}}),
        response(200, {"tokenInfo": {"tokenValue": "refreshed-token",
                                    "expiresAt": int((time.time() + 7200) * 1000)}}),
    ]
    config = ClientConfig(auth_method="ca", ca_certificate="cert.pem", ca_private_key="key.pem")
    auth = AuthenticationService(config, transport)
    auth._state = auth._parse_anaplan_token(transport.request())
    auth.refresh_token()

    call = transport.request.call_args
    assert call.args == ("POST", "https://auth.anaplan.com/token/refresh")
    assert call.kwargs["headers"]["Authorization"] == "AnaplanAuthToken anaplan-token"
    assert call.kwargs["headers"]["_pyanaplan_skip_auth"] == "1"
    assert auth.auth_provider.get_auth_headers() == {
        "Authorization": "AnaplanAuthToken refreshed-token"
    }


def test_validation_and_logout_clear_local_state() -> None:
    transport = MagicMock()
    transport.request.side_effect = [response(204), response(204)]
    auth = AuthenticationService(
        ClientConfig(auth_method="ca", ca_certificate="cert.pem", ca_private_key="key.pem"),
        transport,
    )
    auth._state = auth._parse_anaplan_token(
        response(200, {"tokenInfo": {"tokenValue": "temporary-token",
                                    "expiresAt": int((time.time() + 600) * 1000)}})
    )

    assert auth.validate_connection() is True
    auth.logout()
    assert auth.is_authenticated() is False
    assert transport.request.call_args.args == ("POST", "https://auth.anaplan.com/token/logout")


def test_logout_clears_state_even_if_remote_call_fails() -> None:
    transport = MagicMock()
    transport.request.side_effect = RuntimeError("network error")
    auth = AuthenticationService(
        ClientConfig(auth_method="ca", ca_certificate="cert.pem", ca_private_key="key.pem"),
        transport,
    )
    auth._state = auth._parse_anaplan_token(
        response(200, {"tokenInfo": {"tokenValue": "temporary-token",
                                    "expiresAt": int((time.time() + 600) * 1000)}})
    )

    with pytest.raises(RuntimeError):
        auth.logout()
    assert auth.is_authenticated() is False


def test_refresh_without_state_fails_safely() -> None:
    auth = AuthenticationService(oauth_config(), MagicMock())
    with pytest.raises(PyanaplanTokenRefreshError):
        auth.refresh_token()


def test_ca_payload_signature_and_certificate_header(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_bytes = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    cert_bytes = b"-----BEGIN CERTIFICATE-----\nSYNTHETIC\n-----END CERTIFICATE-----\n"
    cert_path, key_path = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_path.write_bytes(cert_bytes)
    key_path.write_bytes(private_bytes)
    transport = MagicMock()
    transport.request.return_value = response(
        200, {"tokenInfo": {"tokenValue": "synthetic-token",
                            "expiresAt": int((time.time() + 600) * 1000)}}
    )
    auth = AuthenticationService(
        ClientConfig(auth_method="ca", ca_certificate=str(cert_path), ca_private_key=str(key_path)),
        transport,
    )

    auth.login()
    call = transport.request.call_args.kwargs
    assert call["headers"]["Authorization"] == "CACertificate " + base64.b64encode(cert_bytes).decode()
    payload = call["json"]
    assert payload["encodedDataFormat"] == "v2"
    decoded = base64.b64decode(payload["encodedData"])
    assert len(decoded) == 108
    signature = base64.b64decode(payload["encodedSignedData"])
    private_key.public_key().verify(signature, decoded, padding.PKCS1v15(), hashes.SHA512())


@responses.activate
def test_oauth_against_requests_transport_makes_only_expected_http_call() -> None:
    endpoint = "https://oauth.example.test/oauth/token"
    responses.add(
        responses.POST, endpoint,
        json={"access_token": "synthetic-access", "expires_in": 1800}, status=200,
    )
    config = ClientConfig(
        auth_method="oauth", oauth_base_url="https://oauth.example.test",
        oauth_client_id="synthetic-id", oauth_client_secret="synthetic-secret",
        oauth_refresh_token="synthetic-refresh",
    )
    transport = RequestsHttpTransport(base_url="https://api.example.test")
    auth = AuthenticationService(config, transport)

    auth.login()

    assert len(responses.calls) == 1
    request = responses.calls[0].request
    assert request.url == endpoint
    assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert "_pyanaplan_skip_auth" not in request.headers
    assert parse_qs(request.body) == {
        "grant_type": ["refresh_token"],
        "client_id": ["synthetic-id"],
        "client_secret": ["synthetic-secret"],
        "refresh_token": ["synthetic-refresh"],
    }
    assert auth.auth_provider.get_auth_headers() == {"Authorization": "Bearer synthetic-access"}
    assert "synthetic-secret" not in repr(auth._state)
    transport.close()


def test_oauth_validate_connection_uses_users_me_with_bearer_header() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response(200, {"access_token": "oauth-access-token", "expires_in": 3600}),
        response(200, {"user": {"id": "user-1"}}),
        response(401),
        response(500),
    ]
    auth = AuthenticationService(oauth_config(), transport)
    auth.login()

    assert auth.validate_connection() is True
    validate_call = transport.request.call_args
    assert validate_call.args == ("GET", "https://api.anaplan.com/2/0/users/me")
    assert validate_call.kwargs["headers"] == {
        "Authorization": "Bearer oauth-access-token",
        "_pyanaplan_skip_auth": "1",
    }

    assert auth.validate_connection() is False
    with pytest.raises(PyanaplanAuthenticationFailedError, match="Authentication validation failed"):
        auth.validate_connection()