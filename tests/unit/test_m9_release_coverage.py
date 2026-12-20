"""M9 release readiness tests closing coverage gaps across CLI and services."""

from __future__ import annotations

import builtins
import importlib.util
import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import responses
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from pyanaplan import Client, __main__ as pyanaplan_main, cli
from pyanaplan.auth import AuthenticationService
from pyanaplan.common import (
    ClientConfig,
    PyanaplanAuthenticationFailedError,
    PyanaplanDownloadError,
    PyanaplanUploadError,
    PyanaplanValidationError,
)

_HAS_PANDAS = importlib.util.find_spec("pandas") is not None
from pyanaplan.services.export import ExportService
from pyanaplan.services.file import FileService
from pyanaplan.services.import_ import ImportService
from pyanaplan.services.process import ProcessService
from pyanaplan.services.read_request import ReadRequestService
from pyanaplan.transport import RequestsHttpTransport

INT_BASE = "https://api.anaplan.com/2/0"
AUTH_BASE = "https://auth.anaplan.com"


class _StaticAuth:
    def get_auth_headers(self) -> dict[str, str]:
        return {"Authorization": "AnaplanAuthToken tok-m9"}


def _make_transport() -> RequestsHttpTransport:
    return RequestsHttpTransport(
        base_url="https://api.anaplan.com",
        max_retries=0,
        auth_provider=_StaticAuth(),
    )


# ---------------------------------------------------------------------------
# __main__ and cli.py coverage
# ---------------------------------------------------------------------------


