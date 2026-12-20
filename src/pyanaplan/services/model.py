"""Model API service."""

from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanNotFoundError, PyanaplanValidationError
from ._base import ServiceBase


class ModelService(ServiceBase):
    """Read and resolve models, versions, and calendar metadata through Integration API v2.0."""

    def list(self, workspace_id: str | None = None, *, workspace: Any = None) -> list[Any]:
        records = self._get_paginated_records("/models", "models")
        results: list[Any] = []
        for record in records:
            record_workspace = self._extract_workspace_id(record)
            # A workspace-scoped result must be backed by an explicit matching
            # workspace ID; missing metadata cannot safely establish context.
            if workspace_id is not None and record_workspace != workspace_id:
                continue
            inferred_workspace = workspace_id or record_workspace or ""
            results.append(self._make(record, inferred_workspace))
        return results

    def get(self, workspace_id: str, model_id: str, *, workspace: Any = None) -> Any:
        self._validate(workspace_id, model_id)
        payload = self._get_json(
            f"/models/{quote(model_id, safe='')}", params={"modelDetails": "true"}
        )
        if isinstance(payload, dict) and isinstance(payload.get("model"), dict):
            record = payload["model"]
        elif isinstance(payload, dict) and "id" in payload:
            record = payload
        else:
            raise PyanaplanValidationError("Anaplan model response has an unexpected shape")
        actual_workspace = self._extract_workspace_id(record) or workspace_id
        return self._make(record, actual_workspace)

    def resolve(self, workspace_id: str, name_or_id: str, *, workspace: Any = None) -> Any:
        self._validate(workspace_id, name_or_id)
        try:
            return self.get(workspace_id, name_or_id, workspace=workspace)
        except PyanaplanNotFoundError:
            pass
        matches = [m for m in self.list(workspace_id, workspace=workspace) if m.name == name_or_id]
        if not matches:
            raise PyanaplanNotFoundError(
                f"Model {name_or_id!r} was not found in workspace {workspace_id!r}"
            )
        if len(matches) > 1:
            raise PyanaplanValidationError(f"Model name {name_or_id!r} is ambiguous; use its ID")
        return matches[0]

    def list_versions(self, workspace_id: str, model_id: str) -> list[Any]:
        """List version metadata for a model."""
        self._validate(workspace_id, model_id)
        records = self._get_paginated_records(
            f"/models/{quote(model_id, safe='')}/versions",
            "versionMetadata",
            "versions",
        )
        return [self._make_version(record, workspace_id, model_id) for record in records]

    def resolve_version(self, workspace_id: str, model_id: str, name_or_id: str) -> Any:
        """Resolve a version by ID or name within a model."""
        self._validate(workspace_id, model_id)
        self._validate_non_empty(name_or_id, "Version")
        return self._select_unique(
            self.list_versions(workspace_id, model_id),
            name_or_id,
            resource="Version",
            scope_label=f"model {model_id!r}",
        )

    def get_current_period(self, workspace_id: str, model_id: str) -> Any:
        """Retrieve the current period configuration for a model."""
        self._validate(workspace_id, model_id)
        payload = self._get_json(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/currentPeriod"
        )
        if not isinstance(payload, Mapping) or not isinstance(payload.get("currentPeriod"), Mapping):
            raise PyanaplanValidationError("Anaplan current period response has an unexpected shape")
        return self._make_current_period(payload["currentPeriod"], workspace_id, model_id, raw=payload["currentPeriod"])

    def get_model_calendar(self, workspace_id: str, model_id: str) -> Any:
        """Retrieve the model calendar and fiscal year configuration for a model."""
        self._validate(workspace_id, model_id)
        payload = self._get_json(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/modelCalendar"
        )
        if not isinstance(payload, Mapping) or not isinstance(payload.get("modelCalendar"), Mapping):
            raise PyanaplanValidationError("Anaplan model calendar response has an unexpected shape")
        return self._make_model_calendar(payload["modelCalendar"], workspace_id, model_id)

    def set_version_switchover(
        self,
        workspace_id: str,
        model_id: str,
        version_id: str,
        date: str = "",
    ) -> Any:
        """Set or clear the switchover date for a model version."""
        self._validate(workspace_id, model_id)
        self._validate_non_empty(version_id, "Version")
        validated_date = self._validate_iso_date(date, "Switchover date", allow_empty=True)
        payload = self._put_json(
            f"/models/{quote(model_id, safe='')}/versions/{quote(version_id, safe='')}/switchover",
            json={"date": validated_date},
            headers={"Accept": "application/json"},
        )
        record = self._extract_version_record(payload, version_id)
        return self._make_version(record, workspace_id, model_id)

    def set_current_period(
        self,
        workspace_id: str,
        model_id: str,
        date: str = "",
    ) -> Any:
        """Set or clear the current period for a model."""
        self._validate(workspace_id, model_id)
        validated_date = self._validate_iso_date(date, "Current period date", allow_empty=True)
        payload = self._put_json(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/currentPeriod",
            json={"date": validated_date},
            headers={"Accept": "application/json"},
        )
        if not isinstance(payload, Mapping) or not isinstance(payload.get("currentPeriod"), Mapping):
            raise PyanaplanValidationError("Anaplan current period response has an unexpected shape")
        return self._make_current_period(
            payload["currentPeriod"],
            workspace_id,
            model_id,
            raw=payload["currentPeriod"],
        )

    def set_fiscal_year(
        self,
        workspace_id: str,
        model_id: str,
        year: str,
    ) -> Any:
        """Update the current fiscal year for a model."""
        from ..models.calendar import ModelCalendar

        self._validate(workspace_id, model_id)
        self._validate_non_empty(year, "Fiscal year")
        payload = self._put_json(
            f"/workspaces/{quote(workspace_id, safe='')}/models/{quote(model_id, safe='')}/modelCalendar/fiscalYear",
            json={"year": year},
            headers={"Accept": "application/json"},
        )
        if not isinstance(payload, Mapping):
            raise PyanaplanValidationError("Anaplan fiscal year response has an unexpected shape")
        if isinstance(payload.get("modelCalendar"), Mapping):
            return self._make_model_calendar(payload["modelCalendar"], workspace_id, model_id)
        fiscal_year_obj = payload.get("fiscalYear")
        if not isinstance(fiscal_year_obj, Mapping):
            raise PyanaplanValidationError("Anaplan fiscal year response has an unexpected shape")
        return ModelCalendar(
            workspace_id=workspace_id,
            model_id=model_id,
            fiscal_year=self._optional_str(fiscal_year_obj, "year", "Model calendar fiscalYear"),
            fiscal_year_start_date=self._optional_str(
                fiscal_year_obj, "startDate", "Model calendar fiscalYear"
            ),
            fiscal_year_end_date=self._optional_str(
                fiscal_year_obj, "endDate", "Model calendar fiscalYear"
            ),
            _service=self,
            _raw=payload,
        )

    @staticmethod
    def _validate_iso_date(value: str, label: str, *, allow_empty: bool = True) -> str:
        if not isinstance(value, str):
            raise PyanaplanValidationError(f"{label} must be a string in YYYY-MM-DD format")
        if value == "":
            if allow_empty:
                return ""
            raise PyanaplanValidationError(f"{label} must not be empty")
        if len(value) != 10:
            raise PyanaplanValidationError(f"{label} must be in YYYY-MM-DD format")
        try:
            datetime.date.fromisoformat(value)
        except ValueError as exc:
            raise PyanaplanValidationError(f"{label} must be a valid YYYY-MM-DD date") from exc
        return value

    @staticmethod
    def _extract_version_record(payload: Any, version_id: str) -> Mapping[str, Any]:
        if not isinstance(payload, Mapping):
            raise PyanaplanValidationError("Anaplan version switchover response has an unexpected shape")
        metadata = payload.get("versionMetadata")
        if isinstance(metadata, Mapping):
            return metadata
        if isinstance(metadata, list) and metadata and isinstance(metadata[0], Mapping):
            return metadata[0]
        if isinstance(payload.get("version"), Mapping):
            return payload["version"]
        if "id" in payload:
            return payload
        if "switchover" in payload:
            return {"id": version_id, "switchover": payload["switchover"]}
        raise PyanaplanValidationError("Anaplan version switchover response has an unexpected shape")

    def _make_model_calendar(
        self,
        record: Mapping[str, Any],
        workspace_id: str,
        model_id: str,
    ) -> Any:
        from ..models.calendar import ModelCalendar

        calendar_type = self._optional_str(record, "calendarType", "Model calendar")
        fiscal_year_obj = record.get("fiscalYear")
        fiscal_year: str | None = None
        fiscal_start: str | None = None
        fiscal_end: str | None = None
        if fiscal_year_obj is not None:
            if not isinstance(fiscal_year_obj, Mapping):
                raise PyanaplanValidationError("Model calendar response contains an invalid fiscalYear")
            fiscal_year = self._optional_str(fiscal_year_obj, "year", "Model calendar fiscalYear")
            fiscal_start = self._optional_str(fiscal_year_obj, "startDate", "Model calendar fiscalYear")
            fiscal_end = self._optional_str(fiscal_year_obj, "endDate", "Model calendar fiscalYear")

        past_years = self._optional_int(record, "pastYearsCount", "Model calendar")
        future_years = self._optional_int(record, "futureYearsCount", "Model calendar")

        nested_cp_raw = record.get("currentPeriod")
        nested_cp = None
        if nested_cp_raw is not None:
            if not isinstance(nested_cp_raw, Mapping):
                raise PyanaplanValidationError("Model calendar response contains an invalid currentPeriod")
            nested_cp = self._make_current_period(
                nested_cp_raw, workspace_id, model_id, raw=nested_cp_raw
            )

        totals_raw = record.get("totalsSelection")
        if totals_raw is None:
            totals: Mapping[str, Any] = {}
        elif isinstance(totals_raw, Mapping):
            totals = dict(totals_raw)
        else:
            raise PyanaplanValidationError("Model calendar response contains an invalid totalsSelection")

        return ModelCalendar(
            workspace_id=workspace_id,
            model_id=model_id,
            calendar_type=calendar_type,
            fiscal_year=fiscal_year,
            fiscal_year_start_date=fiscal_start,
            fiscal_year_end_date=fiscal_end,
            past_years_count=past_years,
            future_years_count=future_years,
            current_period=nested_cp,
            _service=self,
            _totals_selection=totals,
            _raw=record,
        )

    @staticmethod
    def _optional_str(record: Mapping[str, Any], key: str, label: str) -> str | None:
        value = record.get(key)
        if value is not None and not isinstance(value, str):
            raise PyanaplanValidationError(f"{label} response contains an invalid {key}")
        return value

    @staticmethod
    def _optional_bool(record: Mapping[str, Any], key: str, label: str) -> bool | None:
        value = record.get(key)
        if value is not None and not isinstance(value, bool):
            raise PyanaplanValidationError(f"{label} response contains an invalid {key}")
        return value

    @staticmethod
    def _optional_int(record: Mapping[str, Any], key: str, label: str) -> int | None:
        value = record.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise PyanaplanValidationError(f"{label} response contains an invalid {key}")
        return value

    def _make_current_period(
        self,
        record: Mapping[str, Any],
        workspace_id: str,
        model_id: str,
        *,
        raw: Mapping[str, Any],
    ) -> Any:
        from ..models.calendar import CurrentPeriod

        return CurrentPeriod(
            workspace_id=workspace_id,
            model_id=model_id,
            period_text=self._optional_str(record, "periodText", "Current period"),
            last_day=self._optional_str(record, "lastDay", "Current period"),
            calendar_type=self._optional_str(record, "calendarType", "Current period"),
            _raw=raw,
        )

    def _make_version(
        self,
        record: Mapping[str, Any],
        workspace_id: str,
        model_id: str,
    ) -> Any:
        from ..models.version import Version

        identifier = record.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Version response is missing a valid ID")

        switchover_raw = record.get("switchover")
        switchover_date: str | None = None
        switchover_period: str | None = None
        if switchover_raw is not None:
            if isinstance(switchover_raw, Mapping):
                switchover_date = self._optional_str(switchover_raw, "date", "Version switchover")
                switchover_period = self._optional_str(
                    switchover_raw, "periodText", "Version switchover"
                )
            elif isinstance(switchover_raw, str):
                switchover_date = switchover_raw
            else:
                raise PyanaplanValidationError("Version response contains an invalid switchover")

        return Version(
            id=identifier,
            workspace_id=workspace_id,
            model_id=model_id,
            name=self._optional_str(record, "name", "Version"),
            code=self._optional_str(record, "code", "Version"),
            is_actual=self._optional_bool(record, "isActual", "Version"),
            is_current=self._optional_bool(record, "isCurrent", "Version"),
            switchover_date=switchover_date,
            switchover_period=switchover_period,
            formula=self._optional_str(record, "formula", "Version"),
            notes=self._optional_str(record, "notes", "Version"),
            _service=self,
            _raw=record,
        )

    @staticmethod
    def _extract_workspace_id(record: Mapping[str, Any]) -> str | None:
        for key in ("currentWorkspaceId", "workspaceId", "workspaceID"):
            value = record.get(key)
            if isinstance(value, str) and value:
                return value
        return None

    @staticmethod
    def _validate(workspace_id: str, model_id: str) -> None:
        if not isinstance(workspace_id, str) or not workspace_id.strip():
            raise PyanaplanValidationError("Workspace ID must be a non-empty string")
        if not isinstance(model_id, str) or not model_id.strip():
            raise PyanaplanValidationError("Model identifier must be a non-empty string")

    def _make(self, record: dict[str, Any], workspace_id: str) -> Any:
        from ..models.model import Model
        from .action import ActionService
        from .dimension import DimensionService
        from .export import ExportService
        from .file import FileService
        from .import_ import ImportService
        from .line_item import LineItemService
        from .list import ListService
        from .module import ModuleService
        from .process import ProcessService
        from .view import ViewService

        identifier = record.get("id")
        name = record.get("name")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("Model response is missing a valid ID")
        return Model(
            id=identifier,
            workspace_id=workspace_id,
            name=name if isinstance(name, str) else None,
            _service=self,
            _module_service=ModuleService(self._transport),
            _line_item_service=LineItemService(self._transport),
            _view_service=ViewService(self._transport),
            _list_service=ListService(self._transport),
            _dimension_service=DimensionService(self._transport),
            _process_service=ProcessService(self._transport),
            _import_service=ImportService(self._transport),
            _export_service=ExportService(self._transport),
            _action_service=ActionService(self._transport),
            _file_service=FileService(self._transport),
            _raw=record,
        )
