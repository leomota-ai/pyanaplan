"""Opt-in integration test fixtures for pyanaplan."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from pyanaplan import Client

_OPT_IN_VALUES = {"1", "true", "yes"}


def _is_opted_in() -> bool:
    return os.getenv("ANAPLAN_RUN_INTEGRATION", "").strip().lower() in _OPT_IN_VALUES


@pytest.fixture(scope="session")
def integration_client() -> Iterator[Client]:
    """Yield an authenticated Client only when integration tests are explicitly enabled."""
    if not _is_opted_in():
        pytest.skip(
            "Integration tests are opt-in; set ANAPLAN_RUN_INTEGRATION=1 and "
            "ANAPLAN_AUTH_METHOD ('ca' or 'oauth') to run."
        )

    env_file = os.getenv("ANAPLAN_INTEGRATION_ENV_FILE", "").strip()
    if env_file:
        with Client.from_env_file(env_file) as client:
            yield client
        return

    auth_method = os.getenv("ANAPLAN_AUTH_METHOD", "").strip().lower()
    if not auth_method:
        pytest.skip(
            "ANAPLAN_AUTH_METHOD ('ca' or 'oauth') or ANAPLAN_INTEGRATION_ENV_FILE "
            "must be set to run integration tests."
        )

    with Client.from_environment() as client:
        yield client