def test_main_module_dispatches_configure_subcommand(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[list[str]] = []

    def fake_configure(args: list[str] | None = None) -> int:
        captured.append(list(args or []))
        return 0

    monkeypatch.setattr(pyanaplan_main, "configure_main", fake_configure)
    assert pyanaplan_main.main(["configure", "--output", "x.env"]) == 0
    assert pyanaplan_main.main(["--output", "y.env"]) == 0
    assert captured == [["--output", "x.env"], ["--output", "y.env"]]

    monkeypatch.undo()
    with pytest.raises(SystemExit) as exc_info:
        pyanaplan_main.main(["configure", "--help"])
    assert exc_info.value.code == 0


def test_cli_format_env_value_quotes_and_rejects_newlines() -> None:
    assert cli.format_env_value("plain") == "plain"
    assert cli.format_env_value("hello world") == '"hello world"'
    assert cli.format_env_value('a"b') == '"a\\"b"'
    assert cli.format_env_value("val#1") == '"val#1"'
    with pytest.raises(PyanaplanValidationError):
        cli.format_env_value("line1\nline2")


def test_cli_read_prompt_handles_none_stdin_and_runtime_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", None)
    with pytest.raises(PyanaplanValidationError, match="Interactive input is unavailable"):
        cli._read_prompt(builtins.input, "Prompt: ")

    monkeypatch.setattr(sys, "stdin", io.StringIO("x"))

    def raise_stdin_runtime(_: str) -> str:
        raise RuntimeError("lost sys.stdin")

    with pytest.raises(PyanaplanValidationError, match="Interactive input is unavailable"):
        cli._read_prompt(raise_stdin_runtime, "Prompt: ")

    def raise_other_runtime(_: str) -> str:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        cli._read_prompt(raise_other_runtime, "Prompt: ")


def test_cli_prompt_configuration_validation_and_ca_flow(tmp_path: Path) -> None:
    # Invalid method
    with pytest.raises(PyanaplanValidationError, match="must be 'ca' or 'oauth'"):
        cli.prompt_configuration(
            input_fn=lambda _: "basic",
            secret_fn=lambda _: "",
            output_fn=lambda _: None,
        )

    # Empty required field
    answers = iter(["oauth", "", ""])
    with pytest.raises(PyanaplanValidationError, match="OAuth client ID is required"):
        cli.prompt_configuration(
            input_fn=lambda _: next(answers),
            secret_fn=lambda _: "sec",
            output_fn=lambda _: None,
        )

    # CA flow with missing cert/key files triggers warnings and returns config dict
    missing_cert = str(tmp_path / "missing_cert.pem")
    missing_key = str(tmp_path / "missing_key.pem")
    ca_answers = iter(["ca", missing_cert, missing_key, "", "", "", ""])
    warnings: list[str] = []
    values = cli.prompt_configuration(
        input_fn=lambda _: next(ca_answers),
        secret_fn=lambda _: "",
        output_fn=warnings.append,
    )
    assert values["ANAPLAN_AUTH_METHOD"] == "ca"
    assert values["ANAPLAN_CA_CERTIFICATE"] == missing_cert
    assert values["ANAPLAN_CA_PRIVATE_KEY"] == missing_key
    assert any("certificate file does not currently exist" in w for w in warnings)
    assert any("private key file does not currently exist" in w for w in warnings)


def test_cli_main_verify_true_and_false(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_file = tmp_path / "out.env"
    sample_values = {
        "ANAPLAN_AUTH_METHOD": "oauth",
        "ANAPLAN_OAUTH_BASE_URL": "https://us1a.app.anaplan.com",
        "ANAPLAN_OAUTH_CLIENT_ID": "cid",
        "ANAPLAN_OAUTH_CLIENT_SECRET": "csec",
        "ANAPLAN_OAUTH_REFRESH_TOKEN": "rtok",
        "ANAPLAN_BASE_URL": "https://api.anaplan.com",
        "ANAPLAN_TIMEOUT": "30",
        "ANAPLAN_MAX_RETRIES": "3",
    }
    monkeypatch.setattr(cli, "prompt_configuration", lambda: dict(sample_values))

    class _FakeClient:
        def __init__(self, valid: bool) -> None:
            self._valid = valid

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def validate_connection(self) -> bool:
            return self._valid

    monkeypatch.setattr(
        cli.Client,
        "from_env_file",
        classmethod(lambda cls, path, **kw: _FakeClient(True)),
    )
    assert cli.main(["--output", str(env_file), "--force", "--verify"]) == 0
    assert env_file.exists()

    monkeypatch.setattr(
        cli.Client,
        "from_env_file",
        classmethod(lambda cls, path, **kw: _FakeClient(False)),
    )
    assert cli.main(["--output", str(env_file), "--force", "--verify"]) == 1


# ---------------------------------------------------------------------------
# ExportService, ProcessService, ImportService gaps
# ---------------------------------------------------------------------------


@responses.activate
def test_export_process_import_list_get_resolve_and_validation() -> None:
    transport = _make_transport()
    exp_svc = ExportService(transport)
    proc_svc = ProcessService(transport)
    imp_svc = ImportService(transport)

    # Export list + resolve by name on 404 + get direct dict + malformed shape
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/exports/ByName",
        status=404,
        json={"status": {"code": 404, "message": "Not found"}},
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/exports",
        json={"exports": [{"id": "exp1", "name": "ByName"}]},
    )
    resolved_exp = exp_svc.resolve("ws1", "m1", "ByName")
    assert resolved_exp.id == "exp1"

    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/exports/exp1",
        json={"id": "exp1", "name": "ByName"},
    )
    assert exp_svc.get("ws1", "m1", "exp1").id == "exp1"

    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/exports/bad",
        json={"unexpected": True},
    )
    with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
        exp_svc.get("ws1", "m1", "bad")

    # Export run(wait=False) and to_dataframe() fallback file_id = export_id
    responses.add(
        responses.POST,
        f"{INT_BASE}/workspaces/ws1/models/m1/exports/exp1/tasks",
        json={"task": {"taskId": "t1", "taskState": "IN_PROGRESS"}},
    )
    task = exp_svc.run("ws1", "m1", "exp1", wait=False)
    assert task.id == "t1"

    responses.add(
        responses.POST,
        f"{INT_BASE}/workspaces/ws1/models/m1/exports/exp1/tasks",
        json={"task": {"taskId": "t2", "taskState": "COMPLETE", "result": {"successful": True}}},
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/exports/exp1/tasks/t2",
        json={"task": {"taskId": "t2", "taskState": "COMPLETE", "result": {"successful": True}}},
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/files/exp1/chunks",
        json={"chunks": [{"id": "0"}]},
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/files/exp1/chunks/0",
        body=b"col\n001\n",
        content_type="text/plain",
    )
    if _HAS_PANDAS:
        df = exp_svc.to_dataframe("ws1", "m1", "exp1", poll_interval=0.0)
        assert list(df["col"]) == ["001"]
    else:
        with pytest.raises(PyanaplanValidationError, match="pandas"):
            exp_svc.to_dataframe("ws1", "m1", "exp1", poll_interval=0.0)

    # Process get("process" key), resolve fallback, tasks(), malformed
    responses.add(
        responses.GET,
        f"{INT_BASE}/models/m1/processes/p1",
        json={"process": {"id": "p1", "name": "Proc"}},
    )
    assert proc_svc.get("ws1", "m1", "p1").name == "Proc"

    responses.add(
        responses.GET,
        f"{INT_BASE}/models/m1/processes/Proc",
        status=404,
        json={"status": {"code": 404}},
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/processes",
        json={"processes": [{"id": "p1", "name": "Proc"}]},
    )
    assert proc_svc.resolve("ws1", "m1", "Proc").id == "p1"

    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/processes/p1/tasks",
        json={"tasks": [{"taskId": "pt1", "taskState": "COMPLETE"}]},
    )
    assert len(proc_svc.tasks("ws1", "m1", "p1")) == 1

    responses.add(
        responses.GET,
        f"{INT_BASE}/models/m1/processes/bad",
        json={"unexpected": 1},
    )
    with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
        proc_svc.get("ws1", "m1", "bad")

    # Import get ("import" key and direct dict), run(wait=True), tasks(), malformed
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/i1",
        json={"import": {"id": "i1", "name": "Imp"}},
    )
    assert imp_svc.get("ws1", "m1", "i1").name == "Imp"
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/i1",
        json={"id": "i1", "name": "Imp"},
    )
    assert imp_svc.get("ws1", "m1", "i1").id == "i1"
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/bad",
        json={"unexpected": 1},
    )
    with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
        imp_svc.get("ws1", "m1", "bad")

    responses.add(
        responses.POST,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/i1/tasks",
        json={"task": {"taskId": "it1", "taskState": "COMPLETE", "result": {"successful": True}}},
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/i1/tasks/it1",
        json={"task": {"taskId": "it1", "taskState": "COMPLETE", "result": {"successful": True}}},
    )
    assert imp_svc.run("ws1", "m1", "i1", wait=True, poll_interval=0.0).id == "it1"

    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/i1/tasks",
        json={"tasks": [{"taskId": "it1", "taskState": "COMPLETE"}]},
    )
    assert len(imp_svc.tasks("ws1", "m1", "i1")) == 1

    # _make validation checks
    for svc in (exp_svc, proc_svc, imp_svc):
        with pytest.raises(PyanaplanValidationError, match="missing a valid ID"):
            svc._make({"id": "", "name": "x"}, "ws1", "m1")
        with pytest.raises(PyanaplanValidationError, match="invalid name"):
            svc._make({"id": "x1", "name": 123}, "ws1", "m1")


