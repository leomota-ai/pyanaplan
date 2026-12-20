"""Focused contract and unit tests for List and Dimension resources."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pyanaplan import Client, PyanaplanAuthorizationError
from pyanaplan.common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from pyanaplan.transport.response import HttpResponse


def response(payload: object, *, status_code: int = 200) -> HttpResponse:
    return HttpResponse(
        status_code,
        {"Content-Type": "application/json"},
        json.dumps(payload).encode(),
        "https://api.example",
    )


def test_model_lists_and_resolves_lists_using_official_contracts() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26.
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response(
            {
                "meta": {"paging": {"currentPageSize": 1, "offset": 0, "totalSize": 2}},
                "lists": [{"id": "l-1", "name": "Employees"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"currentPageSize": 1, "offset": 1, "totalSize": 2}},
                "lists": [{"id": "l-2", "name": "Departments"}],
            }
        ),
        response(
            {
                "status": {"code": 200, "message": "Success"},
                "metadata": {
                    "id": "l-1",
                    "name": "Employees",
                    "itemCount": 1500,
                    "numberedList": False,
                },
            }
        ),
        response({"message": "not found"}, status_code=404),
        response({"lists": [{"id": "l-1", "name": "Employees"}, {"id": "l-2", "name": "Departments"}]}),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    all_lists = model.lists()
    by_id = model.list("l-1")
    by_name = model.list("Departments")

    assert [(item.id, item.name) for item in all_lists] == [
        ("l-1", "Employees"),
        ("l-2", "Departments"),
    ]
    assert (by_id.id, by_id.name, by_id.workspace_id, by_id.model_id) == (
        "l-1",
        "Employees",
        "w-1",
        "m-1",
    )
    assert by_id.raw["itemCount"] == 1500
    assert by_name.id == "l-2"
    assert transport.request.call_args_list[1].args[:2] == (
        "GET",
        "/2/0/workspaces/w-1/models/m-1/lists",
    )
    assert transport.request.call_args_list[3].args[:2] == (
        "GET",
        "/2/0/workspaces/w-1/models/m-1/lists/l-1",
    )


def test_list_resolution_errors_and_malformed_payloads() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"message": "forbidden"}, status_code=403),
    ]
    model = Client(transport=transport).model("w-1", "m-1")

    with pytest.raises(PyanaplanAuthorizationError):
        model.list("Employees")

    with pytest.raises(PyanaplanValidationError, match="identifier"):
        model.list(" ")

    transport.request.side_effect = [
        response({"message": "not found"}, status_code=404),
        response({"lists": [{"id": "l-1", "name": "Dup"}, {"id": "l-2", "name": "Dup"}]}),
    ]
    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        model.list("Dup")

    transport.request.side_effect = [
        response({"message": "not found"}, status_code=404),
        response({"lists": [{"id": "l-1", "name": "A"}, {"id": "l-1", "name": "B"}]}),
    ]
    with pytest.raises(PyanaplanValidationError, match="duplicated"):
        model.list("l-1")

    transport.request.side_effect = [
        response({"message": "not found"}, status_code=404),
        response({"lists": []}),
    ]
    with pytest.raises(PyanaplanNotFoundError, match="List"):
        model.list("Missing")

    transport.request.side_effect = [response({"unexpected": {}})]
    with pytest.raises(PyanaplanValidationError):
        model.list("l-1")


def test_model_dimension_handle_is_lazy_and_supports_items_and_lookup() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26.
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response(
            {
                "meta": {"paging": {"currentPageSize": 1, "offset": 0, "totalSize": 2}},
                "items": [{"id": "i-1", "code": "ENG", "name": "England"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"currentPageSize": 1, "offset": 1, "totalSize": 2}},
                "items": [{"id": "i-2", "name": "Wales"}],
            }
        ),
        response({"items": [{"id": "i-1", "code": "ENG", "name": "England"}]}),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    dimension = model.dimension("dim-1")
    assert transport.request.call_count == 1  # No HTTP call when creating lazy handle.

    all_items = dimension.items()
    found = dimension.items(names=["England"], codes=["ENG"])

    assert all_items == [
        {"id": "i-1", "code": "ENG", "name": "England"},
        {"id": "i-2", "name": "Wales"},
    ]
    assert found == [{"id": "i-1", "code": "ENG", "name": "England"}]
    assert transport.request.call_args_list[1].args[:2] == (
        "GET",
        "/2/0/workspaces/w-1/models/m-1/dimensions/dim-1/items",
    )
    assert transport.request.call_args_list[3].args[:2] == (
        "POST",
        "/2/0/workspaces/w-1/models/m-1/dimensions/dim-1/items",
    )
    assert transport.request.call_args_list[3].kwargs["json"] == {
        "names": ["England"],
        "codes": ["ENG"],
    }


def test_view_and_line_item_dimensions_use_official_routes() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26.
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"viewId": "v-1", "viewName": "Summary"}),
        response({"items": [{"id": "i-1", "name": "North"}]}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": [{"id": "li-1", "name": "Sales", "moduleId": "mod-1"}]}),
        response(
            {
                "dimensions": [
                    {"id": "20000000003", "name": "Time"},
                    {"id": "101000000001", "name": "Products"},
                ]
            }
        ),
        response({"dimensions": [{"id": "101000000001", "name": "Products"}]}),
        response({"items": [{"id": "p-1", "name": "Widget"}]}),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    view_dim = model.view("v-1").dimension("101000000001")
    view_items = view_dim.items()

    line_item = model.module("mod-1").line_item("li-1")
    li_dims = line_item.dimensions()
    products_dim = line_item.dimension("Products")
    li_dim_items = products_dim.items()

    assert view_items == [{"id": "i-1", "name": "North"}]
    assert [d.name for d in li_dims] == ["Time", "Products"]
    assert products_dim.id == "101000000001"
    assert li_dim_items == [{"id": "p-1", "name": "Widget"}]

    calls = transport.request.call_args_list
    assert calls[2].args[:2] == ("GET", "/2/0/models/m-1/views/v-1/dimensions/101000000001/items")
    assert calls[5].args[:2] == ("GET", "/2/0/models/m-1/lineItems/li-1/dimensions")
    assert calls[7].args[:2] == (
        "GET",
        "/2/0/models/m-1/lineItems/li-1/dimensions/101000000001/items",
    )


def test_dimension_validation_guards() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"viewId": "v-1", "viewName": "Summary"}),
    ]
    model = Client(transport=transport).model("w-1", "m-1")
    dim = model.dimension("dim-1")

    with pytest.raises(PyanaplanValidationError):
        dim.items(names=[])
    with pytest.raises(PyanaplanValidationError):
        dim.items(names="England")  # type: ignore[arg-type]
    with pytest.raises(PyanaplanValidationError):
        dim.items(codes=[" "])

    view_dim = model.view("v-1").dimension("dim-1")
    with pytest.raises(PyanaplanValidationError, match="model-level"):
        view_dim.items(names=["England"])

    assert transport.request.call_count == 2


def test_list_and_dimension_are_publicly_exported() -> None:
    from pyanaplan import Dimension, List
    from pyanaplan.services import DimensionService, ListService

    assert List.__name__ == "List"
    assert Dimension.__name__ == "Dimension"
    assert ListService.__name__ == "ListService"
    assert DimensionService.__name__ == "DimensionService"
