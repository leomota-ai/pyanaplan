"""Tests for semantic HTTP response error translation."""

import pytest

from pyanaplan.common.exceptions import (
    PyanaplanAPIError,
    PyanaplanAuthenticationError,
    PyanaplanAuthorizationError,
    PyanaplanBadRequestError,
    PyanaplanConflictError,
    PyanaplanNotFoundError,
    PyanaplanRateLimitError,
    PyanaplanServerError,
)
from pyanaplan.transport.response import HttpResponse


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (400, PyanaplanBadRequestError),
        (401, PyanaplanAuthenticationError),
        (403, PyanaplanAuthorizationError),
        (404, PyanaplanNotFoundError),
        (409, PyanaplanConflictError),
        (429, PyanaplanRateLimitError),
        (500, PyanaplanServerError),
        (418, PyanaplanAPIError),
    ],
)
def test_http_status_maps_to_public_exception(status, error):
    response = HttpResponse(status, {}, b'{"message":"failure"}', "https://api.example/2/0")
    with pytest.raises(error) as raised:
        response.raise_for_status()
    assert raised.value.status_code == status
    assert "failure" in str(raised.value)


def test_rate_limit_retains_retry_after_and_request_id():
    response = HttpResponse(
        429,
        {"Retry-After": "12", "X-Request-Id": "req-123"},
        b"not json",
        "https://api.example/2/0",
    )
    with pytest.raises(PyanaplanRateLimitError) as raised:
        response.raise_for_status()
    assert raised.value.retry_after == 12
    assert raised.value.request_id == "req-123"


def test_http_error_message_redacts_token_fields():
    response = HttpResponse(
        400, {}, b'{"message":"invalid","access_token":"top-secret"}', "https://api.example"
    )
    with pytest.raises(PyanaplanBadRequestError) as raised:
        response.raise_for_status()
    assert "top-secret" not in str(raised.value)