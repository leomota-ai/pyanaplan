"""Unit and contract tests for Milestone M8: Transactional Write Layer."""

from __future__ import annotations

import json

import pytest
import responses

from pyanaplan import (
    Client,
    CurrentPeriod,
    List,
    ModelCalendar,
    Module,
    PyanaplanAuthorizationError,
    PyanaplanBadRequestError,
    PyanaplanValidationError,
    Version,
)
from pyanaplan.auth.service import AuthenticationState
from pyanaplan.services.list import _MAX_LIST_MUTATION_ITEMS


def _make_client() -> Client:
    client = Client()
    client._auth._state = AuthenticationState(token="test-token")
    return client


def _make_model(rsps: responses.RequestsMock):
    rsps.add(
        responses.GET,
        "https://api.anaplan.com/2/0/models/m-1?modelDetails=true",
        json={"model": {"id": "m-1", "name": "Planning", "currentWorkspaceId": "w-1"}},
        status=200,
    )
    return _make_client().model("w-1", "m-1")


class TestModuleWriteData:
    def test_write_data_by_id_and_name_coordinates_and_partial_failures(self) -> None:
        cells = [
            {
                "lineItemId": "li-1",
                "dimensions": [
                    {"dimensionId": "dim-1", "itemId": "it-1"},
                    {"dimensionName": "Time", "itemName": "Jan 26"},
                ],
                "value": 150.5,
            },
            {
                "lineItemName": "Active",
                "dimensions": [{"dimensionName": "Regions", "itemCode": "US"}],
                "value": True,
            },
        ]
        expected_response = {
            "meta": {"schema": "https://api.anaplan.com/2/0/objects/cellWrite"},
            "status": {"code": 200, "message": "Success"},
            "successfulCellCount": 1,
            "failedCellCount": 1,
            "ignoredCellCount": 0,
            "failures": [{"requestIndex": 1, "message": "Read-only cell"}],
        }
        with responses.RequestsMock() as rsps:
            model = _make_model(rsps)
            rsps.add(
                responses.GET,
                "https://api.anaplan.com/2/0/models/m-1/modules",
                json={"modules": [{"id": "mod-1", "name": "Revenue"}]},
                status=200,
            )
            rsps.add(
                responses.POST,
                "https://api.anaplan.com/2/0/models/m-1/modules/mod-1/data",
                json=expected_response,
                status=200,
            )
            module = model.module("Revenue")
            result = module.write_data(cells)

            assert result == expected_response
            post_call = rsps.calls[-1]
            assert post_call.request.method == "POST"
            assert post_call.request.headers["Accept"] == "application/json"
            assert post_call.request.headers["Authorization"] == "AnaplanAuthToken test-token"
            assert json.loads(post_call.request.body) == cells

    def test_write_data_validation_and_unbound_module(self) -> None:
        unbound = Module(id="mod-1", model_id="m-1", workspace_id="w-1", name="Rev")
        with pytest.raises(PyanaplanValidationError, match="not bound"):
            unbound.write_data([{"lineItemId": "li-1", "value": 1}])

        with responses.RequestsMock() as rsps:
            model = _make_model(rsps)
            rsps.add(
                responses.GET,
                "https://api.anaplan.com/2/0/models/m-1/modules",
                json={"modules": [{"id": "mod-1", "name": "Revenue"}]},
                status=200,
            )
            module = model.module("Revenue")

            with pytest.raises(PyanaplanValidationError, match="must not be empty"):
                module.write_data([])
            with pytest.raises(PyanaplanValidationError, match="sequence of mappings"):
                module.write_data("not-a-list")  # type: ignore[arg-type]
            with pytest.raises(PyanaplanValidationError, match="must be a mapping"):
                module.write_data(["bad"])  # type: ignore[list-item]
            with pytest.raises(PyanaplanValidationError, match="missing required 'value'"):
                module.write_data([{"lineItemId": "li-1"}])
            with pytest.raises(PyanaplanValidationError, match="lineItemId"):
                module.write_data([{"lineItemId": "  ", "value": 10}])
            with pytest.raises(PyanaplanValidationError, match="dimensions"):
                module.write_data([{"lineItemId": "li-1", "dimensions": "bad", "value": 10}])
            with pytest.raises(PyanaplanValidationError, match="entries must be mappings"):
                module.write_data([{"lineItemId": "li-1", "dimensions": ["bad"], "value": 10}])

    def test_write_data_malformed_response_raises_validation_error(self) -> None:
        with responses.RequestsMock() as rsps:
            model = _make_model(rsps)
            rsps.add(
                responses.GET,
                "https://api.anaplan.com/2/0/models/m-1/modules",
                json={"modules": [{"id": "mod-1", "name": "Revenue"}]},
                status=200,
            )
            rsps.add(
                responses.POST,
                "https://api.anaplan.com/2/0/models/m-1/modules/mod-1/data",
                json=["unexpected-list"],
                status=200,
            )
            module = model.module("Revenue")
            with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
                module.write_data([{"lineItem": "Sales", "value": 42}])


