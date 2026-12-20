"""Public Client facade and resource lifecycle."""

from __future__ import annotations

import builtins
import getpass
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Mapping

from .common.config import ClientConfig
from .common.exceptions import PyanaplanValidationError
from .auth.service import AuthenticationService
from .services.workspace import WorkspaceService
from .services.model import ModelService
from .services.user import UserService
from .transport.http import RequestsHttpTransport
from .transport.protocols import HttpTransport


BASIC_AUTH_WARNING = (
    "WARNING: Basic authentication is interactive-only. No credentials will be saved "
    "to disk or configuration files. Basic authentication is not recommended for "
    "automation or production workloads; use OAuth 2.0 or Certificate Authority (CA) "
    "authentication instead."
)


class Client:
    """Own the shared configuration and HTTP transport for an SDK session.

        Authentication is composed by the authentication layer. Direct
        construction remains unauthenticated until :meth:`login` is called.
    """

    def __init__(
        self,
        config: ClientConfig | None = None,
        *,
        transport: HttpTransport | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self._config = config or ClientConfig()
        self._transport = (
            transport
            if transport is not None
            else RequestsHttpTransport(
                base_url=self._config.base_url,
                headers=headers,
                timeout=self._config.timeout,
                max_retries=self._config.max_retries,
                verify=self._config.verify,
            )
        )
        self._owns_transport = transport is None
        self._closed = False
        self._auth = AuthenticationService(self._config, self._transport)
        self._workspaces_service = WorkspaceService(self._transport)
        self._models_service = ModelService(self._transport)
        self._users_service = UserService(self._transport)
        if hasattr(self._transport, "set_auth_provider"):
            self._transport.set_auth_provider(self._auth.auth_provider)

    @classmethod
    def from_environment(cls) -> Client:
        """Load environment configuration and authenticate immediately."""
        return cls._from_authenticated_config(ClientConfig.from_environment())

    @classmethod
    def from_env_file(
        cls,
        path: str | Path = ".env",
        *,
        override_environ: bool = False,
    ) -> Client:
        """Load configuration from a .env file and authenticate immediately."""
        config = ClientConfig.from_env_file(path, override_environ=override_environ)
        return cls._from_authenticated_config(config)

    @classmethod
    def from_basic_auth(
        cls,
        *,
        base_url: str = "https://api.anaplan.com",
        auth_base_url: str = "https://auth.anaplan.com",
        timeout: float | tuple[float, float] = 30.0,
        max_retries: int = 3,
        verify: bool | str = True,
        input_fn: Callable[[str], str] | None = None,
        secret_fn: Callable[[str], str] | None = None,
        output_fn: Callable[[str], None] | None = None,
    ) -> Client:
        """Interactively prompt for Basic credentials without saving them and authenticate."""
        config = ClientConfig(
            base_url=base_url,
            auth_base_url=auth_base_url,
            auth_method="basic",
            timeout=timeout,
            max_retries=max_retries,
            verify=verify,
        )
        resolved_input = builtins.input if input_fn is None else input_fn
        resolved_secret = getpass.getpass if secret_fn is None else secret_fn
        resolved_output = (
            (lambda message: builtins.print(message, flush=True))
            if output_fn is None
            else output_fn
        )

        resolved_output(BASIC_AUTH_WARNING)

        if input_fn is None and sys.stdin is None:
            raise PyanaplanValidationError(
                "Interactive input is unavailable (EOF on stdin); run in an interactive "
                "terminal or notebook, or configure 'oauth'/'ca' via environment/.env"
            )

        try:
            username = resolved_input("Anaplan username (email): ").strip()
            password = resolved_secret("Anaplan password: ")
        except EOFError as exc:
            raise PyanaplanValidationError(
                "Interactive input is unavailable (EOF on stdin); run in an interactive "
                "terminal or notebook, or configure 'oauth'/'ca' via environment/.env"
            ) from exc
        except RuntimeError as exc:
            if sys.stdin is None or "stdin" in str(exc).lower():
                raise PyanaplanValidationError(
                    "Interactive input is unavailable (EOF on stdin); run in an interactive "
                    "terminal or notebook, or configure 'oauth'/'ca' via environment/.env"
                ) from exc
            raise

        if not username or not password:
            raise PyanaplanValidationError(
                "Username and password are required for Basic authentication"
            )
        client = cls(config)
        try:
            client._auth.login_basic(username, password)
        except Exception:
            client.close()
            raise
        return client

    @classmethod
    def _from_authenticated_config(cls, config: ClientConfig) -> Client:
        if config.auth_method not in {"ca", "oauth"}:
            raise PyanaplanValidationError("ANAPLAN_AUTH_METHOD must be configured as 'ca' or 'oauth'")
        client = cls(config)
        try:
            client.login()
        except Exception:
            client.close()
            raise
        return client

    def login(self) -> None:
        """Authenticate this Client using its configured method."""
        self._auth.login()

    def refresh_token(self) -> None:
        """Refresh this Client's in-memory authentication state."""
        self._auth.refresh_token()

    def is_authenticated(self) -> bool:
        """Return whether the Client currently has authentication state."""
        return self._auth.is_authenticated()

    def validate_connection(self) -> bool:
        """Validate the current Anaplan authentication token remotely."""
        return self._auth.validate_connection()

    def logout(self) -> None:
        """Log out remotely when supported and clear local authentication."""
        self._auth.logout()

    def user(self, user_id: str | None = None) -> object:
        """Retrieve the current authenticated user, or a specific user by ID."""
        if user_id is None:
            return self._users_service.me()
        return self._users_service.get(user_id)

    def workspaces(self) -> list[object]:
        """List accessible Anaplan workspaces."""
        return self._workspaces_service.list()

    def workspace(self, name_or_id: str) -> object:
        """Resolve a workspace by ID or name."""
        return self._workspaces_service.resolve(name_or_id)

    def models(self, workspace_id: str | None = None) -> list[object]:
        """List accessible Anaplan models, optionally within a workspace."""
        return self._models_service.list(workspace_id)

    def model(self, workspace_id: str, name_or_id: str) -> object:
        """Resolve a model by ID or name within a workspace."""
        return self._models_service.resolve(workspace_id, name_or_id)

    def close(self) -> None:
        """Close owned transport resources once."""
        if not self._closed:
            self._closed = True
            if self._owns_transport:
                self._transport.close()

    def __enter__(self) -> Client:
        if self._closed:
            raise RuntimeError("Client is closed")
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self.close()
