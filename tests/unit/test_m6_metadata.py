"""Unit and contract tests for Milestone M6 metadata endpoints and domain objects."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pyanaplan import (
    Client,
    CurrentPeriod,
    LineItem,
    ModelCalendar,
    PyanaplanAuthorizationError,
    PyanaplanNotFoundError,
    PyanaplanValidationError,
    User,
    Version,
)
from pyanaplan.services import UserService
from pyanaplan.transport.response import HttpResponse


def response(payload: object, *, status_code: int = 200) -> HttpResponse:
    return HttpResponse(
        status_code,
        {"Content-Type": "application/json"},
        json.dumps(payload).encode(),
        "https://api.example",
    )


def make_model(transport: MagicMock):
    transport.request.return_value = response(
        {"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}}
    )
    model = Client(transport=transport).model("w-1", "m-1")
    transport.request.reset_mock()
    return model


def test_top_level_and_service_exports() -> None:
    assert User.__name__ == "User"
    assert Version.__name__ == "Version"
    assert CurrentPeriod.__name__ == "CurrentPeriod"
    assert ModelCalendar.__name__ == "ModelCalendar"
    assert UserService.__name__ == "UserService"


# --- UserService & Client.user() ---


def test_client_user_me_returns_user_with_defensive_raw() -> None:
    transport = MagicMock()
    transport.request.return_value = response(
        {
            "meta": {"schema": "https://api.anaplan.com/2/0/objects/user"},
            "user": {
                "id": "u-me",
                "active": True,
                "email": "a.user@anaplan.com",
                "emailOptIn": False,
                "firstName": "A",
                "lastName": "User",
                "customerId": "cust-1",
                "lastLoginDate": "2026-12-12T10:00:00.000+0000",
            },
            "status": {"code": 200, "message": "Success"},
        }
    )

    user = Client(transport=transport).user()

    assert isinstance(user, User)
    assert user.id == "u-me"
    assert user.email == "a.user@anaplan.com"
    assert user.first_name == "A"
    assert user.last_name == "User"
    assert user.active is True
    assert user.email_opt_in is False
    assert user.customer_id == "cust-1"
    assert user.last_login_date == "2026-12-12T10:00:00.000+0000"
    raw = user.raw
    assert raw["id"] == "u-me"
    raw["id"] = "mutated"
    assert user.raw["id"] == "u-me"
    transport.request.assert_called_once_with("GET", "/2/0/users/me", params=None)


def test_client_user_by_id_quotes_identifier_and_supports_flat_payload() -> None:
    transport = MagicMock()
    transport.request.return_value = response({"id": "user/1", "email": "b@anaplan.com"})

    user = Client(transport=transport).user("user/1")

    assert user.id == "user/1"
    assert user.email == "b@anaplan.com"
    transport.request.assert_called_once_with("GET", "/2/0/users/user%2F1", params=None)


@pytest.mark.parametrize("bad_id", ["", "   "])
def test_client_user_rejects_empty_or_whitespace_id(bad_id: str) -> None:
    transport = MagicMock()
    with pytest.raises(PyanaplanValidationError, match="User identifier"):
        Client(transport=transport).user(bad_id)
    transport.request.assert_not_called()


@pytest.mark.parametrize(
    "payload",
    [
        {"status": {"code": 200}},
        {"user": {"id": ""}},
        {"user": {"id": "u-1", "email": 123}},
        {"user": {"id": "u-1", "active": "true"}},
    ],
)
def test_client_user_rejects_malformed_payloads(payload: dict[str, object]) -> None:
    transport = MagicMock()
    transport.request.return_value = response(payload)
    with pytest.raises(PyanaplanValidationError):
        Client(transport=transport).user()


def test_client_user_propagates_http_errors() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"message": "Forbidden"}, status_code=403),
        response({"message": "Not found"}, status_code=404),
    ]
    client = Client(transport=transport)

    with pytest.raises(PyanaplanAuthorizationError):
        client.user("u-99")
    with pytest.raises(PyanaplanNotFoundError):
        client.user("u-missing")


# --- Model-level LineItems ---


def test_model_line_items_default_and_include_all_and_dimensions() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.side_effect = [
        response(
            {
                "items": [
                    {
                        "id": "li-1",
                        "name": "Revenue",
                        "moduleId": "mod-1",
                        "moduleName": "P&L",
                    },
                    {"id": "li-2", "name": "Unscoped"},
                ]
            }
        ),
        response(
            {
                "items": [
                    {
                        "id": "li-1",
                        "name": "Revenue",
                        "moduleId": "mod-1",
                        "moduleName": "P&L",
                        "format": "NUMBER",
                    }
                ]
            }
        ),
        response({"dimensions": [{"id": "d-1", "name": "Products"}]}),
        response({"dimensions": [{"id": "d-1", "name": "Products"}]}),
        response({"items": [{"id": "p-1", "name": "Widget"}]}),
    ]

    items = model.line_items()
    assert len(items) == 2
    assert isinstance(items[0], LineItem)
    assert (items[0].id, items[0].module_id, items[0].module_name) == ("li-1", "mod-1", "P&L")
    assert (items[1].id, items[1].module_id) == ("li-2", None)

    detailed = model.line_items(include_all=True)
    assert detailed[0].raw["format"] == "NUMBER"
    assert detailed[0].dimensions()[0].id == "d-1"
    assert detailed[0].dimension("d-1").items() == [{"id": "p-1", "name": "Widget"}]

    calls = transport.request.call_args_list
    assert [c.args[:2] for c in calls] == [
        ("GET", "/2/0/models/m-1/lineItems"),
        ("GET", "/2/0/models/m-1/lineItems"),
        ("GET", "/2/0/models/m-1/lineItems/li-1/dimensions"),
        ("GET", "/2/0/models/m-1/lineItems/li-1/dimensions"),
        ("GET", "/2/0/models/m-1/lineItems/li-1/dimensions/d-1/items"),
    ]
    assert calls[0].kwargs["params"] is None
    assert calls[1].kwargs["params"] == {"includeAll": "true"}


def test_model_line_items_paginates_when_meta_paging_present() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.side_effect = [
        response(
            {
                "meta": {"paging": {"offset": 0, "currentPageSize": 1, "totalSize": 2}},
                "items": [{"id": "li-1", "name": "A", "moduleId": "mod-1"}],
            }
        ),
        response(
            {
                "meta": {"paging": {"offset": 1, "currentPageSize": 1, "totalSize": 2}},
                "items": [{"id": "li-2", "name": "B", "moduleId": "mod-2"}],
            }
        ),
    ]

    items = model.line_items(include_all=True)
    assert [i.id for i in items] == ["li-1", "li-2"]
    assert transport.request.call_args_list[0].kwargs["params"] == {"includeAll": "true"}
    assert transport.request.call_args_list[1].kwargs["params"] == {
        "includeAll": "true",
        "offset": 1,
    }


def test_model_line_item_resolution_id_name_missing_and_ambiguous() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.side_effect = [
        response(
            {
                "items": [
                    {"id": "li-1", "name": "Units", "moduleId": "mod-1"},
                    {"id": "li-2", "name": "Units", "moduleId": "mod-2"},
                    {"id": "li-3", "name": "Margin", "moduleId": "mod-1", "format": "NUMBER"},
                ]
            }
        ),
        response(
            {
                "items": [
                    {"id": "li-1", "name": "Units", "moduleId": "mod-1"},
                    {"id": "li-2", "name": "Units", "moduleId": "mod-2"},
                ]
            }
        ),
        response({"items": [{"id": "li-1", "name": "Units", "moduleId": "mod-1"}]}),
        response(
            {
                "items": [
                    {"id": "li-1", "name": "Units", "moduleId": "mod-1"},
                    {"id": "li-2", "name": "Units", "moduleId": "mod-2"},
                ]
            }
        ),
    ]

    assert model.line_item("Margin", include_all=True).id == "li-3"
    assert model.line_item("li-2").id == "li-2"
    with pytest.raises(PyanaplanNotFoundError, match="was not found in model"):
        model.line_item("Missing")
    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        model.line_item("Units")


def test_model_line_item_rejects_invalid_module_id_and_module_mismatch_still_fails() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.return_value = response(
        {"items": [{"id": "li-1", "name": "Bad", "moduleId": ""}]}
    )
    with pytest.raises(PyanaplanValidationError, match="invalid moduleId"):
        model.line_items()

    transport.request.side_effect = [
        response({"modules": [{"id": "mod-1", "name": "Sales"}]}),
        response({"items": [{"id": "li-1", "name": "Bad", "moduleId": "mod-other"}]}),
    ]
    module = model.module("mod-1")
    with pytest.raises(PyanaplanValidationError, match="mismatched moduleId"):
        module.line_items()


# --- Versions ---


def test_model_versions_parses_version_metadata_and_fallback_key() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.side_effect = [
        response(
            {
                "meta": {"schema": "https://api.anaplan.com/2/0/objects/version"},
                "versionMetadata": [
                    {
                        "id": "v-1",
                        "name": "Actual",
                        "code": "ACT",
                        "isActual": True,
                        "isCurrent": False,
                        "notes": "Locked actuals",
                    },
                    {
                        "id": "v-2",
                        "name": "Forecast",
                        "isActual": False,
                        "isCurrent": True,
                        "switchover": {"periodText": "Jun 26", "date": "2026-06-01"},
                        "formula": "Actual",
                    },
                    {
                        "id": "v-3",
                        "name": "Budget",
                        "isActual": False,
                        "switchover": "2026-01-01",
                    },
                ],
            }
        ),
        response({"versions": [{"id": "v-4", "name": "Plan"}]}),
    ]

    versions = model.versions()
    assert len(versions) == 3
    assert isinstance(versions[0], Version)
    assert (versions[0].id, versions[0].name, versions[0].code, versions[0].is_actual) == (
        "v-1",
        "Actual",
        "ACT",
        True,
    )
    assert versions[0].notes == "Locked actuals"
    assert (versions[1].switchover_date, versions[1].switchover_period, versions[1].formula) == (
        "2026-06-01",
        "Jun 26",
        "Actual",
    )
    assert (versions[2].switchover_date, versions[2].switchover_period) == ("2026-01-01", None)

    fallback = model.versions()
    assert [v.id for v in fallback] == ["v-4"]
    transport.request.assert_any_call("GET", "/2/0/models/m-1/versions", params=None)


def test_model_version_resolution_and_validation() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.side_effect = [
        response({"versionMetadata": [{"id": "v-1", "name": "Actual"}, {"id": "v-2", "name": "Forecast"}]}),
        response({"versionMetadata": [{"id": "v-1", "name": "Actual"}]}),
        response({"versionMetadata": [{"id": "v-1", "name": "Dup"}, {"id": "v-2", "name": "Dup"}]}),
        response({"versionMetadata": [{"id": "v-1", "switchover": 123}]}),
    ]

    assert model.version("Forecast").id == "v-2"
    with pytest.raises(PyanaplanNotFoundError, match="Version"):
        model.version("Missing")
    with pytest.raises(PyanaplanValidationError, match="ambiguous"):
        model.version("Dup")
    with pytest.raises(PyanaplanValidationError, match="switchover"):
        model.versions()


# --- Current Period & Model Calendar ---


def test_model_current_period_set_and_unset() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.side_effect = [
        response(
            {
                "meta": {"schema": "https://api.anaplan.com/2/0/objects/currentPeriod"},
                "currentPeriod": {
                    "periodText": "May 26",
                    "lastDay": "2026-05-31",
                    "calendarType": "Calendar Months/Quarters/Years",
                },
            }
        ),
        response(
            {
                "currentPeriod": {
                    "periodText": "",
                    "lastDay": "",
                    "calendarType": "Calendar Months/Quarters/Years",
                }
            }
        ),
    ]

    cp = model.current_period()
    assert isinstance(cp, CurrentPeriod)
    assert (cp.workspace_id, cp.model_id) == ("w-1", "m-1")
    assert (cp.period_text, cp.last_day, cp.calendar_type) == (
        "May 26",
        "2026-05-31",
        "Calendar Months/Quarters/Years",
    )

    unset_cp = model.current_period()
    assert (unset_cp.period_text, unset_cp.last_day) == ("", "")
    transport.request.assert_any_call(
        "GET", "/2/0/workspaces/w-1/models/m-1/currentPeriod", params=None
    )


def test_model_calendar_full_and_empty_weeks_general() -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.side_effect = [
        response(
            {
                "meta": {"schema": "https://api.anaplan.com/2/0/objects/modelCalendar"},
                "modelCalendar": {
                    "calendarType": "Calendar Months/Quarters/Years",
                    "fiscalYear": {
                        "year": "FY26",
                        "startDate": "2025-03-30",
                        "endDate": "2026-03-28",
                    },
                    "pastYearsCount": 1,
                    "futureYearsCount": 2,
                    "currentPeriod": {"periodText": "Jan 26", "lastDay": "2026-01-31"},
                    "totalsSelection": {"quarterTotals": True, "halfYearTotals": False},
                },
            }
        ),
        response({"modelCalendar": {}}),
    ]

    cal = model.calendar()
    assert isinstance(cal, ModelCalendar)
    assert cal.calendar_type == "Calendar Months/Quarters/Years"
    assert (cal.fiscal_year, cal.fiscal_year_start_date, cal.fiscal_year_end_date) == (
        "FY26",
        "2025-03-30",
        "2026-03-28",
    )
    assert (cal.past_years_count, cal.future_years_count) == (1, 2)
    assert isinstance(cal.current_period, CurrentPeriod)
    assert (cal.current_period.period_text, cal.current_period.last_day) == (
        "Jan 26",
        "2026-01-31",
    )
    totals = cal.totals_selection
    assert totals == {"quarterTotals": True, "halfYearTotals": False}
    totals["quarterTotals"] = False
    assert cal.totals_selection["quarterTotals"] is True

    empty_cal = model.calendar()
    assert empty_cal.calendar_type is None
    assert empty_cal.fiscal_year is None
    assert empty_cal.totals_selection == {}
    transport.request.assert_any_call(
        "GET", "/2/0/workspaces/w-1/models/m-1/modelCalendar", params=None
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"status": {"code": 200}},
        {"modelCalendar": {"pastYearsCount": True}},
        {"modelCalendar": {"fiscalYear": "FY26"}},
        {"modelCalendar": {"totalsSelection": []}},
    ],
)
def test_model_calendar_rejects_malformed_payloads(payload: dict[str, object]) -> None:
    transport = MagicMock()
    model = make_model(transport)
    transport.request.return_value = response(payload)
    with pytest.raises(PyanaplanValidationError):
        model.calendar()
