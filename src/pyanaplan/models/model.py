"""Model domain object."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping

if TYPE_CHECKING:
    from ..services.action import ActionService
    from ..services.dimension import DimensionService
    from ..services.export import ExportService
    from ..services.file import FileService
    from ..services.import_ import ImportService
    from ..services.line_item import LineItemService
    from ..services.list import ListService
    from ..services.model import ModelService
    from ..services.module import ModuleService
    from ..services.process import ProcessService
    from ..services.view import ViewService


@dataclass(frozen=True, slots=True)
class Model:
    """Handle for an Anaplan model within a workspace."""

    id: str
    workspace_id: str
    name: str | None = None
    _service: ModelService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _module_service: ModuleService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _line_item_service: LineItemService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _view_service: ViewService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _list_service: ListService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _dimension_service: DimensionService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _process_service: ProcessService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _import_service: ImportService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _export_service: ExportService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _action_service: ActionService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _file_service: FileService = field(repr=False, compare=False, default=None)  # type: ignore[name-defined,assignment]
    _raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """Return a copy of the model metadata."""
        return dict(self._raw)

    def modules(self) -> list[Any]:
        """List modules belonging to this model."""
        return self._module_service.list(self.workspace_id, self.id, model=self)

    def module(self, name_or_id: str) -> Any:
        """Resolve a module by ID or name within this model."""
        return self._module_service.resolve(self.workspace_id, self.id, name_or_id, model=self)

    def views(self, *, include_subsidiary_views: bool = False) -> list[Any]:
        """List views belonging to this model."""
        return self._view_service.list_for_model(
            self.workspace_id, self.id, include_subsidiary_views=include_subsidiary_views
        )

    def view(self, name_or_id: str, *, include_subsidiary_views: bool = False) -> Any:
        """Resolve a view by ID or name within this model."""
        return self._view_service.resolve_for_model(
            self.workspace_id,
            self.id,
            name_or_id,
            include_subsidiary_views=include_subsidiary_views,
        )

    def lists(self) -> list[Any]:
        """List lists belonging to this model."""
        return self._list_service.list(self.workspace_id, self.id)

    def list(self, name_or_id: str) -> Any:
        """Resolve a list by ID or name within this model."""
        return self._list_service.resolve(self.workspace_id, self.id, name_or_id)

    def dimension(self, dimension_id: str) -> Any:
        """Return a lazy Dimension handle within this model."""
        return self._dimension_service.handle(self.workspace_id, self.id, dimension_id)

    def processes(self) -> list[Any]:
        """List processes belonging to this model."""
        return self._process_service.list(self.workspace_id, self.id)

    def process(self, name_or_id: str) -> Any:
        """Resolve a process by ID or name within this model."""
        return self._process_service.resolve(self.workspace_id, self.id, name_or_id)

    def imports(self) -> list[Any]:
        """List imports belonging to this model."""
        return self._import_service.list(self.workspace_id, self.id)

    def import_(self, name_or_id: str) -> Any:
        """Resolve an import by ID or name within this model."""
        return self._import_service.resolve(self.workspace_id, self.id, name_or_id)

    def exports(self) -> list[Any]:
        """List exports belonging to this model."""
        return self._export_service.list(self.workspace_id, self.id)

    def export(self, name_or_id: str) -> Any:
        """Resolve an export by ID or name within this model."""
        return self._export_service.resolve(self.workspace_id, self.id, name_or_id)

    def actions(self) -> list[Any]:
        """List actions belonging to this model."""
        return self._action_service.list(self.workspace_id, self.id)

    def action(self, name_or_id: str) -> Any:
        """Resolve an action by ID or name within this model."""
        return self._action_service.resolve(self.workspace_id, self.id, name_or_id)

    def files(self) -> list[Any]:
        """List files belonging to this model."""
        return self._file_service.list(self.workspace_id, self.id)

    def file(self, name_or_id: str) -> Any:
        """Resolve a file by ID or name within this model."""
        return self._file_service.resolve(self.workspace_id, self.id, name_or_id)

    def line_items(self, *, include_all: bool = False) -> list[Any]:
        """List all line items belonging to this model."""
        return self._line_item_service.list_for_model(
            self.workspace_id, self.id, include_all=include_all
        )

    def line_item(self, name_or_id: str, *, include_all: bool = False) -> Any:
        """Resolve a line item by ID or name within this model."""
        return self._line_item_service.resolve_for_model(
            self.workspace_id, self.id, name_or_id, include_all=include_all
        )

    def versions(self) -> list[Any]:
        """List versions belonging to this model."""
        return self._service.list_versions(self.workspace_id, self.id)

    def version(self, name_or_id: str) -> Any:
        """Resolve a version by ID or name within this model."""
        return self._service.resolve_version(self.workspace_id, self.id, name_or_id)

    def current_period(self) -> Any:
        """Retrieve the current period configuration for this model."""
        return self._service.get_current_period(self.workspace_id, self.id)

    def calendar(self) -> Any:
        """Retrieve the model calendar and fiscal year configuration for this model."""
        return self._service.get_model_calendar(self.workspace_id, self.id)

    def set_version_switchover(self, version_id: str, date: str = "") -> Any:
        """Set or clear the switchover date for a version within this model."""
        return self._service.set_version_switchover(
            self.workspace_id, self.id, version_id, date
        )

    def set_current_period(self, date: str = "") -> Any:
        """Set or clear the current period for this model."""
        return self._service.set_current_period(self.workspace_id, self.id, date)

    def set_fiscal_year(self, year: str) -> Any:
        """Update the current fiscal year for this model."""
        return self._service.set_fiscal_year(self.workspace_id, self.id, year)
