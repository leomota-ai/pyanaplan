"""Unit tests for interactive Basic authentication."""

from __future__ import annotations

import base64
import builtins
import getpass
from unittest.mock import MagicMock

import pytest

from pyanaplan import (
    Client,
    PyanaplanAuthenticationFailedError,
    PyanaplanValidationError,
)
from pyanaplan.client import BASIC_AUTH_WARNING
from pyanaplan.common import ClientConfig


def test_from_basic_auth_warns_prompts_authenticates_and_does_not_persist_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_transport = MagicMock()
    monkeypatch.setattr("pyanaplan.client.RequestsHttpTransport", lambda **kwargs: fake_transport)
    fake_transport.request.return_value = MagicMock(
        status_code=200,
        json=lambda: {
            "tokenInfo": {
                "tokenValue": "anaplan-basic-token",
                "expiresAt": 4102444800000,
            }
        },
    )

    outputs: list[str] = []
    prompts: list[str] = []

    def fake_input(prompt: str) -> str:
        prompts.append(prompt)
        return "  user@example.com  "

    def fake_secret(prompt: str) -> str:
        prompts.append(prompt)
        return "super-secret-password"

    client = Client.from_basic_auth(
        input_fn=fake_input,
        secret_fn=fake_secret,
        output_fn=outputs.append,
    )

    assert outputs == [BASIC_AUTH_WARNING]
    assert "No credentials will be saved" in BASIC_AUTH_WARNING
    assert "not recommended for automation or production" in BASIC_AUTH_WARNING
    assert "OAuth 2.0" in BASIC_AUTH_WARNING
    assert "Certificate Authority" in BASIC_AUTH_WARNING
    assert len(prompts) == 2
    assert client.is_authenticated() is True

    expected_b64 = base64.b64encode(b"user@example.com:super-secret-password").decode("ascii")
    fake_transport.request.assert_called_once_with(
        "POST",
        "https://auth.anaplan.com/token/authenticate",
        headers={
            "Authorization": f"Basic {expected_b64}",
            "_pyanaplan_skip_auth": "1",
        },
        timeout=30.0,
    )

    assert "super-secret-password" not in repr(client._config)
    assert "user@example.com" not in repr(client._config)
    assert "super-secret-password" not in repr(client._auth._state)
    assert "anaplan-basic-token" not in repr(client._auth._state)
    client.close()


def test_basic_auth_supports_refresh_validate_and_logout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_transport = MagicMock()
    monkeypatch.setattr("pyanaplan.client.RequestsHttpTransport", lambda **kwargs: fake_transport)
    fake_transport.request.side_effect = [
        MagicMock(
            status_code=200,
            json=lambda: {"tokenInfo": {"tokenValue": "tok-1", "expiresAt": 4102444800000}},
        ),
        MagicMock(
            status_code=200,
            json=lambda: {"tokenInfo": {"tokenValue": "tok-2", "expiresAt": 4102444800000}},
        ),
        MagicMock(status_code=200),
        MagicMock(status_code=204),
    ]

    client = Client.from_basic_auth(
        input_fn=lambda _: "user@example.com",
        secret_fn=lambda _: "secret",
        output_fn=lambda _: None,
    )
    client.refresh_token()
    assert client.validate_connection() is True
    client.logout()
    assert client.is_authenticated() is False
    client.close()

    calls = fake_transport.request.call_args_list
    assert calls[1].args[:2] == ("POST", "https://auth.anaplan.com/token/refresh")
    assert calls[1].kwargs["headers"]["Authorization"] == "AnaplanAuthToken tok-1"
    assert calls[2].args[:2] == ("GET", "https://auth.anaplan.com/token/validate")
    assert calls[2].kwargs["headers"]["Authorization"] == "AnaplanAuthToken tok-2"
    assert calls[3].args[:2] == ("POST", "https://auth.anaplan.com/token/logout")
    assert calls[3].kwargs["headers"]["Authorization"] == "AnaplanAuthToken tok-2"


