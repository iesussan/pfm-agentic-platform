"""Structured logging — environment-aware renderer + OTel correlation opcional."""

from __future__ import annotations

import logging
import os

import structlog


def _add_otel_context(
    _logger: object, _method_name: str, event_dict: dict
) -> dict:
    """Inyecta `trace_id` y `span_id` del span OTel actual.

    No-op si `opentelemetry` no está instalado.
    """
    try:
        from opentelemetry import trace  # type: ignore[import-untyped]

        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx and ctx.trace_id:
            event_dict["trace_id"] = format(ctx.trace_id, "032x")
            event_dict["span_id"] = format(ctx.span_id, "016x")
    except ImportError:
        pass
    return event_dict


def configure_logging(
    log_level: str | None = None,
    environment: str = "local",
) -> None:
    """Configura `structlog` con renderer según el ambiente.

    * ``local`` o ``dev`` → ``ConsoleRenderer`` (coloreado, legible).
    * ``prod`` → ``JSONRenderer`` (parseable por App Insights).
    """
    log_level = (log_level or os.getenv("LOG_LEVEL", "INFO")).upper()

    if environment in ("local", "dev"):
        renderer: structlog.types.Processor = structlog.dev.ConsoleRenderer()
    else:
        renderer = structlog.processors.JSONRenderer(ensure_ascii=False)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            _add_otel_context,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(log_level)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(**initial_values: str) -> structlog.stdlib.BoundLogger:
    """Retorna un logger bound con valores de contexto iniciales opcionales."""
    return structlog.get_logger(**initial_values)  # type: ignore[no-any-return]
