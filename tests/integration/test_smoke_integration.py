"""Read-only, non-destructive integration smoke tests against a live Anaplan tenant."""

from __future__ import annotations

import os

import pytest

from pyanaplan import Client

pytestmark = pytest.mark.integration


def test_integration_validate_connection_and_current_user(
    integration_client: Client,
) -> None:
    """Verify remote token validation and current user metadata retrieval."""
    assert integration_client.validate_connection() is True
    me = integration_client.user()
    assert isinstance(me.id, str) and bool(me.id)


def test_integration_list_workspaces(integration_client: Client) -> None:
    """Verify workspace discovery returns a list of Workspace objects."""
    workspaces = integration_client.workspaces()
    assert isinstance(workspaces, list)


def test_integration_workspace_model_metadata_discovery(
    integration_client: Client,
) -> None:
    """Verify read-only model metadata discovery when target workspace/model are configured."""
    workspace_name_or_id = os.getenv("ANAPLAN_TEST_WORKSPACE", "").strip()
    model_name_or_id = os.getenv("ANAPLAN_TEST_MODEL", "").strip()
    if not workspace_name_or_id or not model_name_or_id:
        pytest.skip(
            "Set ANAPLAN_TEST_WORKSPACE and ANAPLAN_TEST_MODEL to run model metadata discovery."
        )

    workspace = integration_client.workspace(workspace_name_or_id)
    model = workspace.model(model_name_or_id)
    assert isinstance(model.modules(), list)
    assert isinstance(model.lists(), list)
    assert isinstance(model.versions(), list)
    assert model.calendar() is not None
