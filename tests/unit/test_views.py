"""Focused contract and unit tests for View discovery and resolution."""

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


def test_model_lists_views_using_official_endpoint_and_optional_subsidiary_flag() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26
    # (GET /2/0/models/{modelId}/views).
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response(
            {
                "meta": {
                    "paging": {"currentPageSize": 1, "offset": 0, "totalSize": 1},
                    "schema": "https://api.anaplan.com/2/0/objects/view",
                },
                "status": {"code": 200, "message": "Success"},
                "views": [{"id": "v-1", "name": "Revenue", "moduleId": "mod-1", "code": ""}],
            }
        ),
        response(
            {
                "views": [
                    {"id": "v-1", "name": "Revenue", "moduleId": "mod-1"},
                    {"id": "li-9", "name": "SubView", "moduleId": "mod-1"},
                ]
            }
        ),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    default_views = model.views()
    all_views = model.views(include_subsidiary_views=True)

    assert len(default_views) == 1
    assert (
        default_views[0].id,
        default_views[0].workspace_id,
        default_views[0].model_id,
        default_views[0].module_id,
        default_views[0].name,
    ) == ("v-1", "w-1", "m-1", "mod-1", "Revenue")
    assert default_views[0].raw["code"] == ""
    assert len(all_views) == 2

    calls = transport.request.call_args_list
    assert calls[1].args[:2] == ("GET", "/2/0/models/m-1/views")
    assert calls[1].kwargs["params"] is None
    assert calls[2].args[:2] == ("GET", "/2/0/models/m-1/views")
    assert calls[2].kwargs["params"] == {"includesubsidiaryviews": "true"}


@pytest.mark.parametrize(
    "view_payload",
    [
        {
            "meta": {"schema": "https://api.anaplan.com/2/0/objects/view"},
            "status": {"code": 200, "message": "Success"},
            "viewId": "v-1",
            "viewName": "Revenue.Summary",
            "pages": [{"id": "20000000003", "name": "Version"}],
            "columns": [{"id": "101000000001", "name": "Time"}],
            "rows": [{"id": "101000000002", "name": "Line Items"}],
        },
        {
            # Official API omits empty axis fields rather than returning [].
            "status": {"code": 200, "message": "Success"},
            "viewId": "v-1",
            "viewName": "Revenue.Summary",
            "columns": [{"id": "101000000001", "name": "Time"}],
        },
    ],
)
def test_model_resolves_view_by_id_using_official_metadata_endpoint(
    view_payload: dict[str, object],
) -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26
    # (GET /2/0/models/{modelId}/views/{viewId}).
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response(view_payload),
    ]

    view = Client(transport=transport).model("w-1", "m-1").view("v-1")

    assert (view.id, view.name, view.workspace_id, view.model_id) == (
        "v-1",
        "Revenue.Summary",
        "w-1",
        "m-1",
    )
    assert view.raw["columns"] == [{"id": "101000000001", "name": "Time"}]
    assert transport.request.call_args_list[1].args[:2] == ("GET", "/2/0/models/m-1/views/v-1")


def test_model_view_falls_back_to_list_only_on_not_found() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response({"message": "not found"}, status_code=404),
        response({"views": [{"id": "v-1", "name": "Revenue.Summary", "moduleId": "mod-1"}]}),
    ]

    view = (
        Client(transport=transport)
        .model("w-1", "m-1")
        .view("Revenue.Summary", include_subsidiary_views=True)
    )

    assert (view.id, view.name, view.module_id) == ("v-1", "Revenue.Summary", "mod-1")
    assert [c.args[:2] for c in transport.request.call_args_list[1:]] == [
        ("GET", "/2/0/models/m-1/views/Revenue.Summary"),
        ("GET", "/2/0/models/m-1/views"),
    ]
    assert transport.request.call_args_list[2].kwargs["params"] == {
        "includesubsidiaryviews": "true"
    }


