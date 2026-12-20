"""Unit tests for ClientConfig.from_env_file, Client.from_env_file, and scripts/configure.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from pyanaplan import Client, PyanaplanAuthenticationFailedError, PyanaplanValidationError
from pyanaplan.common import ClientConfig


def _load_configure_module():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "configure.py"
    spec = importlib.util.spec_from_file_location("pyanaplan_configure", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_from_env_file_parses_quotes_comments_and_export_prefix(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Local Anaplan config\n"
        "\n"
        "export ANAPLAN_AUTH_METHOD='oauth'\n"
        'ANAPLAN_OAUTH_BASE_URL="https://eu1a.app.anaplan.com"\n'
        "ANAPLAN_OAUTH_CLIENT_ID = synthetic-client-id\n"
        "ANAPLAN_OAUTH_CLIENT_SECRET=synthetic-secret\n"
        "ANAPLAN_OAUTH_REFRESH_TOKEN=synthetic-refresh\n"
        "ANAPLAN_TIMEOUT=45\n"
        "ANAPLAN_MAX_RETRIES=2\n",
        encoding="utf-8",
    )

    config = ClientConfig.from_env_file(env_file, environ={})

    assert config.auth_method == "oauth"
    assert config.oauth_base_url == "https://eu1a.app.anaplan.com"
    assert config.oauth_client_id == "synthetic-client-id"
    assert config.oauth_client_secret == "synthetic-secret"
    assert config.oauth_refresh_token == "synthetic-refresh"
    assert config.timeout == 45.0
    assert config.max_retries == 2


def test_from_env_file_respects_override_environ_flag(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ANAPLAN_AUTH_METHOD=oauth\n"
        "ANAPLAN_OAUTH_CLIENT_ID=file-id\n"
        "ANAPLAN_OAUTH_CLIENT_SECRET=file-secret\n"
        "ANAPLAN_OAUTH_REFRESH_TOKEN=file-refresh\n",
        encoding="utf-8",
    )
    process_env = {"ANAPLAN_OAUTH_CLIENT_ID": "process-id"}

    default_cfg = ClientConfig.from_env_file(env_file, environ=process_env)
    overridden_cfg = ClientConfig.from_env_file(
        env_file, environ=process_env, override_environ=True
    )

    assert default_cfg.oauth_client_id == "process-id"
    assert overridden_cfg.oauth_client_id == "file-id"


def test_from_env_file_errors_safely_without_leaking_values(tmp_path: Path) -> None:
    missing = tmp_path / "missing.env"
    with pytest.raises(PyanaplanValidationError, match="could not be read"):
        ClientConfig.from_env_file(missing, environ={})

    bad_file = tmp_path / "bad.env"
    bad_file.write_text("SECRET_TOKEN_VALUE_WITHOUT_EQUALS\n", encoding="utf-8")
    with pytest.raises(PyanaplanValidationError, match="line 1") as exc_info:
        ClientConfig.from_env_file(bad_file, environ={})
    assert "SECRET_TOKEN_VALUE_WITHOUT_EQUALS" not in str(exc_info.value)


def test_client_from_env_file_authenticates_and_closes_on_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ANAPLAN_AUTH_METHOD=oauth\n"
        "ANAPLAN_OAUTH_CLIENT_ID=id\n"
        "ANAPLAN_OAUTH_CLIENT_SECRET=secret\n"
        "ANAPLAN_OAUTH_REFRESH_TOKEN=refresh\n",
        encoding="utf-8",
    )
    fake_transport = MagicMock()
    monkeypatch.setattr("pyanaplan.client.RequestsHttpTransport", lambda **kwargs: fake_transport)

    fake_transport.request.return_value = MagicMock(
        status_code=200,
        json=lambda: {"access_token": "tok", "expires_in": 1800},
    )
    client = Client.from_env_file(env_file, override_environ=True)
    assert client.is_authenticated() is True
    client.close()

    fake_transport.reset_mock()
    fake_transport.request.return_value = MagicMock(status_code=401)
    with pytest.raises(PyanaplanAuthenticationFailedError):
        Client.from_env_file(env_file, override_environ=True)
    fake_transport.close.assert_called_once()


def test_configure_script_prompts_writes_and_round_trips_without_echoing_secrets(
    tmp_path: Path,
) -> None:
    configure = _load_configure_module()
    outputs: list[str] = []
    inputs = iter(["oauth", "", "synthetic-client-id", "", "", ""])
    secrets = iter(["synthetic-secret-value", "synthetic-refresh-value"])

    values = configure.prompt_configuration(
        input_fn=lambda _: next(inputs),
        secret_fn=lambda _: next(secrets),
        output_fn=outputs.append,
    )
    env_path = configure.write_env_file(tmp_path / ".env", values)
    loaded = ClientConfig.from_env_file(env_path, environ={})

    assert loaded.auth_method == "oauth"
    assert loaded.oauth_client_id == "synthetic-client-id"
    assert loaded.oauth_client_secret == "synthetic-secret-value"
    assert loaded.oauth_refresh_token == "synthetic-refresh-value"
    combined_output = "\n".join(outputs)
    assert "synthetic-secret-value" not in combined_output
    assert "synthetic-refresh-value" not in combined_output

    with pytest.raises(FileExistsError):
        configure.write_env_file(env_path, values, overwrite=False)
    configure.write_env_file(env_path, values, overwrite=True)
def test_packaged_cli_and_python_m_entrypoint_help() -> None:
    import os
    import subprocess
    import sys

    from pyanaplan import cli

    outputs: list[str] = []
    inputs = iter(["oauth", "", "cli-client-id", "", "", ""])
    secrets = iter(["cli-secret-value", "cli-refresh-value"])
    values = cli.prompt_configuration(
        input_fn=lambda _: next(inputs),
        secret_fn=lambda _: next(secrets),
        output_fn=outputs.append,
    )
    assert values["ANAPLAN_OAUTH_CLIENT_ID"] == "cli-client-id"
    assert "# Generated by pyanaplan-configure" in cli.render_env_file(values)

    env = dict(os.environ)
    src_dir = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONPATH"] = src_dir if not env.get("PYTHONPATH") else f"{src_dir}{os.pathsep}{env['PYTHONPATH']}"

    for cmd in ([sys.executable, "-m", "pyanaplan", "--help"], [sys.executable, "-m", "pyanaplan", "configure", "--help"]):
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
        assert proc.returncode == 0
        assert "pyanaplan-configure" in proc.stdout
def test_prompt_configuration_resolves_dynamic_input_getpass_and_flushed_print(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import builtins
    import getpass

    from pyanaplan import cli

    inputs = iter(["oauth", "", "dyn-client-id", "", "", ""])
    secrets = iter(["dyn-secret", "dyn-refresh"])
    printed: list[tuple[tuple[object, ...], bool]] = []

    monkeypatch.setattr(builtins, "input", lambda _: next(inputs))
    monkeypatch.setattr(getpass, "getpass", lambda _: next(secrets))
    monkeypatch.setattr(
        builtins,
        "print",
        lambda *args, **kwargs: printed.append((args, bool(kwargs.get("flush", False)))),
    )

    values = cli.prompt_configuration()

    assert values["ANAPLAN_OAUTH_CLIENT_ID"] == "dyn-client-id"
    assert values["ANAPLAN_OAUTH_CLIENT_SECRET"] == "dyn-secret"
    assert values["ANAPLAN_OAUTH_REFRESH_TOKEN"] == "dyn-refresh"
    assert printed
    assert all(flushed for _, flushed in printed)


def test_prompt_configuration_handles_eof_gracefully() -> None:
    from pyanaplan import cli

    def raise_eof(_: str) -> str:
        raise EOFError("no stdin")

    with pytest.raises(PyanaplanValidationError, match="Interactive input is unavailable"):
        cli.prompt_configuration(
            input_fn=raise_eof,
            secret_fn=lambda _: "secret",
            output_fn=lambda _: None,
        )
