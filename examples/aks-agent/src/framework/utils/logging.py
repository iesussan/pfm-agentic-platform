"""Structured logging — environment-aware renderer + optional OTel correlation."""

from __future__ import annotations

import logging
import os

import structlog


def _add_otel_context(
    logger: object, method_name: str, event_dict: dict
) -> dict:
    """Inject ``trace_id`` and ``span_id`` from the current OTel span.

    No-op when ``opentelemetry`` is not installed.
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
    environment: str = "dev",
) -> None:
    """Configure structlog with environment-aware renderer.

    * ``dev`` → ``ConsoleRenderer`` (coloured, human-readable)
    * ``stg`` / ``prd`` → ``JSONRenderer`` (machine-parseable)
    """
    log_level = (log_level or os.getenv("LOG_LEVEL", "INFO")).upper()

    renderer: structlog.types.Processor
    if environment == "dev":
        renderer = structlog.dev.ConsoleRenderer()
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


def get_logger(
    **initial_values: str,
) -> structlog.stdlib.BoundLogger:
    """Get a bound logger with optional initial context values."""
    return structlog.get_logger(**initial_values)  # type: ignore[no-any-return]


def bind_correlation_id(correlation_id: str) -> None:
    """Bind correlation_id to the current context for all subsequent log calls."""
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)


def clear_contextvars() -> None:
    """Clear all bound context variables."""
    structlog.contextvars.clear_contextvars()
