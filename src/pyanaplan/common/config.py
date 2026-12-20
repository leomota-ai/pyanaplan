"""Validated configuration for pyanaplan clients."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

from .exceptions import PyanaplanValidationError


def _parse_env_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without leaking secret values on error."""
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise PyanaplanValidationError(f"Environment file could not be read: {path}") from exc

    values: dict[str, str] = {}
    for lineno, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise PyanaplanValidationError(
                f"Invalid entry on line {lineno} in environment file: {path}"
            )
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            raise PyanaplanValidationError(
                f"Invalid entry on line {lineno} in environment file: {path}"
            )
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


@dataclass(frozen=True, slots=True)
class ClientConfig:
    """Runtime and authentication configuration for a Client."""

    base_url: str = "https://api.anaplan.com"
    auth_base_url: str = "https://auth.anaplan.com"
    oauth_base_url: str = "https://us1a.app.anaplan.com"
    auth_method: str | None = None
    ca_certificate: str | None = field(default=None, repr=False)
    ca_private_key: str | None = field(default=None, repr=False)
    oauth_refresh_token: str | None = field(default=None, repr=False)
    oauth_client_id: str | None = field(default=None, repr=False)
    oauth_client_secret: str | None = field(default=None, repr=False)
    timeout: float | tuple[float, float] = 30.0
    max_retries: int = 3
    verify: bool | str = True

    def __post_init__(self) -> None:
        for name, value in (("base_url", self.base_url), ("auth_base_url", self.auth_base_url),
                            ("oauth_base_url", self.oauth_base_url)):
            parsed = urlsplit(value) if isinstance(value, str) else None
            if parsed is None or parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise PyanaplanValidationError(f"{name} must be an absolute HTTP or HTTPS URL")
            if parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise PyanaplanValidationError(f"{name} must not contain credentials, query, or fragment")
        if self.auth_method not in (None, "ca", "oauth", "basic"):
            raise PyanaplanValidationError("ANAPLAN_AUTH_METHOD must be 'ca' or 'oauth'")
        if self.auth_method == "ca" and not (self.ca_certificate and self.ca_private_key):
            raise PyanaplanValidationError("CA authentication requires certificate and private-key paths")
        if self.auth_method == "oauth" and not all((self.oauth_refresh_token, self.oauth_client_id, self.oauth_client_secret)):
            raise PyanaplanValidationError(
                "OAuth authentication requires client ID, client secret, and refresh token"
            )
        values = self.timeout if isinstance(self.timeout, tuple) else (self.timeout,)
        if len(values) not in (1, 2) or not all(
            isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value > 0 for value in values
        ):
            raise PyanaplanValidationError("timeout must contain positive finite seconds")
        if isinstance(self.max_retries, bool) or not isinstance(self.max_retries, int) or self.max_retries < 0:
            raise PyanaplanValidationError("max_retries must be a non-negative integer")
        if not isinstance(self.verify, (bool, str)):
            raise PyanaplanValidationError("verify must be a boolean or CA bundle path")

    @classmethod
    def from_environment(cls, environ: Mapping[str, str] | None = None) -> ClientConfig:
        """Load settings from the documented ``ANAPLAN_*`` environment variables."""
        env = os.environ if environ is None else environ
        try:
            timeout = float(env.get("ANAPLAN_TIMEOUT", "30"))
            retries = int(env.get("ANAPLAN_MAX_RETRIES", "3"))
        except (TypeError, ValueError) as exc:
            raise PyanaplanValidationError("ANAPLAN_TIMEOUT or ANAPLAN_MAX_RETRIES is invalid") from exc
        verify_text = env.get("ANAPLAN_VERIFY", "true").strip()
        verify: bool | str
        if verify_text.lower() in {"true", "yes", "1"}:
            verify = True
        elif verify_text.lower() in {"false", "no", "0"}:
            verify = False
        else:
            verify = verify_text
        auth_method = env.get("ANAPLAN_AUTH_METHOD", "").strip().lower() or None
        if auth_method == "basic":
            raise PyanaplanValidationError(
                "Basic authentication is interactive-only and cannot be loaded from "
                "environment or .env files; use Client.from_basic_auth() for manual "
                "testing or configure 'oauth'/'ca' for automation"
            )
        return cls(
            base_url=env.get("ANAPLAN_BASE_URL", "https://api.anaplan.com"),
            auth_base_url=env.get("ANAPLAN_AUTH_BASE_URL", "https://auth.anaplan.com"),
            oauth_base_url=env.get("ANAPLAN_OAUTH_BASE_URL", "https://us1a.app.anaplan.com"),
            auth_method=auth_method,
            ca_certificate=env.get("ANAPLAN_CA_CERTIFICATE") or None,
            ca_private_key=env.get("ANAPLAN_CA_PRIVATE_KEY") or None,
            oauth_refresh_token=env.get("ANAPLAN_OAUTH_REFRESH_TOKEN") or None,
            oauth_client_id=env.get("ANAPLAN_OAUTH_CLIENT_ID") or None,
            oauth_client_secret=env.get("ANAPLAN_OAUTH_CLIENT_SECRET") or None,
            timeout=timeout,
            max_retries=retries,
            verify=verify,
        )

    @classmethod
    def from_env_file(
        cls,
        path: str | Path = ".env",
        *,
        environ: Mapping[str, str] | None = None,
        override_environ: bool = False,
    ) -> ClientConfig:
        """Load settings from a local .env file merged with process environment."""
        file_values = _parse_env_file(Path(path))
        base_env = os.environ if environ is None else environ
        merged = (
            {**base_env, **file_values}
            if override_environ
            else {**file_values, **base_env}
        )
        return cls.from_environment(merged)