class TestListItemMutations:
    def _get_list(self, rsps: responses.RequestsMock) -> List:
        model = _make_model(rsps)
        rsps.add(
            responses.GET,
            "https://api.anaplan.com/2/0/workspaces/w-1/models/m-1/lists/lst-1",
            json={"metadata": {"id": "lst-1", "name": "Products"}},
            status=200,
        )
        return model.list("lst-1")

    def test_add_update_delete_items_contracts(self) -> None:
        with responses.RequestsMock() as rsps:
            lst = self._get_list(rsps)
            url = "https://api.anaplan.com/2/0/workspaces/w-1/models/m-1/lists/lst-1/items"

            rsps.add(
                responses.POST,
                f"{url}?action=add",
                json={"total": 2, "added": 2, "ignored": 0, "failures": []},
                status=200,
            )
            rsps.add(
                responses.PUT,
                url,
                json={"total": 1, "updated": 1, "ignored": 0, "failures": []},
                status=200,
            )
            rsps.add(
                responses.POST,
                f"{url}?action=delete",
                json={
                    "total": 2,
                    "deleted": 1,
                    "ignored": 0,
                    "failures": [{"requestIndex": 1, "message": "Item not found"}],
                },
                status=200,
            )

            add_res = lst.add_items([{"name": "Item A", "code": "A"}, {"name": "Item B", "code": "B"}])
            assert add_res["added"] == 2
            add_req = rsps.calls[-1].request
            assert add_req.method == "POST"
            assert add_req.params == {"action": "add"}
            assert json.loads(add_req.body) == {
                "items": [{"name": "Item A", "code": "A"}, {"name": "Item B", "code": "B"}]
            }

            upd_res = lst.update_items([{"code": "A", "name": "Item A Updated"}])
            assert upd_res["updated"] == 1
            upd_req = rsps.calls[-1].request
            assert upd_req.method == "PUT"
            assert upd_req.params == {}
            assert json.loads(upd_req.body) == {
                "items": [{"code": "A", "name": "Item A Updated"}]
            }

            del_res = lst.delete_items([{"code": "A"}, {"code": "MISSING"}])
            assert del_res["deleted"] == 1
            assert len(del_res["failures"]) == 1
            del_req = rsps.calls[-1].request
            assert del_req.method == "POST"
            assert del_req.params == {"action": "delete"}
            assert json.loads(del_req.body) == {"items": [{"code": "A"}, {"code": "MISSING"}]}

    def test_list_mutation_validation_and_error_propagation(self) -> None:
        with responses.RequestsMock() as rsps:
            lst = self._get_list(rsps)

            with pytest.raises(PyanaplanValidationError, match="must not be empty"):
                lst.add_items([])
            with pytest.raises(PyanaplanValidationError, match="sequence of mappings"):
                lst.update_items("bad")  # type: ignore[arg-type]
            with pytest.raises(PyanaplanValidationError, match="non-empty mapping"):
                lst.delete_items([{}])

            oversized = [{"code": "X"}] * (_MAX_LIST_MUTATION_ITEMS + 1)
            with pytest.raises(PyanaplanValidationError, match="100000"):
                lst.add_items(oversized)

            rsps.add(
                responses.POST,
                "https://api.anaplan.com/2/0/workspaces/w-1/models/m-1/lists/lst-1/items?action=add",
                json={"status": {"code": 403, "message": "Forbidden"}},
                status=403,
            )
            with pytest.raises(PyanaplanAuthorizationError):
                lst.add_items([{"name": "Item A"}])

            rsps.add(
                responses.PUT,
                "https://api.anaplan.com/2/0/workspaces/w-1/models/m-1/lists/lst-1/items",
                json=["unexpected"],
                status=200,
            )
            with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
                lst.update_items([{"code": "A", "name": "B"}])


