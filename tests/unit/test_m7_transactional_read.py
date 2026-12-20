"""Unit and contract tests for Milestone M7: Transactional Read & List Data Layer."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from pyanaplan import (
    Client,
    PyanaplanDownloadError,
    PyanaplanTaskCancellationError,
    PyanaplanTaskFailedError,
    PyanaplanTaskTimeoutError,
    PyanaplanValidationError,
    TaskStatus,
    ViewReadRequest,
)
from pyanaplan.services.read_request import ReadRequestService
from pyanaplan.services.view import ViewService
from pyanaplan.transport.response import HttpResponse

_HAS_PANDAS = importlib.util.find_spec("pandas") is not None


def json_response(
    payload: object,
    *,
    status_code: int = 200,
    url: str = "https://api.anaplan.com/2/0/test",
) -> HttpResponse:
    return HttpResponse(
        status_code=status_code,
        headers={"Content-Type": "application/json"},
        content=json.dumps(payload).encode("utf-8"),
        url=url,
    )


def csv_response(
    payload: bytes,
    *,
    status_code: int = 200,
    url: str = "https://api.anaplan.com/2/0/test",
) -> HttpResponse:
    return HttpResponse(
        status_code=status_code,
        headers={"Content-Type": "text/csv"},
        content=payload,
        url=url,
    )


def empty_response(
    *,
    status_code: int = 204,
    url: str = "https://api.anaplan.com/2/0/test",
) -> HttpResponse:
    return HttpResponse(
        status_code=status_code,
        headers={},
        content=b"",
        url=url,
    )


class _FakeStreamResponse:
    def __init__(self, chunks: list[bytes], status_code: int = 200) -> None:
        self._chunks = chunks
        self.status_code = status_code

    def __enter__(self) -> _FakeStreamResponse:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        return None

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise PyanaplanDownloadError(f"HTTP {self.status_code}")

    def iter_bytes(self, chunk_size: int = 65536):
        del chunk_size
        yield from self._chunks


# ---------------------------------------------------------------------------
# List items (JSON, pagination, CSV, DataFrame)
# ---------------------------------------------------------------------------


def test_list_items_json_supports_listItems_and_items_and_pagination() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-12-12
    # (GET /2/0/workspaces/{workspaceId}/models/{modelId}/lists/{listId}/items).
    transport = MagicMock()
    transport.request.side_effect = [
        json_response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        json_response({"id": "lst-1", "name": "Regions"}),
        json_response(
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 2}},
                "listItems": [{"id": "101", "name": "North", "code": "N"}],
            }
        ),
        json_response(
            {
                "meta": {"paging": {"offset": 1, "currentPageSize": 1, "totalSize": 2}},
                "items": [{"id": "102", "name": "South", "code": "S"}],
            }
        ),
    ]

    lst = Client(transport=transport).model("w-1", "m-1").list("lst-1")
    rows = lst.items()

    assert [r["name"] for r in rows] == ["North", "South"]
    calls = transport.request.call_args_list
    assert calls[2].args[:2] == ("GET", "/2/0/workspaces/w-1/models/m-1/lists/lst-1/items")
    assert calls[2].kwargs["params"] is None
    assert calls[2].kwargs["headers"] == {"Accept": "application/json"}
    assert calls[3].kwargs["params"] == {"offset": 1}


def test_list_items_include_all_csv_and_dataframe() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        json_response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        json_response({"id": "lst-1", "name": "Regions"}),
        json_response({"listItems": [{"id": "101", "name": "North", "code": "001"}]}),
        csv_response(b"id,name,code\n101,North,001\n"),
        csv_response(b"id,name,code\n101,North,001\n"),
    ]

    lst = Client(transport=transport).model("w-1", "m-1").list("lst-1")
    rows = lst.items(include_all=True)
    raw_csv = lst.items_csv(include_all=True)
    assert len(rows) == 1
    assert raw_csv == b"id,name,code\n101,North,001\n"
    if _HAS_PANDAS:
        df = lst.to_dataframe(include_all=True)
        assert list(df.columns) == ["id", "name", "code"]
        assert df.loc[0, "code"] == "001"  # Preserves leading zeros via dtype=str
    else:
        with pytest.raises(PyanaplanValidationError, match="pandas"):
            lst.to_dataframe(include_all=True)

    calls = transport.request.call_args_list
    assert calls[2].kwargs["params"] == {"includeAll": "true"}
    assert calls[3].kwargs["params"] == {"includeAll": "true"}
    assert calls[3].kwargs["headers"] == {"Accept": "text/csv"}


def test_list_items_validates_include_all_and_malformed_payload() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        json_response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        json_response({"id": "lst-1", "name": "Regions"}),
        json_response({"unexpected": []}),
    ]
    lst = Client(transport=transport).model("w-1", "m-1").list("lst-1")

    with pytest.raises(PyanaplanValidationError, match="include_all"):
        lst.items(include_all="true")  # type: ignore[arg-type]

    with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
        lst.items()


# ---------------------------------------------------------------------------
# View cell data (JSON format=v1, pages, CSV, DataFrame)
# ---------------------------------------------------------------------------


def test_view_data_json_and_pages_mapping_and_string() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-12-12
    # (GET /2/0/models/{modelId}/views/{viewId}/data?format=v1).
    transport = MagicMock()
    transport.request.side_effect = [
        json_response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        json_response({"view": {"id": "v-1", "name": "Sales View", "moduleId": "mod-1"}}),
        json_response(
            {
                "pages": [{"dimensionId": "d-1", "itemId": "i-1", "itemName": "FY26"}],
                "columnCoordinates": [["li-1"]],
                "rows": [{"rowCoordinates": ["r-1"], "cells": [123.45]}],
            }
        ),
        json_response({"rows": []}),
    ]

    view = Client(transport=transport).model("w-1", "m-1").view("v-1")
    payload = view.data(pages={"d-1": "i-1", "d-2": "i-2"})
    payload_str = view.data(pages="d-1:i-1")

    assert payload["rows"][0]["cells"] == [123.45]
    assert payload_str == {"rows": []}

    calls = transport.request.call_args_list
    assert calls[2].args[:2] == ("GET", "/2/0/models/m-1/views/v-1/data")
    assert calls[2].kwargs["params"] == {"format": "v1", "pages": "d-1:i-1,d-2:i-2"}
    assert calls[2].kwargs["headers"] == {"Accept": "application/json"}
    assert calls[3].kwargs["params"] == {"format": "v1", "pages": "d-1:i-1"}


def test_view_data_csv_and_dataframe_and_validation() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        json_response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        json_response({"view": {"id": "v-1", "name": "Sales View"}}),
        csv_response(b"Region,Revenue\nNorth,0042\n"),
        csv_response(b"Region,Revenue\nNorth,0042\n"),
        json_response(["not-a-dict"]),
    ]

    view = Client(transport=transport).model("w-1", "m-1").view("v-1")
    raw_csv = view.data_csv(pages={"d-1": "i-1"})
    assert raw_csv == b"Region,Revenue\nNorth,0042\n"
    if _HAS_PANDAS:
        df = view.to_dataframe()
        assert df.loc[0, "Revenue"] == "0042"
    else:
        with pytest.raises(PyanaplanValidationError, match="pandas"):
            view.to_dataframe()

    calls = transport.request.call_args_list
    assert calls[2].args[:2] == ("GET", "/2/0/models/m-1/views/v-1/data")
    assert calls[2].kwargs["params"] == {"pages": "d-1:i-1"}
    assert calls[2].kwargs["headers"] == {"Accept": "text/csv"}
    assert calls[3].kwargs["params"] is None
    assert calls[3].kwargs["headers"] == {"Accept": "text/csv"}

    with pytest.raises(PyanaplanValidationError, match="format"):
        view.data(format="v2")
    with pytest.raises(PyanaplanValidationError, match="pages"):
        view.data(pages={})
    with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
        view.data()


# ---------------------------------------------------------------------------
# Async readRequests lifecycle (POST, polling, pages, download_to, DataFrame, DELETE)
# ---------------------------------------------------------------------------


def test_view_read_request_full_lifecycle_and_context_manager(tmp_path: Path) -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-12-12
    # (POST/GET/pages/DELETE .../views/{viewId}/readRequests).
    transport2 = MagicMock(spec=["request"])
    transport2.request.side_effect = [
        # POST readRequests
        json_response(
            {
                "viewReadRequest": {
                    "requestId": "req-1",
                    "requestState": "NOT_STARTED",
                    "availablePages": 0,
                    "url": "https://api.anaplan.com/2/0/workspaces/w-1/models/m-1/views/v-1/readRequests/req-1",
                }
            }
        ),
        # GET status #1 (IN_PROGRESS)
        json_response(
            {
                "viewReadRequest": {
                    "requestId": "req-1",
                    "requestState": "IN_PROGRESS",
                    "availablePages": 1,
                }
            }
        ),
        # GET status #2 (COMPLETE)
        json_response(
            {
                "viewReadRequest": {
                    "requestId": "req-1",
                    "requestState": "COMPLETE",
                    "availablePages": 2,
                    "successful": True,
                }
            }
        ),
        # GET page 0 & page 1 for download_to
        csv_response(b"Region,Amount\r\nNorth,10\r\n"),
        csv_response(b"Region,Amount\r\nSouth,20\r\n"),
        # GET page 0 & page 1 for to_dataframe
        csv_response(b"Region,Amount\nNorth,10\n"),
        csv_response(b"Region,Amount\nSouth,20\n"),
        # DELETE readRequest
        empty_response(status_code=204),
    ]

    clock_values = iter([0.0, 0.0, 0.5])
    sleep_calls: list[float] = []
    rr_service2 = ReadRequestService(
        transport2,
        clock=lambda: next(clock_values),
        sleep=sleep_calls.append,
    )
    vs2 = ViewService(transport2, read_request_service=rr_service2)
    bound_view = vs2._make({"id": "v-1", "name": "Large View"}, "w-1", "m-1")

    dest = tmp_path / "out.csv"
    with bound_view.read(export_type="TABULAR_MULTI_COLUMN") as req:
        assert isinstance(req, ViewReadRequest)
        assert req.status is TaskStatus.PENDING
        req.wait(timeout=10.0, poll_interval=0.25)
        assert req.status is TaskStatus.COMPLETED
        assert req.available_pages == 2
        assert req.successful is True

        written = req.download_to(dest)
        if _HAS_PANDAS:
            df = req.to_dataframe()
        else:
            df = None
            with pytest.raises(PyanaplanValidationError, match="pandas"):
                req.to_dataframe()
        assert not req.deleted

    assert req.deleted is True
    assert written == dest
    assert dest.read_bytes() == b"Region,Amount\r\nNorth,10\r\nSouth,20\r\n"
    if _HAS_PANDAS:
        assert df is not None
        assert list(df["Region"]) == ["North", "South"]
        assert list(df["Amount"]) == ["10", "20"]
    assert sleep_calls == [0.25, 0.25]

    calls = transport2.request.call_args_list
    assert calls[0].args[:2] == (
        "POST",
        "/2/0/workspaces/w-1/models/m-1/views/v-1/readRequests",
    )
    assert calls[0].kwargs["json"] == {"exportType": "TABULAR_MULTI_COLUMN"}
    assert calls[3].args[:2] == (
        "GET",
        "/2/0/workspaces/w-1/models/m-1/views/v-1/readRequests/req-1/pages/0",
    )
    assert calls[3].kwargs["headers"] == {"Accept": "text/csv"}
    assert calls[7].args[:2] == (
        "DELETE",
        "/2/0/workspaces/w-1/models/m-1/views/v-1/readRequests/req-1",
    )
    assert calls[7].kwargs["headers"] == {"Accept": "application/json"}


def test_read_request_streaming_download_to_and_deduplicate_toggle(tmp_path: Path) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        json_response(
            {
                "viewReadRequest": {
                    "requestId": "req-2",
                    "requestState": "COMPLETE",
                    "availablePages": 2,
                    "successful": True,
                }
            }
        ),
        empty_response(status_code=200),
    ]
    transport.stream.side_effect = [
        _FakeStreamResponse([b"ColA,ColB\n", b"1,2\n"]),
        _FakeStreamResponse([b"ColA,ColB\n3,4\n"]),
        _FakeStreamResponse([b"ColA,ColB\n1,2\n"]),
        _FakeStreamResponse([b"ColA,ColB\n3,4\n"]),
    ]

    service = ReadRequestService(transport)
    req = service.create("w-1", "m-1", "v-1")

    dedup_path = tmp_path / "dedup.csv"
    raw_path = tmp_path / "raw.csv"
    req.download_to(dedup_path, deduplicate_headers=True)
    req.download_to(raw_path, deduplicate_headers=False)
    req.delete()

    assert dedup_path.read_bytes() == b"ColA,ColB\n1,2\n3,4\n"
    assert raw_path.read_bytes() == b"ColA,ColB\n1,2\nColA,ColB\n3,4\n"
    assert req.deleted is True


def test_read_request_terminal_states_and_timeout() -> None:
    # 1. COMPLETE with successful=False -> PyanaplanTaskFailedError
    transport_fail = MagicMock(spec=["request"])
    transport_fail.request.side_effect = [
        json_response({"viewReadRequest": {"requestId": "req-f", "requestState": "NOT_STARTED"}}),
        json_response(
            {
                "viewReadRequest": {
                    "requestId": "req-f",
                    "requestState": "COMPLETE",
                    "successful": False,
                }
            }
        ),
    ]
    svc_fail = ReadRequestService(transport_fail, clock=lambda: 0.0, sleep=lambda _: None)
    req_fail = svc_fail.create("w-1", "m-1", "v-1")
    with pytest.raises(PyanaplanTaskFailedError, match="req-f"):
        req_fail.wait()

    # 2. CANCELLED -> PyanaplanTaskCancellationError
    transport_cancel = MagicMock(spec=["request"])
    transport_cancel.request.side_effect = [
        json_response({"viewReadRequest": {"requestId": "req-c", "requestState": "CANCELLED"}}),
    ]
    svc_cancel = ReadRequestService(transport_cancel)
    req_cancel = svc_cancel.create("w-1", "m-1", "v-1")
    with pytest.raises(PyanaplanTaskCancellationError, match="req-c"):
        req_cancel.wait()

    # 3. Timeout -> PyanaplanTaskTimeoutError
    transport_timeout = MagicMock(spec=["request"])
    transport_timeout.request.side_effect = [
        json_response({"viewReadRequest": {"requestId": "req-t", "requestState": "IN_PROGRESS"}}),
    ]
    ticks = iter([0.0, 2.0])
    svc_timeout = ReadRequestService(
        transport_timeout, clock=lambda: next(ticks), sleep=lambda _: None
    )
    req_timeout = svc_timeout.create("w-1", "m-1", "v-1")
    with pytest.raises(PyanaplanTaskTimeoutError, match="req-t"):
        req_timeout.wait(timeout=1.0, poll_interval=0.5)


def test_read_request_pages_validation_overwrite_and_context_cleanup_on_error(
    tmp_path: Path,
) -> None:
    transport = MagicMock(spec=["request"])
    transport.request.side_effect = [
        json_response(
            {
                "viewReadRequest": {
                    "requestId": "req-x",
                    "requestState": "COMPLETE",
                    "availablePages": 2,
                    "successful": True,
                }
            }
        ),
        csv_response(b"A\n1\n"),
        csv_response(b"A\n2\n"),
        # Failed download_to on page 1 cleans up temp file
        csv_response(b"A\n1\n"),
        requests.HTTPError("boom"),
        # Context manager __exit__ still attempts delete and does not mask caller error on PyanaplanError
        json_response({"message": "server error"}, status_code=500),
    ]
    service = ReadRequestService(transport)
    req = service.create("w-1", "m-1", "v-1")

    assert req.pages() == [b"A\n1\n", b"A\n2\n"]

    existing = tmp_path / "existing.csv"
    existing.write_bytes(b"keep")
    with pytest.raises(PyanaplanDownloadError, match="already exists"):
        req.download_to(existing, overwrite=False)

    target = tmp_path / "partial.csv"
    with pytest.raises(PyanaplanDownloadError, match="boom"):
        req.download_to(target)
    assert not target.exists()
    assert list(tmp_path.glob(".pyanaplan-*.tmp")) == []

    with pytest.raises(PyanaplanValidationError, match="export_type"):
        service.create("w-1", "m-1", "v-1", export_type="INVALID")
    with pytest.raises(PyanaplanValidationError, match="page_no"):
        req.download_page(-1)

    with pytest.raises(ValueError, match="caller error"):
        with req:
            raise ValueError("caller error")


def test_contextual_navigation_from_client_to_list_and_view_read() -> None:
    transport = MagicMock(spec=["request"])
    transport.request.side_effect = [
        json_response({"message": "not found"}, status_code=404),
        json_response({"workspaces": [{"id": "w-1", "name": "Finance"}]}),
        json_response({"message": "not found"}, status_code=404),
        json_response({"models": [{"id": "m-1", "name": "Planning", "workspaceId": "w-1"}]}),
        json_response({"id": "lst-1", "name": "Products"}),
        json_response({"listItems": [{"id": "p-1", "name": "Widget"}]}),
        json_response({"view": {"id": "v-1", "name": "Summary"}}),
        json_response({"rows": [{"rowCoordinates": ["p-1"], "cells": [99]}]}),
        json_response({"viewReadRequest": {"requestId": "req-nav", "requestState": "COMPLETE", "availablePages": 0, "successful": True}}),
        empty_response(status_code=204),
    ]

    client = Client(transport=transport)
    model = client.workspace("Finance").model("Planning")
    items = model.list("lst-1").items()
    view = model.view("v-1")
    data = view.data()
    with view.read() as req:
        assert req.id == "req-nav"
        assert req.pages() == []
        with pytest.raises(PyanaplanValidationError, match="no available pages"):
            req.to_dataframe()
    assert req.deleted is True
    assert items == [{"id": "p-1", "name": "Widget"}]
    assert data["rows"][0]["cells"] == [99]
