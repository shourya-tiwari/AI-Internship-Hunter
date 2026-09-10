"""Optional OpenTelemetry wiring (M11, ADR-033).

Fully inert unless ``OTEL_ENABLED=true`` **and** the ``otel`` extra is installed
(``pip install -e ".[otel]"``). This keeps CI and keyless local dev free of the
dependency while giving a production deploy distributed tracing + auto-instrumented
FastAPI / httpx / SQLAlchemy / Celery spans exported over OTLP.

Leaf module: the ``opentelemetry`` imports are lazy and guarded.
"""

from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_initialised = False


def init_tracing(settings: Settings, *, app: Any = None) -> bool:
    """Best-effort tracer setup. Returns True if tracing was activated."""
    global _initialised
    if _initialised or not settings.otel_enabled:
        return _initialised

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logger.warning(
            "otel_enabled_but_not_installed",
            hint='pip install -e ".[otel]"',
        )
        return False

    resource = Resource.create({"service.name": settings.otel_service_name})
    provider = TracerProvider(resource=resource)
    endpoint = settings.otel_exporter_otlp_endpoint
    provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces") if endpoint else OTLPSpanExporter()
        )
    )
    trace.set_tracer_provider(provider)

    HTTPXClientInstrumentor().instrument()
    _try_instrument_sqlalchemy()
    if app is not None:
        _try_instrument_fastapi(app)

    _initialised = True
    logger.info("otel_tracing_enabled", service=settings.otel_service_name, endpoint=endpoint)
    return True


def _try_instrument_fastapi(app: Any) -> None:
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app)
    except ImportError:  # pragma: no cover - optional
        pass


def _try_instrument_sqlalchemy() -> None:
    try:
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

        from app.core.db import engine

        SQLAlchemyInstrumentor().instrument(engine=engine)
    except (ImportError, AttributeError):  # pragma: no cover - optional
        pass


def instrument_celery() -> None:
    """Called from the Celery app once, if OTel is on."""
    try:
        from opentelemetry.instrumentation.celery import CeleryInstrumentor

        CeleryInstrumentor().instrument()
    except ImportError:  # pragma: no cover - optional
        pass