def test_model_view_does_not_hide_non_not_found_api_errors() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"message": "forbidden"}, status_code=403),
    ]

    with pytest.raises(PyanaplanAuthorizationError):
        Client(transport=transport).model("w-1", "m-1").view("Revenue.Summary")

    assert transport.request.call_count == 2


def test_module_lists_and_resolves_views_in_module_context() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26
    # (GET /2/0/models/{modelId}/modules/{moduleId}/views).
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"views": [{"id": "mod-1", "name": "Revenue"}]}),
        response(
            {
                "views": [
                    {"id": "mod-1", "name": "Revenue"},
                    {"id": "li-1", "name": "SubView"},
                ]
            }
        ),
        response(
            {
                "views": [
                    {"id": "mod-1", "name": "Revenue"},
                    {"id": "li-1", "name": "SubView"},
                ]
            }
        ),
    ]

    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    default_only = module.views()
    by_id = module.view("mod-1", include_subsidiary_views=True)
    by_name = module.view("SubView", include_subsidiary_views=True)

    assert len(default_only) == 1
    assert (default_only[0].id, default_only[0].module_id) == ("mod-1", "mod-1")
    assert by_id.id == "mod-1"
    assert (by_name.id, by_name.name, by_name.module_id) == ("li-1", "SubView", "mod-1")
    assert transport.request.call_args_list[2].args[:2] == (
        "GET",
        "/2/0/models/m-1/modules/mod-1/views",
    )
    assert transport.request.call_args_list[2].kwargs["params"] is None
    assert transport.request.call_args_list[3].kwargs["params"] == {
        "includesubsidiaryviews": "true"
    }


def test_view_resolution_prefers_exact_id_and_rejects_ambiguity_or_duplicates() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response(
            {
                "views": [
                    {"id": "Summary", "name": "Other"},
                    {"id": "v-2", "name": "Summary"},
                ]
            }
        ),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    assert module.view("Summary").id == "Summary"

    transport.request.side_effect = [
        response({"views": [{"id": "v-1", "name": "Summary"}, {"id": "v-2", "name": "Summary"}]}),
    ]
    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        module.view("Summary")

    transport.request.side_effect = [
        response({"views": [{"id": "v-1", "name": "A"}, {"id": "v-1", "name": "B"}]}),
    ]
    with pytest.raises(PyanaplanValidationError, match="duplicated"):
        module.view("v-1")


def test_view_resolution_not_found_and_empty_identifier() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")

    with pytest.raises(PyanaplanValidationError, match="identifier"):
        module.view(" ")
    assert transport.request.call_count == 2

    transport.request.side_effect = None
    transport.request.return_value = response({"views": []})
    with pytest.raises(PyanaplanNotFoundError, match="View"):
        module.view("Missing")
    assert transport.request.call_count == 3


@pytest.mark.parametrize(
    "payload",
    [
        {"unexpected": []},
        {"views": [{"name": "Missing ID"}]},
        {"views": [{"id": "v-1", "name": 12}]},
        {"views": [{"id": "v-1", "name": "Revenue", "moduleId": "mod-other"}]},
        {"views": [{"id": "v-1", "name": "Revenue", "moduleId": 99}]},
        {"views": [None]},
    ],
)
def test_module_view_listing_rejects_malformed_payload(payload: object) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response(payload),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")

    with pytest.raises(PyanaplanValidationError):
        module.views()


@pytest.mark.parametrize(
    "payload",
    [
        {"unexpected": {}},
        {"viewId": "v-1", "columns": "invalid"},
        {"viewId": "v-1", "rows": ["invalid"]},
        {"viewId": "v-1", "pages": 123},
    ],
)
def test_model_view_get_rejects_malformed_axes(payload: object) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response(payload),
    ]
    model = Client(transport=transport).model("w-1", "m-1")

    with pytest.raises(PyanaplanValidationError):
        model.view("v-1")


def test_view_and_view_service_are_publicly_exported() -> None:
    from pyanaplan import View
    from pyanaplan.services import ViewService

    assert View.__name__ == "View"
    assert ViewService.__name__ == "ViewService"
