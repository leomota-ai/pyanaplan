"""Focused unit and contract tests for automatic offset pagination."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pyanaplan import Client
from pyanaplan.common.exceptions import PyanaplanValidationError
from pyanaplan.transport.response import HttpResponse


def response(payload: object, *, status_code: int = 200) -> HttpResponse:
    return HttpResponse(
        status_code,
        {"Content-Type": "application/json"},
        json.dumps(payload).encode(),
        "https://api.example",
    )


def test_single_page_without_paging_metadata_makes_one_request() -> None:
    transport = MagicMock()
    transport.request.return_value = response(
        {"workspaces": [{"id": "w-1", "name": "Finance"}]}
    )

    workspaces = Client(transport=transport).workspaces()

    assert [ws.id for ws in workspaces] == ["w-1"]
    transport.request.assert_called_once_with(
        "GET", "/2/0/workspaces", params={"tenantDetails": "true"}
    )


def test_single_page_with_complete_paging_metadata_makes_one_request() -> None:
    transport = MagicMock()
    transport.request.return_value = response(
        {
            "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 1}},
            "models": [{"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}],
        }
    )

    models = Client(transport=transport).models()

    assert [m.id for m in models] == ["m-1"]
    transport.request.assert_called_once_with("GET", "/2/0/models", params=None)


def test_workspace_listing_traverses_multiple_pages_preserving_query_params() -> None:
    # Provenance: Official Anaplan Integration API v2.0 paging contract verified 2026-11-26.
    transport = MagicMock()
    transport.request.side_effect = [
        response(
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 2, "totalSize": 5}},
                "workspaces": [{"id": "w-1", "name": "W1"}, {"id": "w-2", "name": "W2"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"offset": 2, "currentPageSize": 2, "totalSize": 5}},
                "workspaces": [{"id": "w-3", "name": "W3"}, {"id": "w-4", "name": "W4"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"offset": 4, "currentPageSize": 1, "totalSize": 5}},
                "workspaces": [{"id": "w-5", "name": "W5"}],
            }
        ),
    ]

    workspaces = Client(transport=transport).workspaces()

    assert [ws.id for ws in workspaces] == ["w-1", "w-2", "w-3", "w-4", "w-5"]
    assert [call.kwargs["params"] for call in transport.request.call_args_list] == [
        {"tenantDetails": "true"},
        {"tenantDetails": "true", "offset": 2},
        {"tenantDetails": "true", "offset": 4},
    ]


def test_model_listing_and_cross_page_resolution_support_pagination() -> None:
    page_1 = {
        "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 2}},
        "models": [{"id": "m-1", "name": "Alpha", "currentWorkspaceId": "w-2"}],
    }
    page_2 = {
        "meta": {"paging": {"offset": 1, "currentPageSize": 1, "totalSize": 2}},
        "models": [{"id": "m-2", "name": "Page 2 Model", "currentWorkspaceId": "w-1"}],
    }
    transport = MagicMock()
    transport.request.side_effect = [
        response({"workspace": {"id": "w-1", "name": "Finance"}}),
        response(page_1),
        response(page_2),
        response({"message": "not found"}, status_code=404),
        response(page_1),
        response(page_2),
    ]

    workspace = Client(transport=transport).workspace("w-1")
    scoped_models = workspace.models()
    resolved = workspace.model("Page 2 Model")

    assert [(m.id, m.workspace_id) for m in scoped_models] == [("m-2", "w-1")]
    assert (resolved.id, resolved.name) == ("m-2", "Page 2 Model")


def test_module_and_line_item_listing_traverse_multiple_pages() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response(
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 2}},
                "modules": [{"id": "mod-1", "name": "Revenue"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"offset": 1, "currentPageSize": 1, "totalSize": 2}},
                "modules": [{"id": "mod-2", "name": "Costs"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 2}},
                "items": [{"id": "li-1", "name": "Price", "moduleId": "mod-1"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"offset": 1, "currentPageSize": 1, "totalSize": 2}},
                "items": [{"id": "li-2", "name": "Volume", "moduleId": "mod-1"}],
            }
        ),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    modules = model.modules()
    line_items = modules[0].line_items(include_all=True)

    assert [mod.id for mod in modules] == ["mod-1", "mod-2"]
    assert [li.id for li in line_items] == ["li-1", "li-2"]
    assert transport.request.call_args_list[2].kwargs["params"] == {"offset": 1}
    assert transport.request.call_args_list[3].kwargs["params"] == {"includeAll": "true"}
    assert transport.request.call_args_list[4].kwargs["params"] == {
        "includeAll": "true",
        "offset": 1,
    }


def test_view_listing_traverses_multiple_pages_preserving_subsidiary_flag() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response(
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 2}},
                "views": [{"id": "v-1", "name": "Revenue", "moduleId": "mod-1"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"offset": 1, "currentPageSize": 1, "totalSize": 2}},
                "views": [{"id": "v-2", "name": "Revenue.Sub", "moduleId": "mod-1"}],
            }
        ),
    ]

    views = Client(transport=transport).model("w-1", "m-1").views(include_subsidiary_views=True)

    assert [v.id for v in views] == ["v-1", "v-2"]
    assert transport.request.call_args_list[1].kwargs["params"] == {
        "includesubsidiaryviews": "true"
    }
    assert transport.request.call_args_list[2].kwargs["params"] == {
        "includesubsidiaryviews": "true",
        "offset": 1,
    }


@pytest.mark.parametrize(
    "pages",
    [
        [{"meta": "invalid", "modules": [{"id": "mod-1", "name": "A"}]}],
        [{"meta": {"paging": "invalid"}, "modules": [{"id": "mod-1", "name": "A"}]}],
        [
            {
                "meta": {"paging": {"offset": "0", "currentPageSize": 1, "totalSize": 2}},
                "modules": [{"id": "mod-1", "name": "A"}],
            }
        ],
        [
            {
                "meta": {"paging": {"offset": True, "currentPageSize": 1, "totalSize": 2}},
                "modules": [{"id": "mod-1", "name": "A"}],
            }
        ],
        [
            {
                "meta": {"paging": {"offset": -1, "currentPageSize": 1, "totalSize": 2}},
                "modules": [{"id": "mod-1", "name": "A"}],
            }
        ],
        [
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 0, "totalSize": 5}},
                "modules": [{"id": "mod-1", "name": "A"}],
            }
        ],
        [
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 5}},
                "modules": [],
            }
        ],
        [
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 2, "totalSize": 5}},
                "modules": [{"id": "mod-1", "name": "A"}, {"id": "mod-2", "name": "B"}],
            },
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 2, "totalSize": 5}},
                "modules": [{"id": "mod-1", "name": "A"}, {"id": "mod-2", "name": "B"}],
            },
        ],
    ],
)
def test_malformed_or_stalled_pagination_raises_validation_error(
    pages: list[dict[str, object]],
) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        *[response(page) for page in pages],
    ]
    model = Client(transport=transport).model("w-1", "m-1")

    with pytest.raises(PyanaplanValidationError):
        model.modules()


def test_exports_returns_empty_list_when_collection_key_omitted_and_paging_empty() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response(
            {
                "meta": {"paging": {"currentPageSize": 0, "offset": 0, "totalSize": 0}},
                "status": {"code": 200, "message": "Success"},
            }
        ),
    ]
    model = Client(transport=transport).model("w-1", "m-1")
    assert model.exports() == []


def test_records_still_rejects_invalid_or_unexpected_collection_shapes() -> None:
    from pyanaplan.services._base import ServiceBase

    with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
        ServiceBase._records(
            {"exports": "invalid", "meta": {"paging": {"totalSize": 0}}},
            "exports",
        )
    with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
        ServiceBase._records({"unexpected": 1}, "exports")
