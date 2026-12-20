"""Focused unit and contract tests for streaming transport, Files, Dumps, and optional pandas."""

from __future__ import annotations

import builtins
import io
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import responses

from pyanaplan import Client, File, PyanaplanNotFoundError
from pyanaplan.transport import RequestsHttpTransport
from pyanaplan.common.exceptions import (
    PyanaplanDownloadError,
    PyanaplanUploadError,
    PyanaplanValidationError,
)
from pyanaplan.services import FileService, TaskService
from pyanaplan.transport.response import HttpResponse, StreamingHttpResponse


def response(payload: object = b"", *, status_code: int = 200) -> HttpResponse:
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return HttpResponse(
        status_code,
        {"Content-Type": "application/json"},
        body,
        "https://api.example",
    )


@responses.activate
def test_requests_transport_stream_yields_chunks_and_translates_errors() -> None:
    url = "https://api.example.test/2/0/workspaces/w-1/models/m-1/files/f-1/chunks/0"
    responses.add(
        responses.GET,
        url,
        body=b"hello-stream-world",
        status=200,
        content_type="application/octet-stream",
    )
    responses.add(
        responses.GET,
        url,
        json={"message": "missing chunk"},
        status=404,
    )

    auth_provider = MagicMock()
    auth_provider.get_auth_headers.return_value = {"Authorization": "AnaplanAuthToken tok"}
    transport = RequestsHttpTransport(
        base_url="https://api.example.test",
        auth_provider=auth_provider,
    )

    with transport.stream("GET", "/2/0/workspaces/w-1/models/m-1/files/f-1/chunks/0") as stream_resp:
        stream_resp.raise_for_status()
        collected = b"".join(stream_resp.iter_bytes(chunk_size=5))

    assert collected == b"hello-stream-world"
    assert responses.calls[0].request.headers["Authorization"] == "AnaplanAuthToken tok"

    with transport.stream("GET", "/2/0/workspaces/w-1/models/m-1/files/f-1/chunks/0") as err_resp:
        with pytest.raises(PyanaplanNotFoundError, match="missing chunk"):
            err_resp.raise_for_status()

    transport.close()


def test_file_list_resolve_chunks_and_delete() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26.
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response(
            {
                "meta": {"paging": {"currentPageSize": 1, "offset": 0, "totalSize": 2}},
                "files": [{"id": "f-1", "name": "Actuals.csv"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"currentPageSize": 1, "offset": 1, "totalSize": 2}},
                "files": [{"id": "f-2", "name": "Budget.csv"}],
            }
        ),
        response({"chunks": [{"id": "0", "name": "Chunk 0"}, {"id": "1", "name": "Chunk 1"}]}),
        response(b"", status_code=204),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    files = model.files()
    chunks = files[0].chunks()
    files[0].delete()

    assert [(f.id, f.name) for f in files] == [("f-1", "Actuals.csv"), ("f-2", "Budget.csv")]
    assert [c["id"] for c in chunks] == ["0", "1"]
    assert transport.request.call_args_list[1].args[:2] == (
        "GET",
        "/2/0/workspaces/w-1/models/m-1/files",
    )
    assert transport.request.call_args_list[4].args[:2] == (
        "DELETE",
        "/2/0/workspaces/w-1/models/m-1/files/f-1",
    )


def test_file_upload_streams_chunks_and_completes(tmp_path: Path) -> None:
    # Provenance: Official Anaplan Integration API v2.0 chunked upload verified 2026-11-26.
    source_path = tmp_path / "data.csv"
    source_path.write_bytes(b"0123456789")

    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"files": [{"id": "f-1", "name": "data.csv"}]}),
        response(b"", status_code=200),
        response(b"", status_code=204),
        response(b"", status_code=204),
        response(b"", status_code=204),
        response({"file": {"id": "f-1", "name": "data.csv"}}),
    ]

    file_obj = Client(transport=transport).model("w-1", "m-1").file("data.csv")
    uploaded = file_obj.upload(source_path, chunk_size=4)

    assert uploaded.id == "f-1"
    upload_calls = transport.request.call_args_list[2:]
    assert [c.args[:2] for c in upload_calls] == [
        ("POST", "/2/0/workspaces/w-1/models/m-1/files/f-1"),
        ("PUT", "/2/0/workspaces/w-1/models/m-1/files/f-1/chunks/0"),
        ("PUT", "/2/0/workspaces/w-1/models/m-1/files/f-1/chunks/1"),
        ("PUT", "/2/0/workspaces/w-1/models/m-1/files/f-1/chunks/2"),
        ("POST", "/2/0/workspaces/w-1/models/m-1/files/f-1/complete"),
    ]
    assert upload_calls[0].kwargs["json"] == {"chunkCount": -1}
    assert [c.kwargs["data"] for c in upload_calls[1:4]] == [b"0123", b"4567", b"89"]
    assert upload_calls[4].kwargs["json"] == {"id": "f-1", "chunkCount": 3}

    with pytest.raises(PyanaplanUploadError):
        file_obj.upload(tmp_path / "missing.csv")
    with pytest.raises(PyanaplanValidationError):
        file_obj.upload(io.BytesIO(b"abc"), chunk_size=0)


