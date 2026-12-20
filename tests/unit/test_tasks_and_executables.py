"""Focused contract and unit tests for Task, Process, Import, Export, and Action."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pyanaplan import Client, PyanaplanAuthorizationError, Task, TaskStatus
from pyanaplan.common.exceptions import (
    PyanaplanNotFoundError,
    PyanaplanTaskCancellationError,
    PyanaplanTaskFailedError,
    PyanaplanTaskTimeoutError,
    PyanaplanValidationError,
)
from pyanaplan.services import (
    ActionService,
    ExportService,
    ImportService,
    ProcessService,
    TaskService,
)
from pyanaplan.transport.response import HttpResponse


def response(payload: object, *, status_code: int = 200) -> HttpResponse:
    return HttpResponse(
        status_code,
        {"Content-Type": "application/json"},
        json.dumps(payload).encode(),
        "https://api.example",
    )


def test_process_import_export_action_discovery_and_execution() -> None:
    # Provenance: Official Anaplan Integration API v2.0 docs verified 2026-11-26.
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        # Process resolve (get -> 200) + run -> task
        response({"id": "proc-1", "name": "Load All", "processMetadata": []}),
        response({"task": {"taskId": "t-proc", "taskState": "NOT_STARTED"}}),
        # Import resolve (get -> 404 -> list) + run -> task
        response({"message": "not found"}, status_code=404),
        response({"imports": [{"id": "imp-1", "name": "Load Sales"}]}),
        response({"task": {"taskId": "t-imp", "taskState": "NOT_STARTED"}}),
        # Export resolve (get -> 200) + tasks list
        response({"export": {"id": "exp-1", "name": "Export P&L"}}),
        response({"tasks": [{"taskId": "t-exp-1", "taskState": "COMPLETE", "result": {"successful": True}}]}),
        # Action resolve (list) + run + tasks list (verifies /actions/{actionId}/tasks)
        response({"actions": [{"id": "act-1", "name": "Delete Old"}]}),
        response({"task": {"taskId": "t-act", "taskState": "NOT_STARTED"}}),
        response({"tasks": [{"taskId": "t-act", "taskState": "IN_PROGRESS"}]}),
    ]

    model = Client(transport=transport).model("w-1", "m-1")
    proc_task = model.process("proc-1").run()
    imp_task = model.import_("Load Sales").run(locale_name="en_GB")
    exp_tasks = model.export("exp-1").tasks()
    action = model.action("Delete Old")
    act_task = action.run()
    act_tasks = action.tasks()

    assert (proc_task.id, proc_task.owner_type, proc_task.owner_id, proc_task.status) == (
        "t-proc",
        "processes",
        "proc-1",
        TaskStatus.PENDING,
    )
    assert (imp_task.id, imp_task.owner_type, imp_task.owner_id) == ("t-imp", "imports", "imp-1")
    assert len(exp_tasks) == 1 and exp_tasks[0].status is TaskStatus.COMPLETED
    assert (act_task.id, act_task.owner_type, act_task.owner_id) == ("t-act", "actions", "act-1")
    assert len(act_tasks) == 1 and act_tasks[0].status is TaskStatus.RUNNING

    calls = transport.request.call_args_list
    assert calls[1].args[:2] == ("GET", "/2/0/models/m-1/processes/proc-1")
    assert calls[2].args[:2] == ("POST", "/2/0/workspaces/w-1/models/m-1/processes/proc-1/tasks")
    assert calls[2].kwargs["json"] == {"localeName": "en_US"}
    assert calls[5].args[:2] == ("POST", "/2/0/workspaces/w-1/models/m-1/imports/imp-1/tasks")
    assert calls[5].kwargs["json"] == {"localeName": "en_GB"}
    assert calls[7].args[:2] == ("GET", "/2/0/workspaces/w-1/models/m-1/exports/exp-1/tasks")
    assert calls[9].args[:2] == ("POST", "/2/0/workspaces/w-1/models/m-1/actions/act-1/tasks")
    assert calls[10].args[:2] == ("GET", "/2/0/workspaces/w-1/models/m-1/actions/act-1/tasks")


def test_task_wait_polls_until_completed_with_deterministic_clock() -> None:
    now = 0.0
    sleeps: list[float] = []

    def clock() -> float:
        return now

    def sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    transport = MagicMock()
    transport.request.side_effect = [
        response({"task": {"taskId": "t-1", "taskState": "NOT_STARTED"}}),
        response({"task": {"taskId": "t-1", "taskState": "IN_PROGRESS", "progress": 0.5}}),
        response(
            {
                "task": {
                    "taskId": "t-1",
                    "taskState": "COMPLETE",
                    "progress": 1.0,
                    "currentStep": "Complete.",
                    "result": {"successful": True},
                }
            }
        ),
    ]
    service = TaskService(transport, clock=clock, sleep=sleep)
    task = service.start("w-1", "m-1", "processes", "proc-1")

    finished = task.wait(timeout=10.0, poll_interval=2.0)

    assert finished is task
    assert task.is_finished is True
    assert task.status is TaskStatus.COMPLETED
    assert task.progress == 1.0
    assert task.result == {"successful": True}
    assert sleeps == [2.0, 2.0]


def test_task_wait_raises_on_failed_result_and_preserves_error_context() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"task": {"taskId": "t-1", "taskState": "NOT_STARTED"}}),
        response(
            {
                "task": {
                    "taskId": "t-1",
                    "taskState": "COMPLETE",
                    "currentStep": "Failed.",
                    "result": {
                        "successful": False,
                        "details": [{"localMessageText": "Invalid row 12"}],
                    },
                }
            }
        ),
    ]
    service = TaskService(transport, clock=lambda: 0.0, sleep=lambda _: None)
    task = service.start("w-1", "m-1", "imports", "imp-1")

    with pytest.raises(PyanaplanTaskFailedError, match="Invalid row 12"):
        task.wait(poll_interval=0)

    assert task.status is TaskStatus.FAILED
    assert task.error == "Invalid row 12"
    assert task.is_finished is True


def test_task_wait_raises_on_cancellation() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"task": {"taskId": "t-1", "taskState": "CANCELLING"}}),
        response({"task": {"taskId": "t-1", "taskState": "CANCELLED"}}),
    ]
    service = TaskService(transport, clock=lambda: 0.0, sleep=lambda _: None)
    task = service.start("w-1", "m-1", "actions", "act-1")
    assert task.status is TaskStatus.RUNNING

    with pytest.raises(PyanaplanTaskCancellationError):
        task.wait(poll_interval=0)

    assert task.status is TaskStatus.CANCELLED


def test_task_handles_unknown_state_and_times_out() -> None:
    now = 0.0

    def clock() -> float:
        return now

    def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds

    transport = MagicMock()
    transport.request.side_effect = [
        response({"task": {"taskId": "t-1", "taskState": "CUSTOM_FUTURE_STATE"}}),
        response({"task": {"taskId": "t-1", "taskState": "CUSTOM_FUTURE_STATE"}}),
    ]
    service = TaskService(transport, clock=clock, sleep=sleep)
    task = service.start("w-1", "m-1", "exports", "exp-1")

    assert task.status is TaskStatus.UNKNOWN
    assert task.raw_state == "CUSTOM_FUTURE_STATE"
    assert task.is_finished is False

    with pytest.raises(PyanaplanTaskTimeoutError, match="timed out"):
        task.wait(timeout=1.5, poll_interval=2.0)


def test_task_refresh_performs_single_get_and_propagates_api_errors() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"task": {"taskId": "t-1", "taskState": "NOT_STARTED"}}),
        response({"task": {"taskId": "t-1", "taskState": "IN_PROGRESS"}}),
        response({"message": "forbidden"}, status_code=403),
    ]
    service = TaskService(transport, clock=lambda: 0.0, sleep=lambda _: None)
    task = service.start("w-1", "m-1", "processes", "proc-1")

    task.refresh()
    assert task.status is TaskStatus.RUNNING
    assert transport.request.call_count == 2

    with pytest.raises(PyanaplanAuthorizationError):
        task.refresh()


def test_executable_run_wait_shortcut_and_validation_errors() -> None:
    transport = MagicMock()
    transport.request.side_effect = [
        response({"model": {"id": "m-1", "currentWorkspaceId": "w-1"}}),
        response({"id": "proc-1", "name": "Load All"}),
        response({"task": {"taskId": "t-1", "taskState": "COMPLETE", "result": {"successful": True}}}),
    ]
    process = Client(transport=transport).model("w-1", "m-1").process("proc-1")
    task = process.run(wait=True, timeout=5.0, poll_interval=0.0)
    assert task.status is TaskStatus.COMPLETED

    service = TaskService(MagicMock())
    with pytest.raises(PyanaplanValidationError):
        service.start("w-1", "m-1", "invalid_owner", "id-1")
    with pytest.raises(PyanaplanValidationError):
        service.start("w-1", "m-1", "processes", "proc-1", locale_name=" ")
    with pytest.raises(PyanaplanValidationError):
        service.wait(task, poll_interval=-1)
    with pytest.raises(PyanaplanValidationError):
        service.wait(task, timeout=True)  # type: ignore[arg-type]

    transport.request.side_effect = [response({"actions": []})]
    with pytest.raises(PyanaplanNotFoundError):
        ActionService(transport).resolve("w-1", "m-1", "Missing")


def test_task_and_executable_types_are_publicly_exported() -> None:
    from pyanaplan import Action, Export, Import, Process

    assert Action.__name__ == "Action"
    assert Export.__name__ == "Export"
    assert Import.__name__ == "Import"
    assert Process.__name__ == "Process"
    assert Task.__name__ == "Task"
    assert TaskStatus.COMPLETED.value == "COMPLETED"
    assert ProcessService.__name__ == "ProcessService"
    assert ImportService.__name__ == "ImportService"
    assert ExportService.__name__ == "ExportService"
    assert ActionService.__name__ == "ActionService"
    assert TaskService.__name__ == "TaskService"
