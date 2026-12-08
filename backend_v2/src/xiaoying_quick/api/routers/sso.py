"""Gilead China SSO redirect and token exchange."""

from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from xiaoying_quick.api.dependencies import IdentityServiceDep
from xiaoying_quick.api.routers.auth import TokenResponse, principal_user_response
from xiaoying_quick.infrastructure.gilead_sso import GileadSso, principal_from_nameid

SSO_PATH = "/api/v2/auth/sso"
_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

router = APIRouter(prefix=SSO_PATH, tags=["identity"])


class SsoCompleteRequest(BaseModel):
    nameid: str = Field(min_length=1, max_length=4096)
    timestamp: str | None = Field(default=None, max_length=64)
    code: str | None = Field(default=None, max_length=512)


def _provider(request: Request) -> GileadSso | None:
    return cast("GileadSso | None", request.app.state.gilead_sso)


@router.get("/status")
def sso_status(request: Request) -> JSONResponse:
    provider = _provider(request)
    if provider is None:
        return JSONResponse({"enabled": False}, headers=_HEADERS)
    return JSONResponse({"enabled": True, "origin": provider.origin}, headers=_HEADERS)


@router.get("/start")
def start_sso(request: Request) -> RedirectResponse:
    provider = _provider(request)
    if provider is None:
        return RedirectResponse(f"/#/login?sso=unavailable", status_code=303, headers=_HEADERS)
    return RedirectResponse(
        provider.authorization_url(),
        status_code=303,
        headers=_HEADERS,
    )


@router.post("/complete", response_model=TokenResponse)
def complete_sso(
    body: SsoCompleteRequest,
    request: Request,
    service: IdentityServiceDep,
) -> JSONResponse:
    provider = _provider(request)
    if provider is None:
        return JSONResponse({"detail": "SSO session is unavailable"}, 403, headers=_HEADERS)

    principal = principal_from_nameid(body.nameid)
    token, expires_at = service.issue_principal(principal)
    result = TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=principal_user_response(principal),
    )
    return JSONResponse(result.model_dump(mode="json"), headers=_HEADERS)