# ---------------------------------------------------------------------------
# FileService, ReadRequestService, and AuthenticationService gaps
# ---------------------------------------------------------------------------


@responses.activate
def test_file_service_edge_cases() -> None:
    transport = _make_transport()
    file_svc = FileService(transport)

    with pytest.raises(PyanaplanValidationError, match="content_type"):
        file_svc.upload("ws1", "m1", "f1", io.BytesIO(b"a"), content_type="")

    # Empty BytesIO uploads 1 empty chunk
    responses.add(
        responses.POST,
        f"{INT_BASE}/workspaces/ws1/models/m1/files/f1",
        json={"file": {"id": "f1", "chunkCount": -1}},
    )
    responses.add(
        responses.PUT,
        f"{INT_BASE}/workspaces/ws1/models/m1/files/f1/chunks/0",
        status=204,
    )
    responses.add(
        responses.POST,
        f"{INT_BASE}/workspaces/ws1/models/m1/files/f1/complete",
        json={"file": {"id": "f1", "chunkCount": 1}},
    )
    uploaded = file_svc.upload("ws1", "m1", "f1", io.BytesIO(b""))
    assert uploaded.id == "f1"

    # Non-bytes stream
    with pytest.raises(PyanaplanValidationError, match="must yield bytes"):
        file_svc.upload("ws1", "m1", "f1", io.StringIO("not-bytes"))  # type: ignore[arg-type]

    # Stream raising OSError
    class _BrokenStream:
        def read(self, _: int = -1) -> bytes:
            raise OSError("disk read failed")

    with pytest.raises(PyanaplanUploadError, match="Failed to read upload source"):
        file_svc.upload("ws1", "m1", "f1", _BrokenStream())

    # download_dump_bytes
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/i1/tasks/t1/dump/chunks",
        json={"chunks": [{"id": "0"}]},
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/imports/i1/tasks/t1/dump/chunks/0",
        body=b"err,row\nbad,1\n",
    )
    assert file_svc.download_dump_bytes("ws1", "m1", "i1", "t1") == b"err,row\nbad,1\n"

    # _post_optional_json malformed JSON
    responses.add(
        responses.POST,
        f"{INT_BASE}/workspaces/ws1/models/m1/files/f1/complete",
        body="not-json",
        status=200,
    )
    with pytest.raises(PyanaplanValidationError, match="malformed JSON"):
        file_svc._post_optional_json("/workspaces/ws1/models/m1/files/f1/complete")


