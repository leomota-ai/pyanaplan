"""Python SDK for Anaplan APIs."""

from importlib.metadata import PackageNotFoundError, version as _package_version

from .client import Client
from .models import (
    Action,
    CurrentPeriod,
    Dimension,
    Export,
    File,
    Import,
    LineItem,
    List,
    Model,
    ModelCalendar,
    Module,
    Process,
    Task,
    TaskStatus,
    User,
    Version,
    View,
    ViewReadRequest,
    Workspace,
)
from .common.exceptions import (
    PyanaplanAPIError,
    PyanaplanAuthenticationError,
    PyanaplanAuthenticationFailedError,
    PyanaplanAuthorizationError,
    PyanaplanBadRequestError,
    PyanaplanConflictError,
    PyanaplanConnectionError,
    PyanaplanDownloadError,
    PyanaplanError,
    PyanaplanNotFoundError,
    PyanaplanRateLimitError,
    PyanaplanRequestTimeoutError,
    PyanaplanSSLError,
    PyanaplanServerError,
    PyanaplanTaskCancellationError,
    PyanaplanTaskError,
    PyanaplanTaskFailedError,
    PyanaplanTaskTimeoutError,
    PyanaplanTimeoutError,
    PyanaplanTokenRefreshError,
    PyanaplanTransportError,
    PyanaplanUploadError,
    PyanaplanValidationError,
)

try:
    __version__ = _package_version("pyanaplan") or "0.1.0"
except PackageNotFoundError:
    __version__ = "0.1.0"

__all__ = [name for name in globals() if name.startswith("Pyanaplan")] + [
    "__version__",
    "Action",
    "Client",
    "CurrentPeriod",
    "Dimension",
    "Export",
    "File",
    "Import",
    "LineItem",
    "List",
    "Model",
    "ModelCalendar",
    "Module",
    "Process",
    "Task",
    "TaskStatus",
    "User",
    "Version",
    "View",
    "ViewReadRequest",
    "Workspace",
]
