"""Focused contract tests for workspace and model discovery."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pyanaplan import Client, PyanaplanAPIError, PyanaplanAuthorizationError
from pyanaplan.common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from pyanaplan.transport.response import HttpResponse


def response(payload: object, *, status_code: int = 200) -> HttpResponse:
    return HttpResponse(
        status_code,
        {"Content-Type": "application/json"},
        json.dumps(payload).encode(),
        "https://api.example",
    )


def test_workspace_model_navigation_uses_collection_endpoints() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"message": "not found"}, status_code=404),
        response({"workspaces": [{"id": "w-1", "name": "Finance"}]}),
        response({"message": "not found"}, status_code=404),
        response({"models": [{"id": "m-1", "name": "Planning", "workspaceId": "w-1"}]}),
    ]
    client = Client(transport=transport)

    workspace = client.workspace("Finance")
    model = workspace.model("Planning")

    assert (workspace.id, workspace.name) == ("w-1", "Finance")
    assert (model.id, model.workspace_id, model.name) == ("m-1", "w-1", "Planning")
    calls = transport.request.call_args_list
    assert [call.args[:2] for call in calls] == [
        ("GET", "/2/0/workspaces/Finance"),
        ("GET", "/2/0/workspaces"),
        ("GET", "/2/0/models/Planning"),
        ("GET", "/2/0/models"),
    ]
    assert calls[0].kwargs["params"] == {"tenantDetails": "true"}
    assert calls[1].kwargs["params"] == {"tenantDetails": "true"}
    assert calls[2].kwargs["params"] == {"modelDetails": "true"}
    assert calls[3].kwargs["params"] is None


def test_workspace_name_ambiguity_is_not_silently_resolved() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"message": "not found"}, status_code=404),
        response({"workspaces": [{"id": "w-1", "name": "Shared"}, {"id": "w-2", "name": "Shared"}]}),
    ]

    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        Client(transport=transport).workspace("Shared")


def test_workspace_get_by_id_uses_single_resource_endpoint() -> None:
    transport = MagicMock()
    transport.request.return_value = response({"workspace": {"id": "w-1", "name": "Finance"}})

    workspace = Client(transport=transport).workspace("w-1")

    assert workspace.id == "w-1"
    transport.request.assert_called_once_with(
        "GET", "/2/0/workspaces/w-1", params={"tenantDetails": "true"}
    )


def test_workspace_resolution_falls_back_to_list_only_after_not_found() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"message": "missing"}, status_code=404),
        response({"workspaces": [{"id": "w-1", "name": "Finance"}]}),
    ]

    workspace = Client(transport=transport).workspace("Finance")

    assert workspace.id == "w-1"
    assert transport.request.call_count == 2


def test_workspace_resolution_does_not_hide_non_not_found_api_errors() -> None:
    transport = MagicMock()
    transport.request.return_value = response({"message": "denied"}, status_code=403)

    with pytest.raises(PyanaplanAuthorizationError):
        Client(transport=transport).workspace("Finance")

    transport.request.assert_called_once()


def test_model_get_by_id_uses_collection_endpoint_and_details_parameter() -> None:
    transport = MagicMock()
    transport.request.return_value = response(
        {"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}
    )

    client = Client(transport=transport)
    model = client.model("w-1", "m-1")

    assert model.id == "m-1"
    assert model.workspace_id == "w-1"
    transport.request.assert_called_once_with(
        "GET", "/2/0/models/m-1", params={"modelDetails": "true"}
    )


def test_client_model_resolves_model_by_name_in_workspace() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"message": "missing"}, status_code=404),
        response({"models": [{"id": "m-1", "name": "Planning", "workspaceId": "w-1"}]}),
    ]

    model = Client(transport=transport).model("w-1", "Planning")

    assert (model.id, model.workspace_id, model.name) == ("m-1", "w-1", "Planning")
    assert [call.args[:2] for call in transport.request.call_args_list] == [
        ("GET", "/2/0/models/Planning"),
        ("GET", "/2/0/models"),
    ]


def test_model_name_resolution_uses_workspace_scoped_list_and_rejects_ambiguity() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"message": "missing"}, status_code=404),
        response({
            "models": [
                {"id": "m-1", "name": "Planning", "workspaceId": "w-1"},
                {"id": "m-2", "name": "Planning", "workspaceId": "w-1"},
            ]
        }),
    ]

    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        Client(transport=transport).model("w-1", "Planning")

    assert transport.request.call_args_list[1].args[:2] == ("GET", "/2/0/models")
    assert transport.request.call_args_list[1].kwargs["params"] is None


def test_workspace_model_list_excludes_records_without_matching_workspace_id() -> None:
    transport = MagicMock()
    transport.request.return_value = response({
        "models": [
            {"id": "m-1", "name": "Planning", "workspaceId": "w-1"},
            {"id": "m-2", "name": "Unknown context"},
            {"id": "m-3", "name": "Other", "workspaceId": "w-2"},
        ]
    })

    client = Client(transport=transport)
    models = client.models("w-1")

    assert [(model.id, model.workspace_id) for model in models] == [("m-1", "w-1")]


@pytest.mark.parametrize(
    "payload",
    [
        {"workspaces": [{"name": "Missing ID"}]},
        {"workspaces": [None]},
    ],
)
def test_workspace_list_rejects_malformed_records(payload: object) -> None:
    transport = MagicMock()
    transport.request.return_value = response(payload)

    with pytest.raises(PyanaplanValidationError):
        Client(transport=transport).workspaces()


@pytest.mark.parametrize(
    "payload",
    [
        {"models": [{"name": "Missing ID", "workspaceId": "w-1"}]},
        {"models": [None]},
    ],
)
def test_model_list_rejects_malformed_records(payload: object) -> None:
    transport = MagicMock()
    transport.request.return_value = response(payload)

    with pytest.raises(PyanaplanValidationError):
        Client(transport=transport).models("w-1")


def test_api_error_subclasses_are_publicly_exported() -> None:
    from pyanaplan import PyanaplanNotFoundError as PublicNotFoundError

    assert issubclass(PublicNotFoundError, PyanaplanAPIError)
    assert PublicNotFoundError is PyanaplanNotFoundError


def test_model_lists_modules_through_model_scoped_endpoint() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}),
        response({
        "meta": {"paging": {"currentPageSize": 1, "offset": 0, "totalSize": 1}},
        "modules": [{"id": "mod-1", "name": "Revenue", "code": "REV"}],
        }),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    modules = model.modules()

    assert len(modules) == 1
    assert (modules[0].id, modules[0].model_id, modules[0].workspace_id, modules[0].name) == (
        "mod-1", "m-1", "w-1", "Revenue"
    )
    assert modules[0].raw["code"] == "REV"
    assert [call.args[:2] for call in transport.request.call_args_list] == [
        ("GET", "/2/0/models/m-1"), ("GET", "/2/0/models/m-1/modules")
    ]
    assert transport.request.call_args_list[1].kwargs["params"] is None


@pytest.mark.parametrize("identifier", ["mod-1", "Revenue"])
def test_model_resolves_module_by_id_or_name(identifier: str) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
    ]

    module = Client(transport=transport).model("w-1", "m-1").module(identifier)

    assert (module.id, module.name) == ("mod-1", "Revenue")
    assert transport.request.call_args_list[1].args[:2] == ("GET", "/2/0/models/m-1/modules")


def test_module_resolution_rejects_ambiguous_names() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}),
        response({"modules": [
            {"id": "mod-1", "name": "Revenue"},
            {"id": "mod-2", "name": "Revenue"},
        ]}),
    ]

    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        Client(transport=transport).model("w-1", "m-1").module("Revenue")


def test_module_resolution_raises_not_found() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}),
        response({"modules": []}),
    ]

    with pytest.raises(PyanaplanNotFoundError, match="Module"):
        Client(transport=transport).model("w-1", "m-1").module("Missing")


@pytest.mark.parametrize("payload", [
    {"unexpected": []},
    {"modules": [{"name": "Missing ID"}]},
    {"modules": [{"id": "mod-1", "name": 12}]},
    {"modules": [None]},
])
def test_module_listing_rejects_malformed_payload(payload: object) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}),
        response(payload),
    ]

    with pytest.raises(PyanaplanValidationError):
        Client(transport=transport).model("w-1", "m-1").modules()


def test_module_resolution_rejects_empty_identifier() -> None:
    transport = MagicMock()
    transport.request.return_value = response(
        {"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}
    )

    with pytest.raises(PyanaplanValidationError, match="identifier"):
        Client(transport=transport).model("w-1", "m-1").module(" ")

    assert transport.request.call_count == 1  # Only resolving the parent Model required a request.


def test_module_lists_line_items_using_documented_collection_endpoint() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": [
            {"moduleId": "mod-1", "moduleName": "Revenue", "id": "li-1", "name": "Sales"}
        ]}),
    ]

    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    items = module.line_items()

    assert len(items) == 1
    item = items[0]
    assert (item.id, item.name, item.workspace_id, item.model_id, item.module_id) == (
        "li-1", "Sales", "w-1", "m-1", "mod-1"
    )
    assert item.module_name == "Revenue"
    assert item.raw["moduleId"] == "mod-1"
    call = transport.request.call_args_list[2]
    assert call.args[:2] == (
        "GET", "/2/0/models/m-1/modules/mod-1/lineItems"
    )
    assert call.kwargs["params"] is None


@pytest.mark.parametrize("identifier", ["li-1", "Sales"])
def test_module_resolves_line_item_by_id_or_name(identifier: str) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": [{"id": "li-1", "name": "Sales"}]}),
    ]

    item = Client(transport=transport).model("w-1", "m-1").module("mod-1").line_item(identifier)

    assert (item.id, item.name) == ("li-1", "Sales")
    assert transport.request.call_args_list[2].args[:2] == (
        "GET", "/2/0/models/m-1/modules/mod-1/lineItems"
    )
    assert transport.request.call_count == 3


def test_line_item_resolution_rejects_duplicate_names_but_prefers_exact_id() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": [
            {"id": "Sales", "name": "Other"},
            {"id": "li-2", "name": "Sales"},
        ]}),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    assert module.line_item("Sales").id == "Sales"

    transport.request.side_effect = [
        response({"model": {"id": "m-1", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": [
            {"id": "li-1", "name": "Sales"}, {"id": "li-2", "name": "Sales"}
        ]}),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        module.line_item("Sales")


@pytest.mark.parametrize("payload", [
    {"unexpected": []},
    {"items": [{"name": "Missing ID"}]},
    {"items": [{"id": "li-1", "name": 12}]},
    {"items": [{"id": "li-1", "name": "Sales", "moduleName": 7}]},
    {"items": [None]},
])
def test_line_item_listing_rejects_malformed_payload(payload: object) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response(payload),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")

    with pytest.raises(PyanaplanValidationError):
        module.line_items()


def test_line_item_resolution_not_found_and_empty_identifier() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    with pytest.raises(PyanaplanValidationError, match="identifier"):
        module.line_item(" ")
    assert transport.request.call_count == 2

    transport.request.side_effect = None
    transport.request.return_value = response({"items": []})
    with pytest.raises(PyanaplanNotFoundError, match="Line item"):
        module.line_item("Missing")
    assert transport.request.call_count == 3


def test_line_item_service_and_domain_object_are_publicly_exported() -> None:
    from pyanaplan import LineItem
    from pyanaplan.services import LineItemService

    assert LineItem.__name__ == "LineItem"
    assert LineItemService.__name__ == "LineItemService"
def test_module_lists_line_items_with_include_all_metadata() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-24
    # (GET /2/0/models/{modelId}/modules/{moduleId}/lineItems?includeAll=true).
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({
            "meta": {"schema": "https://api.anaplan.com/2/0/objects/lineItem"},
            "status": {"code": 200, "message": "Success"},
            "items": [
                {
                    "moduleId": "mod-1",
                    "moduleName": "Revenue",
                    "id": "li-1",
                    "name": "Sales",
                    "format": "Number",
                    "formula": "Price * Volume",
                }
            ],
        }),
        response({
            "items": [
                {
                    "moduleId": "mod-1",
                    "moduleName": "Revenue",
                    "id": "li-1",
                    "name": "Sales",
                    "format": "Number",
                }
            ]
        }),
    ]

    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    items = module.line_items(include_all=True)
    resolved = module.line_item("Sales", include_all=True)

    assert len(items) == 1
    assert items[0].raw["format"] == "Number"
    assert items[0].raw["formula"] == "Price * Volume"
    assert resolved.raw["format"] == "Number"
    assert transport.request.call_args_list[2].kwargs["params"] == {"includeAll": "true"}
    assert transport.request.call_args_list[3].kwargs["params"] == {"includeAll": "true"}


def test_line_item_listing_accepts_empty_collection() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": []}),
    ]

    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")
    assert module.line_items() == []


@pytest.mark.parametrize(
    "record",
    [
        {"id": "li-1", "name": "Sales", "moduleId": "mod-other"},
        {"id": "li-1", "name": "Sales", "moduleId": 123},
    ],
)
def test_line_item_listing_rejects_mismatched_or_invalid_module_id(record: dict[str, object]) -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": [record]}),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")

    with pytest.raises(PyanaplanValidationError, match="moduleId"):
        module.line_items()


def test_line_item_resolution_rejects_duplicate_ids() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "workspaceId": "w-1"}}),
        response({"modules": [{"id": "mod-1", "name": "Revenue"}]}),
        response({"items": [
            {"id": "li-1", "name": "Sales A"},
            {"id": "li-1", "name": "Sales B"},
        ]}),
    ]
    module = Client(transport=transport).model("w-1", "m-1").module("mod-1")

    with pytest.raises(PyanaplanValidationError, match="duplicated"):
        module.line_item("li-1")


def test_model_listing_and_filtering_supports_official_current_workspace_id() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-24
    # (GET /2/0/models returns currentWorkspaceId and currentWorkspaceName).
    official_payload = {
        "meta": {
            "schema": "https://api.anaplan.com/2/0/objects/model",
            "paging": {"currentPageSize": 2, "totalSize": 2, "offset": 0},
        },
        "status": {"code": 200, "message": "Success"},
        "models": [
            {
                "id": "m-1",
                "activeState": "UNLOCKED",
                "name": "FP&A",
                "currentWorkspaceId": "w-1",
                "currentWorkspaceName": "Finance",
            },
            {
                "id": "m-2",
                "activeState": "UNLOCKED",
                "name": "HR",
                "currentWorkspaceId": "w-2",
                "currentWorkspaceName": "People",
            },
        ],
    }
    transport = MagicMock()
    transport.request.side_effect = [
        response(official_payload),
        response({"workspace": {"id": "w-1", "name": "Finance"}}),
        response(official_payload),
        response(official_payload),
    ]
    client = Client(transport=transport)

    scoped = client.models("w-1")
    via_workspace = client.workspace("w-1").models()
    all_models = client.models()

    assert [(m.id, m.workspace_id, m.name) for m in scoped] == [("m-1", "w-1", "FP&A")]
    assert [(m.id, m.workspace_id, m.name) for m in via_workspace] == [("m-1", "w-1", "FP&A")]
    assert [(m.id, m.workspace_id) for m in all_models] == [("m-1", "w-1"), ("m-2", "w-2")]


def test_model_get_supports_official_current_workspace_id() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-24
    # (GET /2/0/models/{modelId}?modelDetails=true).
    transport = MagicMock()
    transport.request.return_value = response({
        "status": {"code": 200, "message": "Success"},
        "model": {
            "id": "m-1",
            "name": "FP&A",
            "currentWorkspaceId": "w-1",
            "currentWorkspaceName": "Finance",
            "memoryUsage": 1024,
        },
    })

    model = Client(transport=transport).model("w-1", "m-1")

    assert (model.id, model.workspace_id, model.name) == ("m-1", "w-1", "FP&A")
    assert model.raw["memoryUsage"] == 1024
