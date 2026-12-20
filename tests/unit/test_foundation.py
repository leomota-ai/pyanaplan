"""Tests for configuration, public errors, redaction, and Client lifecycle."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from pyanaplan import Client, PyanaplanError, PyanaplanValidationError
from pyanaplan.common.config import ClientConfig
from pyanaplan.common.utils import redact
from pyanaplan.transport.exceptions import TransportConnectionError


def test_environment_config_selects_ca_without_repr_secrets() -> None:
    config = ClientConfig.from_environment(
        {
            "ANAPLAN_AUTH_METHOD": "ca",
            "ANAPLAN_CA_CERTIFICATE": "cert.pem",
            "ANAPLAN_CA_PRIVATE_KEY": "secret-key.pem",
            "ANAPLAN_TIMEOUT": "12.5",
        }
    )

    assert config.auth_method == "ca"
    assert config.timeout == 12.5
    assert "secret-key.pem" not in repr(config)


def test_environment_config_selects_oauth() -> None:
    config = ClientConfig.from_environment(
        {
            "ANAPLAN_AUTH_METHOD": "oauth",
            "ANAPLAN_OAUTH_CLIENT_ID": "synthetic-id",
            "ANAPLAN_OAUTH_CLIENT_SECRET": "synthetic-client-secret",
            "ANAPLAN_OAUTH_REFRESH_TOKEN": "synthetic-secret",
        }
    )

    assert config.auth_method == "oauth"
    assert "synthetic-secret" not in repr(config)
    assert "synthetic-client-secret" not in repr(config)


@pytest.mark.parametrize(
    "values",
    [
        {"ANAPLAN_AUTH_METHOD": "unknown"},
        {"ANAPLAN_AUTH_METHOD": "ca", "ANAPLAN_CA_CERTIFICATE": "cert.pem"},
        {"ANAPLAN_AUTH_METHOD": "oauth"},
        {"ANAPLAN_TIMEOUT": "nan"},
        {"ANAPLAN_MAX_RETRIES": "-1"},
    ],
)
def test_invalid_environment_config_raises_safe_error(values: dict[str, str]) -> None:
    with pytest.raises(PyanaplanValidationError):
        ClientConfig.from_environment(values)


def test_redact_handles_nested_data_and_bearer_strings() -> None:
    result = redact(
        {
            "Authorization": "Bearer synthetic-token",
            "nested": [{"refresh_token": "synthetic-refresh"}],
            "message": "failed: password=hunter2",
            "safe": "request failed",
        }
    )

    assert result == {
        "Authorization": "[REDACTED]",
        "nested": [{"refresh_token": "[REDACTED]"}],
        "message": "failed: password=[REDACTED]",
        "safe": "request failed",
    }


def test_transport_errors_are_catchable_as_public_sdk_errors() -> None:
    assert issubclass(TransportConnectionError, PyanaplanError)


def test_client_owns_and_closes_default_transport_once() -> None:
    client = Client()
    transport = client._transport
    close = MagicMock(wraps=transport.close)
    transport.close = close

    client.close()
    client.close()

    close.assert_called_once()


def test_client_does_not_close_injected_transport() -> None:
    transport = MagicMock()
    client = Client(transport=transport)

    with client:
        assert client._transport is transport
    client.close()

    transport.close.assert_not_called()


def test_from_environment_requires_explicit_auth_method(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANAPLAN_AUTH_METHOD", raising=False)

    with pytest.raises(PyanaplanValidationError, match="ANAPLAN_AUTH_METHOD"):
        Client.from_environment()


def test_from_environment_authenticates_immediately(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANAPLAN_AUTH_METHOD", "oauth")
    monkeypatch.setenv("ANAPLAN_OAUTH_CLIENT_ID", "synthetic-id")
    monkeypatch.setenv("ANAPLAN_OAUTH_CLIENT_SECRET", "synthetic-secret")
    monkeypatch.setenv("ANAPLAN_OAUTH_REFRESH_TOKEN", "synthetic-refresh")
    body = json.dumps({"access_token": "synthetic-access", "expires_in": 3600}).encode()
    with patch("pyanaplan.transport.http.requests.Session.request") as request:
        request.return_value.status_code = 200
        request.return_value.headers = {"Content-Type": "application/json"}
        request.return_value.content = body
        request.return_value.url = "https://us1a.app.anaplan.com/oauth/token"
        request.return_value.reason = "OK"
        client = Client.from_environment()

    try:
        assert client.is_authenticated()
        assert request.call_args.kwargs["data"]["grant_type"] == "refresh_token"
        assert request.call_args.kwargs["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    finally:
        client.close()


def test_from_environment_closes_transport_on_auth_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANAPLAN_AUTH_METHOD", "oauth")
    monkeypatch.setenv("ANAPLAN_OAUTH_CLIENT_ID", "synthetic-id")
    monkeypatch.setenv("ANAPLAN_OAUTH_CLIENT_SECRET", "synthetic-secret")
    monkeypatch.setenv("ANAPLAN_OAUTH_REFRESH_TOKEN", "synthetic-refresh")
    with patch("pyanaplan.transport.http.requests.Session.close") as close, patch(
        "pyanaplan.transport.http.requests.Session.request", side_effect=RuntimeError("failure")
    ):
        with pytest.raises(Exception):
            Client.from_environment()
    close.assert_called_once()

