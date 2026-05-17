"""Centralised configuration for miluca backend.

Lee ``config/local.toml`` (o `MILUCA_CONFIG_PATH`) con `pydantic-settings`
TomlConfigSettingsSource. Soporta override granular por env var con prefijo
`MILUCA_<SECCION>__<KEY>=valor` (doble underscore como separador anidado).

Si la configuración no es válida, el proceso termina con mensaje accionable
(fail-fast) — el dev sabe exactamente qué llave falta o tiene tipo incorrecto.
"""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

# ---------------------------------------------------------------------------
# Resolución del path del archivo TOML
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent  # backend/src/framework/config.py → repo root
_DEFAULT_CONFIG_PATH = _REPO_ROOT / "config" / "local.toml"


def _resolved_config_path() -> Path:
    """Resuelve el path TOML en runtime (evalúa env var en cada llamada)."""
    return Path(os.getenv("MILUCA_CONFIG_PATH", str(_DEFAULT_CONFIG_PATH)))


# ---------------------------------------------------------------------------
# Sub-modelos por sección
# ---------------------------------------------------------------------------


class AppCfg(BaseModel):
    title: str = "miluca API"
    version: str = "0.1.0"
    environment: Literal["local", "dev", "prod"] = "local"
    log_level: str = "INFO"
    log_salt: str = ""
    """Pepper para `hash_user_id` (PII).

    - En ``environment == "prod"``, vacío → fail-fast en startup (AC14).
    - En ``local``/``dev``, vacío → warning una vez por proceso (`pii.salt_missing`).
    - Rotación rompe correlación histórica → manual e intencional.
    """

    @property
    def is_local(self) -> bool:
        return self.environment == "local"

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"


class ApiCfg(BaseModel):
    host: str = "0.0.0.0"  # noqa: S104
    port: int = 8000
    cors_allowed_origins: list[str] = Field(default_factory=list)


class StorageCfg(BaseModel):
    backend: Literal["file", "postgres"] = "postgres"
    file_dir: str = "./.local/data"
    postgres_dsn: str = ""
    postgres_auto_migrate: bool = True
    enabled_providers: list[str] = Field(default_factory=lambda: ["checkpoint"])


class BlobCfg(BaseModel):
    auth_mode: Literal["connection_string", "managed_identity"] = "connection_string"
    account_url: str = "http://127.0.0.1:10000/devstoreaccount1"
    container_pdfs: str = "pdfs"
    connection_string: str | None = None


class FoundryCfg(BaseModel):
    auth_mode: Literal["managed_identity"] = "managed_identity"
    project_endpoint: str = ""
    api_version: str = "2025-01-01-preview"
    deployment_full: str = "gpt-5.4"
    deployment_mini: str = "gpt-5.4-mini"


class GoogleAuthCfg(BaseModel):
    """Google OAuth con GIS SDK frontend (Modelo A federación pura).

    El backend solo VALIDA el id_token recibido del frontend.
    NO requiere `client_secret` (GIS no orquesta /token exchange backend).
    NO requiere `redirect_uri` (GIS callback es JS dentro del SPA, no redirect HTTP).
    """

    client_id: str = ""
    scopes: str = "openid email profile"


class MicrosoftAuthCfg(BaseModel):
    """Microsoft (Outlook) — App Registration tipo SPA single-tenant, cliente público.

    NO requiere `client_secret` (PKCE puro vía MSAL Angular client-side).
    El backend solo VALIDA el `id_token` recibido del frontend.
    `tenant_id` es FILTRO ACTIVO de validación: iss del id_token debe contener
    este tenant_id. `app_client_id` es filtro de audience.
    """

    tenant_id: str = ""
    app_client_id: str = ""
    scopes: str = "openid email profile"


class AuthCfg(BaseModel):
    """Auth config — Modelo A federación pura.

    NO emite tokens propios (sin jwt_signing_key, jwt_issuer, jwt_audience,
    jwt_ttl_seconds). Backend valida id_tokens externos del proveedor en
    cada request.
    """

    resolver: str = "framework.api.auth:resolve_dev_user"
    google: GoogleAuthCfg = Field(default_factory=GoogleAuthCfg)
    microsoft: MicrosoftAuthCfg = Field(default_factory=MicrosoftAuthCfg)