@responses.activate
def test_read_request_service_edge_cases(tmp_path: Path) -> None:
    transport = _make_transport()
    rr_svc = ReadRequestService(transport)

    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/views/v1/readRequests/req1",
        json={"viewReadRequest": {"requestId": "req1", "requestState": "COMPLETE", "availablePages": 2}},
    )
    rr = rr_svc.get("ws1", "m1", "v1", "req1")
    assert rr.id == "req1"
    assert rr.available_pages == 2

    with pytest.raises(PyanaplanValidationError, match="end page index must be >= start"):
        list(rr_svc.iter_pages(rr, start=2, end=1))

    existing = tmp_path / "exists.csv"
    existing.write_text("x", encoding="utf-8")
    with pytest.raises(PyanaplanDownloadError, match="Destination already exists"):
        rr_svc.download_to(rr, existing, overwrite=False)

    # Multi-page CSV where page 0 has no trailing newline
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/views/v1/readRequests/req1/pages/0",
        body=b"col1,col2\nr1,1",
        content_type="text/csv",
    )
    responses.add(
        responses.GET,
        f"{INT_BASE}/workspaces/ws1/models/m1/views/v1/readRequests/req1/pages/1",
        body=b"col1,col2\nr2,2\n",
        content_type="text/csv",
    )
    dest = tmp_path / "merged.csv"
    rr_svc.download_to(rr, dest)
    assert dest.read_text(encoding="utf-8") == "col1,col2\nr1,1\nr2,2\n"


@responses.activate
def test_auth_service_error_branches(tmp_path: Path) -> None:
    auth_transport = RequestsHttpTransport(base_url=AUTH_BASE, max_retries=0)
    api_transport = _make_transport()

    # Unsupported auth_method
    bad_cfg = ClientConfig(
        auth_method="ca",
        ca_certificate="c.pem",
        ca_private_key="k.pem",
    )
    object.__setattr__(bad_cfg, "auth_method", "kerberos")
    with pytest.raises(PyanaplanValidationError, match="ANAPLAN_AUTH_METHOD"):
        AuthenticationService(bad_cfg, auth_transport).login()

    # CA missing cert/key rejected by ClientConfig
    with pytest.raises(PyanaplanValidationError, match="CA authentication requires"):
        ClientConfig(auth_method="ca")

    # Non-RSA key rejected
    ec_key = ec.generate_private_key(ec.SECP256R1())
    ec_pem = ec_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_file = tmp_path / "cert.pem"
    key_file = tmp_path / "ec_key.pem"
    cert_file.write_text("CERT", encoding="utf-8")
    key_file.write_bytes(ec_pem)

    ca_ec = ClientConfig(
        auth_method="ca",
        ca_certificate=str(cert_file),
        ca_private_key=str(key_file),
    )
    with pytest.raises(PyanaplanValidationError, match="RSA private key"):
        AuthenticationService(ca_ec, auth_transport).login()

    # Malformed auth JSON response (missing tokenInfo)
    responses.add(
        responses.POST,
        f"{AUTH_BASE}/token/authenticate",
        json={"status": "SUCCESS"},
    )
    with pytest.raises(PyanaplanAuthenticationFailedError, match="invalid"):
        AuthenticationService(ca_ec, auth_transport).login_basic("u", "p")