class TestVersionSwitchoverAndCalendarWrites:
    def test_version_set_switchover_and_clear(self) -> None:
        with responses.RequestsMock() as rsps:
            model = _make_model(rsps)
            rsps.add(
                responses.GET,
                "https://api.anaplan.com/2/0/models/m-1/versions",
                json={
                    "versionMetadata": [
                        {"id": "v-1", "name": "Forecast", "isActual": False, "isCurrent": True}
                    ]
                },
                status=200,
            )
            rsps.add(
                responses.PUT,
                "https://api.anaplan.com/2/0/models/m-1/versions/v-1/switchover",
                json={
                    "versionMetadata": [
                        {
                            "id": "v-1",
                            "name": "Forecast",
                            "isActual": False,
                            "isCurrent": True,
                            "switchover": {"periodText": "Jun 26", "date": "2026-06-01"},
                        }
                    ]
                },
                status=200,
            )
            rsps.add(
                responses.PUT,
                "https://api.anaplan.com/2/0/models/m-1/versions/v-1/switchover",
                json={
                    "versionMetadata": {
                        "id": "v-1",
                        "name": "Forecast",
                        "switchover": {"periodText": "", "date": ""},
                    }
                },
                status=200,
            )
            rsps.add(
                responses.PUT,
                "https://api.anaplan.com/2/0/models/m-1/versions/v-1/switchover",
                json={"switchover": {"periodText": "Jul 26", "date": "2026-07-01"}},
                status=200,
            )

            version = model.version("Forecast")
            updated = version.set_switchover("2026-06-01")
            assert isinstance(updated, Version)
            assert updated.id == "v-1"
            assert updated.switchover_date == "2026-06-01"
            assert updated.switchover_period == "Jun 26"
            assert json.loads(rsps.calls[-1].request.body) == {"date": "2026-06-01"}

            cleared = updated.set_switchover("")
            assert cleared.switchover_date == ""
            assert json.loads(rsps.calls[-1].request.body) == {"date": ""}

            via_model = model.set_version_switchover("v-1", "2026-07-01")
            assert via_model.switchover_date == "2026-07-01"
            assert via_model.switchover_period == "Jul 26"

    def test_version_switchover_validation_and_actual_400(self) -> None:
        unbound = Version(id="v-1", workspace_id="w-1", model_id="m-1", name="Forecast")
        with pytest.raises(PyanaplanValidationError, match="not bound"):
            unbound.set_switchover("2026-06-01")

        with responses.RequestsMock() as rsps:
            model = _make_model(rsps)
            with pytest.raises(PyanaplanValidationError, match="YYYY-MM-DD"):
                model.set_version_switchover("v-1", "06-01-2026")
            with pytest.raises(PyanaplanValidationError, match="valid YYYY-MM-DD"):
                model.set_version_switchover("v-1", "2026-02-30")
            with pytest.raises(PyanaplanValidationError, match="YYYY-MM-DD"):
                model.set_version_switchover("v-1", 20260601)  # type: ignore[arg-type]

            rsps.add(
                responses.PUT,
                "https://api.anaplan.com/2/0/models/m-1/versions/v-actual/switchover",
                json={"status": {"code": 400, "message": "Cannot set switchover on Actual"}},
                status=400,
            )
            with pytest.raises(PyanaplanBadRequestError):
                model.set_version_switchover("v-actual", "2026-06-01")

    def test_set_current_period_and_clear(self) -> None:
        with responses.RequestsMock() as rsps:
            model = _make_model(rsps)
            url = "https://api.anaplan.com/2/0/workspaces/w-1/models/m-1/currentPeriod"
            rsps.add(
                responses.PUT,
                url,
                json={
                    "currentPeriod": {
                        "periodText": "Jun 26",
                        "lastDay": "2026-06-30",
                        "calendarType": "Calendar Months/Quarters/Years",
                    }
                },
                status=200,
            )
            rsps.add(
                responses.PUT,
                url,
                json={
                    "currentPeriod": {
                        "periodText": "",
                        "lastDay": "",
                        "calendarType": "Calendar Months/Quarters/Years",
                    }
                },
                status=200,
            )

            cp = model.set_current_period("2026-06-15")
            assert isinstance(cp, CurrentPeriod)
            assert cp.period_text == "Jun 26"
            assert cp.last_day == "2026-06-30"
            assert json.loads(rsps.calls[-1].request.body) == {"date": "2026-06-15"}

            cleared = model.set_current_period("")
            assert cleared.period_text == ""
            assert json.loads(rsps.calls[-1].request.body) == {"date": ""}

            with pytest.raises(PyanaplanValidationError, match="YYYY-MM-DD"):
                model.set_current_period("2026/06/15")

            rsps.add(responses.PUT, url, json={"unexpected": {}}, status=200)
            with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
                model.set_current_period("2026-06-15")

    def test_set_fiscal_year_on_model_and_calendar(self) -> None:
        unbound_cal = ModelCalendar(workspace_id="w-1", model_id="m-1")
        with pytest.raises(PyanaplanValidationError, match="not bound"):
            unbound_cal.set_fiscal_year("FY27")

        with responses.RequestsMock() as rsps:
            model = _make_model(rsps)
            cal_url = "https://api.anaplan.com/2/0/workspaces/w-1/models/m-1/modelCalendar"
            fy_url = f"{cal_url}/fiscalYear"

            rsps.add(
                responses.GET,
                cal_url,
                json={
                    "modelCalendar": {
                        "calendarType": "Calendar Months/Quarters/Years",
                        "fiscalYear": {
                            "year": "FY26",
                            "startDate": "2026-01-01",
                            "endDate": "2026-12-31",
                        },
                    }
                },
                status=200,
            )
            rsps.add(
                responses.PUT,
                fy_url,
                json={
                    "fiscalYear": {
                        "year": "FY27",
                        "startDate": "2027-01-01",
                        "endDate": "2027-12-31",
                    }
                },
                status=200,
            )
            rsps.add(
                responses.PUT,
                fy_url,
                json={
                    "modelCalendar": {
                        "calendarType": "Calendar Months/Quarters/Years",
                        "fiscalYear": {
                            "year": "FY28",
                            "startDate": "2028-01-01",
                            "endDate": "2028-12-31",
                        },
                    }
                },
                status=200,
            )

            cal = model.calendar()
            updated_cal = cal.set_fiscal_year("FY27")
            assert isinstance(updated_cal, ModelCalendar)
            assert updated_cal.fiscal_year == "FY27"
            assert updated_cal.fiscal_year_start_date == "2027-01-01"
            assert updated_cal.fiscal_year_end_date == "2027-12-31"
            assert json.loads(rsps.calls[-1].request.body) == {"year": "FY27"}

            via_model = model.set_fiscal_year("FY28")
            assert via_model.fiscal_year == "FY28"
            assert via_model.calendar_type == "Calendar Months/Quarters/Years"
            assert json.loads(rsps.calls[-1].request.body) == {"year": "FY28"}

            with pytest.raises(PyanaplanValidationError, match="Fiscal year identifier"):
                model.set_fiscal_year("  ")

            rsps.add(responses.PUT, fy_url, json={"unexpected": {}}, status=200)
            with pytest.raises(PyanaplanValidationError, match="unexpected shape"):
                model.set_fiscal_year("FY29")
