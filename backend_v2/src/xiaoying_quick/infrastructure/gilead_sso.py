"""Gilead China SSO redirect adapter.

The gateway authenticates the user and redirects back to the configured
homepage with ``nameid``, ``timestamp`` and ``code`` query parameters.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.modules.identity.contracts import (
    AuthenticatedPrincipal,
    AuthType,
    Role,
)


@dataclass(frozen=True)
class GileadSso:
    app_id: str
    auth_url: str
    redirect_uri: str

    @classmethod
    def from_settings(cls, settings: Settings) -> GileadSso | None:
        app_id = settings.sso_app_id.strip()
        auth_url = settings.sso_auth_url.strip().rstrip("/")
        redirect_uri = settings.sso_redirect_uri.strip()
        if not app_id or not auth_url or not redirect_uri:
            return None
        try:
            auth = urlsplit(auth_url)
            callback = urlsplit(redirect_uri)
        except ValueError:
            return None
        if auth.scheme not in {"http", "https"} or not auth.netloc:
            return None
        if callback.scheme not in {"http", "https"} or not callback.netloc:
            return None
        return cls(app_id=app_id, auth_url=auth_url, redirect_uri=redirect_uri)

    @property
    def origin(self) -> str:
        parts = urlsplit(self.redirect_uri)
        return f"{parts.scheme}://{parts.netloc}"

    def authorization_url(self) -> str:
        return f"{self.auth_url}?{urlencode({'redirect': self.redirect_uri, 'appId': self.app_id})}"


def decode_nameid(nameid: str) -> str:
    value = nameid.strip()
    if not value:
        return ""
    padded = value + "=" * (-len(value) % 4)
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            decoded = decoder(padded).decode("utf-8").strip()
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if decoded:
            return decoded
    return value


def principal_from_nameid(nameid: str) -> AuthenticatedPrincipal:
    """Build the temporary SSO principal until GILEAD_SOURCE_URL lookup is wired."""

    email = decode_nameid(nameid)
    identity = email or nameid.strip() or "sso-user"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
    # TODO: 查员工表，数据权限表，操作权限表，构建AuthenticatedPrincipal
    # real role, display name and simulated auth identity.
    return AuthenticatedPrincipal(
        user_id=f"sso_{digest}",
        username=email or "sso-user",
        display_name=email or "企业用户",
        role=Role.USER,
        auth_type=AuthType.ADMIN,
        auth_info={},
    )
