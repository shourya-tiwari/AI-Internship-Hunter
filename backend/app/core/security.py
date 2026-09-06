"""Authentication for the single owner and for trusted automation (n8n).

Two principals exist (ADR-001, API_SPEC.md section 2):

* ``owner``   - the human, via the web UI. ``dev`` mode accepts a static token;
  ``supabase`` mode verifies a Supabase-issued JWT.
* ``service`` - n8n and other automation, via a static shared ``SERVICE_TOKEN``.

FastAPI dependencies: :func:`require_owner`, :func:`require_service`,
:func:`require_owner_or_service`.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Literal

import jwt
from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, UnauthorizedError

Scope = Literal["owner", "service"]


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated caller."""

    scope: Scope
    subject: str
    email: str | None = None

    @property
    def is_owner(self) -> bool:
        return self.scope == "owner"


def _bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnauthorizedError("Missing or malformed Authorization header")
    return token.strip()


def _verify_supabase_jwt(token: str, settings: Settings) -> Principal:
    if not settings.supabase_jwt_secret:
        raise UnauthorizedError("Supabase auth is not configured")
    try:
        claims = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience=settings.supabase_jwt_aud,
        )
    except jwt.PyJWTError as exc:
        raise UnauthorizedError(f"Invalid token: {exc}") from exc
    return Principal(
        scope="owner",
        subject=str(claims.get("sub", "")),
        email=claims.get("email"),
    )


def _verify_owner(token: str, settings: Settings) -> Principal:
    if settings.is_supabase_auth:
        return _verify_supabase_jwt(token, settings)
    if not secrets.compare_digest(token, settings.dev_owner_token):
        raise UnauthorizedError("Invalid owner token")
    return Principal(scope="owner", subject="owner", email=settings.owner_email)


def _verify_service(token: str, settings: Settings) -> Principal:
    if not secrets.compare_digest(token, settings.service_token):
        raise UnauthorizedError("Invalid service token")
    return Principal(scope="service", subject="service")


def require_owner(request: Request, settings: Settings = Depends(get_settings)) -> Principal:
    return _verify_owner(_bearer_token(request), settings)


def require_service(request: Request, settings: Settings = Depends(get_settings)) -> Principal:
    return _verify_service(_bearer_token(request), settings)


def require_owner_or_service(
    request: Request, settings: Settings = Depends(get_settings)
) -> Principal:
    token = _bearer_token(request)
    try:
        return _verify_owner(token, settings)
    except UnauthorizedError:
        pass
    try:
        return _verify_service(token, settings)
    except UnauthorizedError as exc:
        raise ForbiddenError("Token is not valid for the owner or service scope") from exc