class WorkflowsCfg(BaseModel):
    factories: dict[str, str] = Field(default_factory=dict)


class WidgetsCfg(BaseModel):
    result_widgets_path: str = "result_widgets.json"


class TelemetryCfg(BaseModel):
    """Configuración OTel — RESERVADA Fase 2.

    Ningún provider/consumidor en `v0.1.x` consume estos campos. Mantenida
    como contrato para futura activación de OpenTelemetry export.
    Ver `docs/adrs/ADR-004-observability-and-error-handling.md` §7.
    """

    otel_enabled: bool = True
    otel_exporter_endpoint: str = ""
    otel_service_name: str = "miluca-backend"
    otel_sample_rate: float = 1.0


# ---------------------------------------------------------------------------
# Settings (top-level)  # noqa: ERA001 - section header, not commented-out code
# ---------------------------------------------------------------------------


class Settings(BaseSettings):
    """Top-level settings — auto-cargadas desde TOML + env override."""

    model_config = SettingsConfigDict(
        env_prefix="MILUCA_",
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
    )

    app: AppCfg = Field(default_factory=AppCfg)
    api: ApiCfg = Field(default_factory=ApiCfg)
    storage: StorageCfg = Field(default_factory=StorageCfg)
    blob: BlobCfg = Field(default_factory=BlobCfg)
    foundry: FoundryCfg = Field(default_factory=FoundryCfg)
    auth: AuthCfg = Field(default_factory=AuthCfg)
    workflows: WorkflowsCfg = Field(default_factory=WorkflowsCfg)
    widgets: WidgetsCfg = Field(default_factory=WidgetsCfg)
    telemetry: TelemetryCfg = Field(default_factory=TelemetryCfg)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Resolver path en runtime (no en import time) para que cambios a
        # MILUCA_CONFIG_PATH afecten correctamente.
        runtime_path = _resolved_config_path()
        toml_source = TomlConfigSettingsSource(settings_cls, toml_file=str(runtime_path))
        # Order: init kwargs > env vars > TOML file > secrets
        # env vars MILUCA_*__* overridean valores del TOML.
        return (
            init_settings,
            env_settings,
            toml_source,
            file_secret_settings,
        )


# ---------------------------------------------------------------------------
# get_settings — cached, fail-fast con diagnóstico claro
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retorna `Settings` cacheado (una vez por proceso). Fail-fast en error."""
    config_path = _resolved_config_path()
    if not config_path.exists():
        print(  # noqa: T201
            f"\n[miluca config] Archivo de configuración no encontrado: {config_path}\n"
            f"  Sugerencia: copia config/sample.toml a config/local.toml y completa los valores.\n"
            f"  O exporta MILUCA_CONFIG_PATH apuntando a tu archivo TOML.\n",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        return Settings()
    except ValidationError as exc:
        missing: list[str] = []
        invalid: list[str] = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            if err["type"] == "missing":
                missing.append(loc)
            else:
                invalid.append(f"{loc}: {err['msg']}")

        print("\n[miluca config] Configuración inválida — el backend no puede arrancar.\n", file=sys.stderr)  # noqa: T201
        print(f"  Archivo: {config_path}\n", file=sys.stderr)  # noqa: T201
        if missing:
            print("  Llaves faltantes:", file=sys.stderr)  # noqa: T201
            for name in missing:
                print(f"    • {name}", file=sys.stderr)  # noqa: T201
        if invalid:
            if missing:
                print(file=sys.stderr)  # noqa: T201
            print("  Valores inválidos:", file=sys.stderr)  # noqa: T201
            for detail in invalid:
                print(f"    • {detail}", file=sys.stderr)  # noqa: T201
        print(file=sys.stderr)  # noqa: T201
        sys.exit(1)
