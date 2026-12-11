"""Credential exchange, current identity, and administrator user creation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from xiaoying_quick.api.audit_logging import record_event, request_metadata
from xiaoying_quick.api.dependencies import (
    CurrentPrincipal,
    IdentityServiceDep,
    require_roles,
)
from xiaoying_quick.modules.identity.contracts import (
    AuthenticatedPrincipal,
    AuthType,
    Role,
    UserRecord,
)
from xiaoying_quick.shared.errors import AuthenticationFailed

router = APIRouter(prefix="/api/v2/auth", tags=["identity"])


class TokenRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=1024)


class UserResponse(BaseModel):
    id: str
    username: str
    display_name: str
    role: Role
    auth_type: AuthType
    auth_info: dict[str, Any]
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime | None = None
    user: UserResponse


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=1024)
    display_name: str | None = Field(default=None, max_length=128)
    # 默认仍建管理员，保持既有行为；普通用户受行级数据权限约束
    role: Role = Role.ADMIN
    auth_type: AuthType = AuthType.ADMIN
    auth_info: dict[str, Any] | None = None


class SimulationRequest(BaseModel):
    auth_type: AuthType = AuthType.ADMIN
    auth_info: dict[str, Any] | None = None


def _user_response(user: UserRecord) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        auth_type=user.auth_type,
        auth_info=dict(user.auth_info),
        is_active=user.is_active,
        created_at=user.created_at,
    )


def principal_user_response(principal: AuthenticatedPrincipal) -> UserResponse:
    return UserResponse(
        id=principal.user_id,
        username=principal.username,
        display_name=principal.display_name,
        role=principal.role,
        auth_type=principal.auth_type,
        auth_info=dict(principal.auth_info),
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )


def _principal_response(principal: AuthenticatedPrincipal) -> dict[str, object]:
    return {
        "id": principal.user_id,
        "username": principal.username,
        "display_name": principal.display_name,
        "role": principal.role.value,
        "auth_type": principal.auth_type.value,
        "auth_info": dict(principal.auth_info),
    }


@router.post("/token", response_model=TokenResponse)
def issue_token(
    body: TokenRequest, request: Request, service: IdentityServiceDep
) -> TokenResponse:
    try:
        token, user, expires_at = service.authenticate(username=body.username, password=body.password)
    except AuthenticationFailed:
        record_event(
            request.app.state.session_factory,
            actor_id="anonymous",
            action="auth.login_failed",
            resource_id="/api/v2/auth/token",
            metadata=request_metadata(request, status_code=status.HTTP_401_UNAUTHORIZED),
        )
        raise
    record_event(
        request.app.state.session_factory,
        actor_id=user.id,
        action="auth.login_succeeded",
        resource_id="/api/v2/auth/token",
        metadata=request_metadata(request, status_code=status.HTTP_200_OK),
    )
    return TokenResponse(access_token=token, expires_at=expires_at, user=_user_response(user))


@router.get("/me")
def current_identity(principal: CurrentPrincipal) -> dict[str, object]:
    return _principal_response(principal)


AdminPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_roles(Role.ADMIN))]


@router.get("/users")
def list_users(service: IdentityServiceDep, admin: AdminPrincipal) -> dict[str, object]:
    return {
        "items": [
            _user_response(user).model_dump(mode="json")
            for user in service.list_users(actor=admin)
        ]
    }


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreateRequest,
    service: IdentityServiceDep,
    _admin: AdminPrincipal,
) -> UserResponse:
    user = service.create_user(
        username=body.username,
        password=body.password,
        display_name=body.display_name,
        role=body.role,
        auth_type=body.auth_type,
        auth_info=body.auth_info,
    )
    return _user_response(user)


@router.put("/users/{user_id}/simulation", response_model=UserResponse)
def update_user_simulation(
    user_id: str,
    body: SimulationRequest,
    service: IdentityServiceDep,
    admin: AdminPrincipal,
) -> UserResponse:
    user = service.update_auth_identity(
        actor=admin,
        user_id=user_id,
        auth_type=body.auth_type,
        auth_info=body.auth_info,
    )
    return _user_response(user)


class RoleRequest(BaseModel):
    role: Role


@router.put("/users/{user_id}/role", response_model=UserResponse)
def update_user_role(
    user_id: str,
    body: RoleRequest,
    service: IdentityServiceDep,
    admin: AdminPrincipal,
) -> UserResponse:
    return _user_response(service.update_role(actor=admin, user_id=user_id, role=body.role))


@router.delete("/users/{user_id}", response_model=UserResponse)
def delete_user(
    user_id: str,
    service: IdentityServiceDep,
    admin: AdminPrincipal,
) -> UserResponse:
    return _user_response(service.deactivate_user(actor=admin, user_id=user_id))
