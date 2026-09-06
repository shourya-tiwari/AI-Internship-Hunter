"""Typed application errors + RFC 9457 (problem+json) rendering.

Domain and service code raises :class:`AppError` subclasses; the handlers installed
by :func:`install_error_handlers` turn them (and framework errors) into a consistent
``application/problem+json`` body. See API_SPEC.md section 3.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_correlation_id, get_logger

logger = get_logger(__name__)

PROBLEM_CONTENT_TYPE = "application/problem+json"
_ERROR_BASE_URI = "https://errors.aih.local"


class AppError(Exception):
    """Base class for expected, client-facing errors."""

    status_code: int = 500
    slug: str = "internal_error"
    title: str = "Internal server error"

    def __init__(
        self,
        detail: str | None = None,
        *,
        errors: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.detail = detail or self.title
        self.errors = errors
        self.headers = headers
        self.extra = extra
        super().__init__(self.detail)

    def to_problem(self, instance: str) -> dict[str, Any]:
        body: dict[str, Any] = {
            "type": f"{_ERROR_BASE_URI}/{self.slug}",
            "title": self.title,
            "status": self.status_code,
            "detail": self.detail,
            "instance": instance,
        }
        if self.extra:
            body.update(self.extra)
        if self.errors:
            body["errors"] = self.errors
        cid = get_correlation_id()
        if cid:
            body["correlation_id"] = cid
        return body


class BadRequestError(AppError):
    status_code = 400
    slug = "bad_request"
    title = "Bad request"


class UnauthorizedError(AppError):
    status_code = 401
    slug = "unauthorized"
    title = "Authentication required"

    def __init__(self, detail: str | None = None, **kwargs: Any) -> None:
        kwargs.setdefault("headers", {"WWW-Authenticate": "Bearer"})
        super().__init__(detail, **kwargs)


class ForbiddenError(AppError):
    status_code = 403
    slug = "forbidden"
    title = "Not permitted"


class NotFoundError(AppError):
    status_code = 404
    slug = "not_found"
    title = "Resource not found"


class ConflictError(AppError):
    status_code = 409
    slug = "conflict"
    title = "Conflicting request"


class UnprocessableError(AppError):
    status_code = 422
    slug = "validation"
    title = "Validation failed"


class RateLimitedError(AppError):
    status_code = 429
    slug = "rate_limited"
    title = "Too many requests"


class UpstreamError(AppError):
    status_code = 502
    slug = "upstream_error"
    title = "Upstream service error"


class DependencyUnavailableError(AppError):
    status_code = 503
    slug = "dependency_unavailable"
    title = "A required dependency is unavailable"


def _problem_response(
    status_code: int, body: dict[str, Any], headers: dict[str, str] | None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type=PROBLEM_CONTENT_TYPE,
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error("app_error", slug=exc.slug, detail=exc.detail)
        return _problem_response(exc.status_code, exc.to_problem(request.url.path), exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        err = UnprocessableError(
            detail=f"{len(exc.errors())} field(s) failed validation",
            errors=[
                {
                    "field": ".".join(str(p) for p in e["loc"] if p != "body"),
                    "code": e["type"],
                    "message": e["msg"],
                }
                for e in exc.errors()
            ],
        )
        return _problem_response(err.status_code, err.to_problem(request.url.path), None)

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapped = {
            400: BadRequestError,
            401: UnauthorizedError,
            403: ForbiddenError,
            404: NotFoundError,
            409: ConflictError,
        }.get(exc.status_code, AppError)
        instance = mapped(detail=exc.detail if isinstance(exc.detail, str) else None)
        instance.status_code = exc.status_code
        return _problem_response(
            exc.status_code, instance.to_problem(request.url.path), getattr(exc, "headers", None)
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", error=str(exc))
        err = AppError(detail="An unexpected error occurred")
        return _problem_response(500, err.to_problem(request.url.path), None)