def test_file_download_honors_adr0005_atomic_and_overwrite_rules(tmp_path: Path) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"files": [{"id": "f-1", "name": "out.csv"}]}),
        response({"chunks": [{"id": "0"}, {"id": "1"}]}),
    ]
    transport.stream.side_effect = [
        StreamingHttpResponse(
            200, {}, "https://api.example/0", lambda _: iter([b"col1\n", b"val1\n"])
        ),
        StreamingHttpResponse(
            200, {}, "https://api.example/1", lambda _: iter([b"val2\n"])
        ),
    ]

    file_obj = Client(transport=transport).model("w-1", "m-1").file("f-1")
    dest = tmp_path / "out.csv"
    result_path = file_obj.download(dest)

    assert result_path == dest
    assert dest.read_bytes() == b"col1\nval1\nval2\n"
    assert [p.name for p in tmp_path.iterdir()] == ["out.csv"]

    # Existing destination must not be overwritten by default and must make 0 HTTP calls.
    calls_before = transport.request.call_count
    with pytest.raises(PyanaplanDownloadError, match="already exists"):
        file_obj.download(dest)
    assert transport.request.call_count == calls_before

    # Mid-download failure with overwrite=True must preserve original destination and clean temp files.
    transport.request.side_effect = [response({"chunks": [{"id": "0"}, {"id": "1"}]})]
    transport.stream.side_effect = [
        StreamingHttpResponse(
            200, {}, "https://api.example/0", lambda _: iter([b"partial"])
        ),
        StreamingHttpResponse(
            500, {}, "https://api.example/1", lambda _: iter([b"boom"]), read_body=lambda: b"boom"
        ),
    ]
    with pytest.raises(Exception):
        file_obj.download(dest, overwrite=True)
    assert dest.read_bytes() == b"col1\nval1\nval2\n"
    assert [p.name for p in tmp_path.iterdir()] == ["out.csv"]


def test_task_failure_dump_download(tmp_path: Path) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response(
            {
                "task": {
                    "taskId": "t-1",
                    "taskState": "COMPLETE",
                    "result": {"successful": False, "failureDumpAvailable": True},
                }
            }
        ),
        response({"chunks": [{"id": "0"}]}),
    ]
    transport.stream.side_effect = [
        StreamingHttpResponse(
            200, {}, "https://api.example/dump/0", lambda _: iter([b"row,error\n1,bad\n"])
        )
    ]

    task = TaskService(transport).start("w-1", "m-1", "imports", "imp-1")
    assert task.has_failure_dump is True

    dump_path = task.download_failure_dump(tmp_path / "dump.csv")
    assert dump_path.read_bytes() == b"row,error\n1,bad\n"
    assert transport.request.call_args_list[1].args[:2] == (
        "GET",
        "/2/0/workspaces/w-1/models/m-1/imports/imp-1/tasks/t-1/dump/chunks",
    )

    with pytest.raises(PyanaplanValidationError, match="import"):
        transport.request.side_effect = [
            response({"task": {"taskId": "t-2", "taskState": "COMPLETE"}})
        ]
        proc_task = TaskService(transport).start("w-1", "m-1", "processes", "proc-1")
        proc_task.download_failure_dump(tmp_path / "proc.csv")


def test_optional_pandas_integration_and_missing_dependency_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pandas = pytest.importorskip("pandas")

    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"files": [{"id": "f-1", "name": "codes.csv"}]}),
        response({"chunks": [{"id": "0"}]}),
        response(b"", status_code=200),
        response(b"", status_code=204),
        response({"file": {"id": "f-1", "name": "codes.csv"}}),
        response({"export": {"id": "exp-1", "name": "Export Codes"}}),
        response(
            {
                "task": {
                    "taskId": "t-exp",
                    "taskState": "COMPLETE",
                    "result": {"successful": True, "objectId": "f-1"},
                }
            }
        ),
        response({"chunks": [{"id": "0"}]}),
    ]
    transport.stream.side_effect = [
        StreamingHttpResponse(
            200, {}, "https://api.example/0", lambda _: iter([b"code,name\n00123,Alpha\n"])
        ),
        StreamingHttpResponse(
            200, {}, "https://api.example/0", lambda _: iter([b"code,name\n00123,Alpha\n"])
        ),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    file_obj = model.file("f-1")
    df = file_obj.to_dataframe()
    assert list(df["code"]) == ["00123"]  # Preserves leading zeros.

    file_obj.upload_dataframe(pandas.DataFrame({"code": ["00123"], "name": ["Alpha"]}))
    assert transport.request.call_args_list[4].kwargs["data"] == b"code,name\n00123,Alpha\n"

    exported_df = model.export("exp-1").to_dataframe(poll_interval=0)
    assert list(exported_df["code"]) == ["00123"]

    # Simulate missing pandas at import time.
    real_import = builtins.__import__

    def fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "pandas":
            raise ImportError("No module named 'pandas'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(PyanaplanValidationError, match="pyanaplan\\[pandas\\]"):
        from pyanaplan.common.pandas_adapter import csv_bytes_to_dataframe

        csv_bytes_to_dataframe(b"a,b\n1,2\n")


def test_file_and_file_service_are_publicly_exported() -> None:
    assert File.__name__ == "File"
    assert FileService.__name__ == "FileService"
