"""Lifespan handler — delega a BootRegistry.

Para agregar un nuevo recurso solo se necesita:
1. Crear un Provider en `core/bootstrap/providers/`
2. Agregarlo a la lista `_registry` abajo

No hay que tocar health_router ni dependency code.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from framework.config import get_settings
from framework.core.bootstrap.providers.blob_provider import BlobProvider
from framework.core.bootstrap.providers.credential_provider import CredentialProvider
from framework.core.bootstrap.providers.foundry_provider import FoundryProvider
from framework.core.bootstrap.providers.storage_provider import StorageProvider
from framework.core.bootstrap.providers.workflow_provider import WorkflowProvider
from framework.core.bootstrap.registry import BootRegistry, ProviderStartupError
from framework.errors import ConfigError
from framework.utils.logging import configure_logging, get_logger
from framework.utils.pii import warn_if_salt_missing


def enforce_log_salt_or_raise(environment: str, log_salt: str) -> None:
    """AC14 — fail-fast en prod si `log_salt` está vacío; warning en dev/local.

    En `prod` un `log_salt` vacío hace `hash_user_id` débil contra fuerza bruta
    (los hashes serían SHA-256(":" + user_id), recuperables con diccionario).
    Aborta startup con `ConfigError` + log critical `pii.log_salt_missing_prod`.

    En `local`/`dev` delega a `warn_if_salt_missing` (warning una vez por
    proceso, no aborta).

    Función pura: testeable sin levantar FastAPI app.
    """
    if environment == "prod" and not log_salt:
        get_logger().critical(
            "pii: log_salt is required when environment='prod' — startup aborted",
            event_code="pii.log_salt_missing_prod",
            environment=environment,
        )
        raise ConfigError(
            "log_salt is required when environment='prod' (set [app].log_salt in config)"
        )
    warn_if_salt_missing(salt=log_salt, environment=environment)


# Lista de providers en orden de boot. Order importa:
#   Credential → Storage → Foundry/Blob (consumen la credential) → Workflow
# `fail_fast=False` permite degradación parcial: e.g. Foundry o Blob inactivos
# no impiden que el server arranque y responda /health/* informando.
_registry = BootRegistry(
    providers=[
        CredentialProvider(),
        StorageProvider(),
        FoundryProvider(),
        BlobProvider(),
        WorkflowProvider(),
    ],
    fail_fast=False,
)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(settings.app.log_level, settings.app.environment)

    # H-2.1: get_logger lazy in-call para que `structlog.testing.capture_logs`
    # vea los eventos tras `configure_logging` (no usar logger module-level).
    logger = get_logger()

    # AC14: enforce log_salt antes de cualquier provider o auto-migrate.
    # Si esto raise, FastAPI aborta el startup → no se montan routers.
    enforce_log_salt_or_raise(
        environment=settings.app.environment,
        log_salt=settings.app.log_salt,
    )

    logger.info(
        "bootstrap: starting miluca backend",
        environment=settings.app.environment,
        api_port=settings.api.port,
        storage_backend=settings.storage.backend,
    )

    # AC10 — Auto-migrate health tracking.
    # El resultado se almacena temporalmente y se publica en `app.state.health`
    # DESPUÉS de `_registry.startup` (que sobreescribe `state.health = {}`).
    # Falla → readiness 503 (T2.6 incluye "migration" en critical).
    migration_health: dict[str, object]
    if settings.storage.backend == "postgres" and settings.storage.postgres_auto_migrate:
        # Lazy import: solo si auto-migrate está on
        from framework.database.auto_migrate import ensure_database_exists, run_migrations

        try:
            ensure_database_exists(settings.storage.postgres_dsn)
            run_migrations(settings.storage.postgres_dsn)
        except Exception as exc:  # noqa: BLE001 - last-resort: migration fail-loud boundary
            # AC10: schema drift / connectivity / alembic config → readiness DEBE
            # quedar en 503; el server arranca pero no acepta tráfico.
            # GAP-P: detail expuesto en /health/readiness debe ser sanitizado.
            # Solo publicamos el tipo de error (clase). El mensaje + stacktrace
            # quedan en el log critical con exc_info=True (no expuesto).
            error_type = type(exc).__name__
            migration_health = {"ok": False, "detail": error_type}
            logger.critical(
                "auto-migrate failed - readiness will report 503",
                event_code="bootstrap.migration_failed",
                error_type=error_type,
                exc_info=True,
            )
        else:
            migration_health = {"ok": True, "detail": "applied"}
            logger.info(
                "auto-migrate applied successfully",
                event_code="bootstrap.migration_applied",
            )
    else:
        migration_health = {"ok": True, "detail": "skipped"}
        logger.info(
            "auto-migrate skipped (postgres_auto_migrate=False or backend!=postgres)",
            event_code="bootstrap.migration_skipped",
            storage_backend=settings.storage.backend,
            auto_migrate=settings.storage.postgres_auto_migrate,
        )

    # Safe defaults — antes de que cualquier provider corra
    _app.state.providers = None
    _app.state.credential = None
    _app.state.foundry_client = None
    _app.state.foundry_client_mini = None
    _app.state.blob_client = None
    _app.state.workflows = {}

    try:
        await _registry.startup(_app)
    except ProviderStartupError as exc:
        logger.critical(
            "bootstrap: startup aborted",
            provider=exc.provider_name,
            detail=exc.detail,
        )
        os._exit(1)

    # Publicar migration health DESPUÉS de _registry.startup (que reinicia
    # state.health = {}). Esto preserva la semántica AC10 sin reordenar el
    # auto-migrate (que debe ocurrir antes que los providers para que Storage
    # vea el schema actualizado).
    _app.state.health["migration"] = migration_health

    logger.info("bootstrap: startup complete")

    # Log de features aplicacionales montados — después del startup para que
    # respete el orden cronológico (providers primero, luego features).
    from framework.api.server import log_mounted_features

    log_mounted_features(_app)

    yield
    await _registry.shutdown(_app)
    logger.info("bootstrap: shutdown complete")
