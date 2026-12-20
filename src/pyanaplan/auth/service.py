"""Authentication workflows for the Anaplan Authentication Service."""

from __future__ import annotations

import base64
import struct
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from ..common.config import ClientConfig
from ..common.exceptions import (
    PyanaplanAuthenticationFailedError,
    PyanaplanTransportError,
    PyanaplanTokenRefreshError,
    PyanaplanValidationError,
)
from ..transport.protocols import HttpTransport


@dataclass(frozen=True, slots=True)
class AuthenticationState:
    """Private in-memory token state; secrets are excluded from repr."""

    token: str = field(repr=False)
    expires_at: float | None = None
    refresh_token: str | None = field(default=None, repr=False)
    scheme: str = "AnaplanAuthToken"

    @property
    def expires_soon(self) -> bool:
        return self.expires_at is not None and self.expires_at <= time.time() + 60


class AnaplanAuthProvider:
    """Provide Anaplan token authorization headers to the HTTP transport."""

    def __init__(self, service: AuthenticationService) -> None:
        self._service = service

    def get_auth_headers(self) -> Mapping[str, str]:
        state = self._service._current_state()
        return {"Authorization": f"{state.scheme} {state.token}"}


class AuthenticationService:
    """Acquire, refresh, validate, and revoke Anaplan authentication state."""

    def __init__(self, config: ClientConfig, transport: HttpTransport) -> None:
        self._config = config
        self._transport = transport
        self._state: AuthenticationState | None = None
        self._lock = threading.RLock()

    @property
    def auth_provider(self) -> AnaplanAuthProvider:
        return AnaplanAuthProvider(self)

    def login(self) -> None:
        """Authenticate using the explicitly selected configured method."""
        if self._config.auth_method == "ca":
            state = self._login_ca()
        elif self._config.auth_method == "oauth":
            state = self._login_oauth()
        elif self._config.auth_method == "basic":
            raise PyanaplanValidationError(
                "Basic authentication is interactive-only; use Client.from_basic_auth()"
            )
        else:
            raise PyanaplanValidationError("ANAPLAN_AUTH_METHOD must be 'ca' or 'oauth'")
        with self._lock:
            self._state = state

    def login_basic(self, username: str, password: str) -> None:
        """Authenticate once with Basic credentials without retaining username or password."""
        if not isinstance(username, str) or not username.strip() or not isinstance(password, str) or password == "":
            raise PyanaplanValidationError(
                "Username and password are required for Basic authentication"
            )
        encoded = base64.b64encode(
            f"{username.strip()}:{password}".encode("utf-8")
        ).decode("ascii")
        try:
            response = self._transport.request(
                "POST",
                f"{self._config.auth_base_url.rstrip('/')}/token/authenticate",
                headers={
                    "Authorization": f"Basic {encoded}",
                    "_pyanaplan_skip_auth": "1",
                },
                timeout=self._config.timeout,
            )
            state = self._parse_anaplan_token(response)
        except (PyanaplanAuthenticationFailedError, PyanaplanTransportError):
            raise
        except Exception as exc:
            raise PyanaplanAuthenticationFailedError("Basic authentication request failed") from exc
        with self._lock:
            self._state = state

    def _login_ca(self) -> AuthenticationState:
        try:
            cert = Path(self._config.ca_certificate or "").read_bytes()
            key = Path(self._config.ca_private_key or "").read_bytes()
            # Authentication API v2 prefixes eight timestamp bytes to >=100
            # cryptographically random bytes before encoding and signing.
            import secrets

            payload = struct.pack(">Q", int(time.time() * 1000)) + secrets.token_bytes(100)
            encoded_data = base64.b64encode(payload)
            signature = self._sign_ca_payload(key, payload)
        except PyanaplanValidationError:
            raise
        except Exception as exc:
            raise PyanaplanAuthenticationFailedError(
                "CA authentication material could not be loaded or used"
            ) from exc
        headers = {
            "Authorization": "CACertificate " + base64.b64encode(cert).decode("ascii"),
            "Content-Type": "application/json",
        }
        try:
            response = self._transport.request(
                "POST", f"{self._config.auth_base_url.rstrip('/')}/token/authenticate",
                headers={**headers, "_pyanaplan_skip_auth": "1"},
                json={"encodedDataFormat": "v2",
                      "encodedData": encoded_data.decode("ascii"),
                      "encodedSignedData": base64.b64encode(signature).decode("ascii")},
                timeout=self._config.timeout,
            )
            return self._parse_anaplan_token(response)
        except PyanaplanAuthenticationFailedError:
            raise
        except PyanaplanTransportError:
            raise
        except Exception as exc:
            raise PyanaplanAuthenticationFailedError("CA authentication request failed") from exc

    @staticmethod
    def _sign_ca_payload(private_key: bytes, payload: bytes) -> bytes:
        try:
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import padding, rsa
        except ImportError as exc:
            raise PyanaplanValidationError(
                "CA authentication requires the 'cryptography' package"
            ) from exc
        key = serialization.load_pem_private_key(private_key, password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise PyanaplanValidationError("CA authentication requires an RSA private key")
        return key.sign(payload, padding.PKCS1v15(), hashes.SHA512())

    def _login_oauth(self, refresh_token: str | None = None) -> AuthenticationState:
        body = {
            "grant_type": "refresh_token",
            "client_id": self._config.oauth_client_id,
            "client_secret": self._config.oauth_client_secret,
            "refresh_token": refresh_token or self._config.oauth_refresh_token,
        }
        try:
            response = self._transport.request(
                "POST", f"{self._config.oauth_base_url.rstrip('/')}/oauth/token",
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "_pyanaplan_skip_auth": "1",
                },
                data=body,
                timeout=self._config.timeout,
            )
            if response.status_code < 200 or response.status_code >= 300:
                raise ValueError("OAuth token endpoint returned an unsuccessful status")
            payload = response.json()
            token = payload.get("access_token") if isinstance(payload, dict) else None
            if not isinstance(token, str) or not token:
                raise ValueError("OAuth response is missing access_token")
            expires = payload.get("expires_in")
            expiry = time.time() + float(expires) if expires is not None else None
            rotated = payload.get("refresh_token") or refresh_token or self._config.oauth_refresh_token
            return AuthenticationState(
                token=token,
                expires_at=expiry,
                refresh_token=rotated,
                scheme="Bearer",
            )
        except PyanaplanTransportError:
            raise
        except Exception as exc:
            raise PyanaplanAuthenticationFailedError("OAuth authentication failed") from exc

    @staticmethod
    def _parse_anaplan_token(response: Any) -> AuthenticationState:
        if response.status_code < 200 or response.status_code >= 300:
            raise PyanaplanAuthenticationFailedError("Anaplan authentication was rejected")
        try:
            data = response.json()
            info = data["tokenInfo"]
            token = info["tokenValue"]
            expiry = float(info["expiresAt"]) / 1000
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise PyanaplanAuthenticationFailedError(
                "Anaplan authentication response was invalid"
            ) from exc
        if not isinstance(token, str) or not token:
            raise PyanaplanAuthenticationFailedError("Anaplan authentication response was invalid")
        return AuthenticationState(token=token, expires_at=expiry)

    def refresh_token(self) -> None:
        """Refresh the Anaplan authentication token or OAuth access token."""
        with self._lock:
            current = self._state
            if current is None:
                raise PyanaplanTokenRefreshError("Cannot refresh before authentication")
            try:
                if self._config.auth_method == "oauth":
                    self._state = self._login_oauth(current.refresh_token)
                    return
                response = self._transport.request(
                    "POST", f"{self._config.auth_base_url.rstrip('/')}/token/refresh",
                    headers={"Authorization": f"AnaplanAuthToken {current.token}",
                             "_pyanaplan_skip_auth": "1"},
                    timeout=self._config.timeout,
                )
                self._state = self._parse_anaplan_token(response)
            except Exception as exc:
                if isinstance(exc, PyanaplanTokenRefreshError):
                    raise
                raise PyanaplanTokenRefreshError("Authentication token refresh failed") from exc

    def _current_state(self) -> AuthenticationState:
        with self._lock:
            if self._state is None:
                raise PyanaplanAuthenticationFailedError("Client is not authenticated")
            if self._state.expires_soon:
                self.refresh_token()
            if self._state is None:
                raise PyanaplanAuthenticationFailedError("Client is not authenticated")
            if self._state.expires_soon:
                raise PyanaplanTokenRefreshError("Refreshed authentication token is already expired or expiring")
            return self._state

    def is_authenticated(self) -> bool:
        return self._state is not None

    def validate_connection(self) -> bool:
        state = self._current_state()
        validation_url = (
            f"{self._config.base_url.rstrip('/')}/2/0/users/me"
            if self._config.auth_method == "oauth"
            else f"{self._config.auth_base_url.rstrip('/')}/token/validate"
        )
        response = self._transport.request(
            "GET",
            validation_url,
            headers={
                "Authorization": f"{state.scheme} {state.token}",
                "_pyanaplan_skip_auth": "1",
            },
            timeout=self._config.timeout,
        )
        if response.status_code == 401:
            return False
        if response.status_code < 200 or response.status_code >= 300:
            raise PyanaplanAuthenticationFailedError("Authentication validation failed")
        return True

    def logout(self) -> None:
        """Revoke the active Anaplan token and always clear local state."""
        with self._lock:
            state = self._state
            try:
                if state is not None and self._config.auth_method in {"ca", "basic"}:
                    response = self._transport.request(
                        "POST", f"{self._config.auth_base_url.rstrip('/')}/token/logout",
                        headers={"Authorization": f"AnaplanAuthToken {state.token}",
                                 "_pyanaplan_skip_auth": "1"},
                        timeout=self._config.timeout,
                    )
                    if response.status_code not in (200, 202, 204):
                        raise PyanaplanAuthenticationFailedError("Remote logout failed")
            finally:
                self._state = None
