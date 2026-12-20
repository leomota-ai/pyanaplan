"""User API service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from ..common.exceptions import PyanaplanValidationError
from ._base import ServiceBase


class UserService(ServiceBase):
    """Retrieve authenticated and individual Anaplan user metadata through Integration API v2.0."""

    def me(self) -> Any:
        """Retrieve metadata for the currently authenticated user."""
        payload = self._get_json("/users/me")
        return self._make(self._unwrap_user(payload))

    def get(self, user_id: str) -> Any:
        """Retrieve metadata for a specific user by ID."""
        self._validate_non_empty(user_id, "User")
        payload = self._get_json(f"/users/{quote(user_id, safe='')}")
        return self._make(self._unwrap_user(payload))

    @staticmethod
    def _unwrap_user(payload: Any) -> Mapping[str, Any]:
        if isinstance(payload, Mapping) and isinstance(payload.get("user"), Mapping):
            return payload["user"]
        if isinstance(payload, Mapping) and "id" in payload:
            return payload
        raise PyanaplanValidationError("Anaplan user response has an unexpected shape")

    @staticmethod
    def _optional_str(record: Mapping[str, Any], key: str) -> str | None:
        value = record.get(key)
        if value is not None and not isinstance(value, str):
            raise PyanaplanValidationError(f"User response contains an invalid {key}")
        return value

    @staticmethod
    def _optional_bool(record: Mapping[str, Any], key: str) -> bool | None:
        value = record.get(key)
        if value is not None and not isinstance(value, bool):
            raise PyanaplanValidationError(f"User response contains an invalid {key}")
        return value

    def _make(self, record: Mapping[str, Any]) -> Any:
        from ..models.user import User

        identifier = record.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise PyanaplanValidationError("User response is missing a valid ID")
        return User(
            id=identifier,
            email=self._optional_str(record, "email"),
            first_name=self._optional_str(record, "firstName"),
            last_name=self._optional_str(record, "lastName"),
            active=self._optional_bool(record, "active"),
            email_opt_in=self._optional_bool(record, "emailOptIn"),
            customer_id=self._optional_str(record, "customerId"),
            last_login_date=self._optional_str(record, "lastLoginDate"),
            _raw=record,
        )