@pytest.mark.parametrize(("username", "password"), [("", "secret"), ("   ", "secret"), ("user@example.com", "")])
def test_from_basic_auth_requires_non_empty_credentials_before_http(
    monkeypatch: pytest.MonkeyPatch, username: str, password: str
) -> None:
    fake_transport = MagicMock()
    monkeypatch.setattr("pyanaplan.client.RequestsHttpTransport", lambda **kwargs: fake_transport)

    with pytest.raises(PyanaplanValidationError, match="Username and password"):
        Client.from_basic_auth(
            input_fn=lambda _: username,
            secret_fn=lambda _: password,
            output_fn=lambda _: None,
        )

    fake_transport.request.assert_not_called()


def test_from_basic_auth_closes_transport_on_failure_without_leaking_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_transport = MagicMock()
    monkeypatch.setattr("pyanaplan.client.RequestsHttpTransport", lambda **kwargs: fake_transport)
    fake_transport.request.return_value = MagicMock(status_code=401)

    with pytest.raises(PyanaplanAuthenticationFailedError) as exc_info:
        Client.from_basic_auth(
            input_fn=lambda _: "user@example.com",
            secret_fn=lambda _: "top-secret-password",
            output_fn=lambda _: None,
        )

    assert "top-secret-password" not in str(exc_info.value)
    fake_transport.close.assert_called_once()


def test_basic_auth_cannot_be_loaded_from_env_or_env_file_or_non_interactive_login(
    tmp_path: Path,
) -> None:
    with pytest.raises(PyanaplanValidationError, match="interactive-only"):
        ClientConfig.from_environment({"ANAPLAN_AUTH_METHOD": "basic"})

    env_file = tmp_path / ".env"
    env_file.write_text("ANAPLAN_AUTH_METHOD=basic\n", encoding="utf-8")
    with pytest.raises(PyanaplanValidationError, match="interactive-only"):
        ClientConfig.from_env_file(env_file, environ={})

    client = Client(ClientConfig(auth_method="basic"), transport=MagicMock())
    with pytest.raises(PyanaplanValidationError, match="from_basic_auth"):
        client.login()
    client.close()
def test_from_basic_auth_resolves_dynamic_jupyter_input_getpass_and_flushed_print(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_transport = MagicMock()
    monkeypatch.setattr("pyanaplan.client.RequestsHttpTransport", lambda **kwargs: fake_transport)
    fake_transport.request.return_value = MagicMock(
        status_code=200,
        json=lambda: {"tokenInfo": {"tokenValue": "jupyter-tok", "expiresAt": 4102444800000}},
    )

    printed: list[tuple[tuple[object, ...], bool]] = []
    prompts: list[str] = []

    def fake_input(prompt: str = "") -> str:
        prompts.append(prompt)
        return "notebook@example.com"

    def fake_getpass(prompt: str = "Password: ") -> str:
        prompts.append(prompt)
        return "notebook-secret"

    def fake_print(*args: object, **kwargs: object) -> None:
        printed.append((args, bool(kwargs.get("flush", False))))

    monkeypatch.setattr(builtins, "input", fake_input)
    monkeypatch.setattr(getpass, "getpass", fake_getpass)
    monkeypatch.setattr(builtins, "print", fake_print)

    client = Client.from_basic_auth()
    assert client.is_authenticated() is True
    assert len(prompts) == 2
    assert printed == [((BASIC_AUTH_WARNING,), True)]
    client.close()


def test_from_basic_auth_handles_non_interactive_eof_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_transport = MagicMock()
    monkeypatch.setattr("pyanaplan.client.RequestsHttpTransport", lambda **kwargs: fake_transport)

    def raise_eof(_: str) -> str:
        raise EOFError("no stdin")

    with pytest.raises(PyanaplanValidationError, match="Interactive input is unavailable"):
        Client.from_basic_auth(
            input_fn=raise_eof,
            secret_fn=lambda _: "secret",
            output_fn=lambda _: None,
        )

    with pytest.raises(PyanaplanValidationError, match="Interactive input is unavailable"):
        Client.from_basic_auth(
            input_fn=lambda _: "user@example.com",
            secret_fn=raise_eof,
            output_fn=lambda _: None,
        )

    fake_transport.request.assert_not_called()
