---
feature: observability-and-error-handling
artifact: spec
version: 0.1.3
status: approved
depends_on:
  - adr-004
  - framework-base@>=0.1.0
---

# Spec — `observability-and-error-handling@0.1.0`

## 1. Objetivo

Implementar en `framework-base` la **capability transversal** definida por ADR-004: taxonomía de errores con 6 clases base (`AppError` + 5 hermanas) más errores Foundry tipados con classifier puro, helpers PII con fail-fast en prod, request-id middleware con propagación a `correlation_id`, `event_code` canónico aditivo, mutación de `state.health[self.name]` desde mount de providers riesgosos (foundry/blob), componente `"migration"` en `app.state.health` con `skipped` explícito, clasificación auth/DB/bug en `oauth_resolver`, herencia retro-compatible con la jerarquía pre-existente de `external_validators`, SSE error envelope seguro sin campo legacy, handlers globales de error HTTP con shape canónico, y refactor de los 14 `except Exception` del framework con justificación BLE explícita.

Es **infraestructura habilitante**: ningún endpoint nuevo, ninguna feature de negocio. Su éxito se mide porque (a) `analisis-pdf-bcp-visa@0.1.4` puede consumirla sin re-inventar errores ni shapes, y (b) los gaps P1–P8 del audit cierran de raíz para futuros features.

## 2. Capability del negocio

> *"Cualquier feature de miluca puede clasificar errores, emitir logs estructurados con campos canónicos, redactar PII automáticamente, propagar `correlation_id` por request, marcar providers degradados cuando `mount()` falla, y emitir errores SSE/HTTP al cliente sin filtrar internals. El equipo no debate dónde poner un `try/except`, ni qué shape darle a un log, ni si está OK loguear un `user_id` — la política está codificada y verificada por Ruff + tests."*

## 3. Alcance

### 3.1 Incluye

1. **Taxonomía base de errores** en `backend/src/framework/errors.py` (D1):
   - `AppError` (raíz), `BusinessRuleError`, `TransientError`, `AuthProviderError`(hereda `TransientError`), `InvalidCredentialsError`, `DataCorruptionError`, `ProgrammerError`, `ConfigError`(hereda `ProgrammerError`).
   - **D1 ampliada post rubber-duck PR 1**: 8 clases base. `ConfigError` se anticipó para `lifespan.py` AC14 (PR 2), donde un `AppCfg` inválido en startup debe abortar sin ambigüedad y reportarse como bug de despliegue (status 500, log critical), no como falla transitoria.
2. **Errores Foundry tipados + classifier puro** en `backend/src/framework/foundry/errors.py` (D1):
   - `FoundryRateLimitError(TransientError)`, `FoundryUnavailableError(TransientError)`, `FoundryAuthError(ConfigError)`.
   - `classify_foundry_exception(exc) -> AppError | None` — pure, testeable con golden cases.
   - **Nota GAP-C (rubber-duck #2)**: `FoundryAuthError` hereda de `ConfigError(ProgrammerError)`, NO de `InvalidCredentialsError`. Razón: la credencial rechazada es la **app identity** del backend (MI/SP), no la del usuario. Es un bug de despliegue/configuración → 500 + log critical, no 401.
3. **`AppCfg.environment` y enforcement PII** (D2):
   - `AppCfg.environment: Literal["local","dev","prod"] = "local"` ya existe en `framework/config.py:48` y se reutiliza tal cual; el feature **no lo redefine**.
   - `AppCfg.log_salt: str = ""`.
   - `local`/`dev` + salt vacío → warning `pii.salt_missing` una vez por proceso.
   - `prod` + salt vacío → `ConfigError` en startup; log `pii.log_salt_missing_prod` critical.
4. **Helpers PII** en `backend/src/framework/utils/pii.py`:
   - `hash_user_id(user_id) -> str` (12 chars hex).
   - `redact_blob_path(path) -> str` (12 chars hex).
5. **Request-id middleware** en `backend/src/framework/api/middleware/request_id.py`:
   - Header in/out `X-Request-Id`, fallback `uuid.uuid4().hex`, validación `^[A-Za-z0-9_-]{8,64}$`.
   - Llama `bind_correlation_id` al inicio, `clear_contextvars` al final.
   - Setea `request.state.correlation_id`.
   - Montado en `create_app()` antes de los routers.
6. **Handlers globales HTTP** en `backend/src/framework/api/error_handlers.py` con `register_error_handlers(app)` (AC15):
   - `AppError` → shape canónico `{error_code, message, retry, correlation_id}`.
   - `HTTPException` y `RequestValidationError` → shape default FastAPI + `correlation_id`.
   - Header `X-Request-Id` siempre presente.
7. **Ruff `BLE001` habilitado** en `backend/pyproject.toml`:
   - `select = ["E","F","I","W","ERA","BLE"]`.
   - Allowlist temporal vía `per-file-ignores` para los archivos pendientes con TODO time-boxed (deadline: cerrar al mergear este feature).
8. **`event_code` aditivo en código framework** (catálogo ADR-004 §3):
   - Bootstrap, auth, workflow, pii, http, analysis. Field aditivo: el `event` string original (humano) se conserva.
9. **Convención mount → `state.health`** (D3):
   - **Sin cambio de signature**. `BaseProvider.mount(state) -> None` se mantiene.
   - Providers Foundry/Blob mutan `state.health[self.name]={"ok":False,"detail":...}` cuando su mount falla y emiten `bootstrap.provider_mount_failed`.
10. **Componente `"migration"` en `app.state.health`** (AC10):
    - `lifespan.py` registra `health["migration"]` con outcome (`ok=True` con `head=<rev>`; `ok=False` con detail si falla; `ok=True` con `detail="skipped (auto_migrate=false)"` si desactivado).
    - `"migration"` se agrega a critical de `/health/readiness`.
11. **Clasificación de errores en `oauth_resolver.py:147`** (AC13, H-3):
    - `psycopg.OperationalError` → log `auth.db_transient` warning → HTTP 503.
    - `psycopg.errors.IntegrityError`/`DataError` → log `auth.lookup_bug` critical → HTTP 500.
    - Cualquier otro → re-raise (no captura ciega).
12. **Reconciliación `external_validators`** (D6):
    - `InvalidExternalTokenError(InvalidCredentialsError)`, `EmailNotVerifiedError(InvalidCredentialsError)`, `JWKSFetchError(AuthProviderError)`.
    - `RuntimeError("test_resolver upsert returned no row")` → `DataCorruptionError`.
13. **SSE error envelope seguro** en `workflows_router.py` (AC8):
    - Shape canónico único `{type, content: {error_code, message, retry, correlation_id}}` (ADR-004 §8). **Sin campo `code` legacy** (no hay consumidor — verificado contra `analysis.service.ts`).
14. **Refactor de los 14 `except Exception` del framework** con `# noqa: BLE001` + justificación inline real cuando se mantienen como boundary; conversión a captura específica donde aplica.
15. **Documentación**:
    - ADR-004 referenciado desde `framework-base/spec.md` `depends_on` cuando se publique siguiente bump.
    - `TelemetryCfg` conservado y documentado en código como reservado Fase 2 (AC11).
    - CONTEXT.md §2 actualizado con sub-sección "Errores y observabilidad" + fila ADR-004 en §5.

### 3.2 No incluye

- Pipeline OTel completo hacia Azure Monitor / App Insights (Fase 2, reservado en código).
- Sentry / alerting externo.
- Retry distribuido, circuit breaker global, queue externa.
- Refactor de `except` en `app/` y `workflows/` (eso lo hace `analisis-pdf-bcp-visa@0.1.4` para su scope).
- Métricas activas (counters/histograms) — solo nombres reservados en ADR-004 §7.
- Rotación automática de `log_salt` (manual, intencional).
- Schema drift check (`alembic_version` vs `head`) cuando `postgres_auto_migrate=False` — diferido a `framework-base@0.2.0`.
- i18n del campo `message` en error envelopes (hoy EN puro).
- `retry_after_ms` en envelope de transient errors.
- `criticality` granular por provider (todos los providers actuales son críticos para readiness).
- Dashboard/observability frontend.

### 3.3 Pre-requisitos

- `framework-base@>=0.1.0` (lifespan, BootRegistry, providers existentes).
- `docs/adrs/ADR-004-observability-and-error-handling.md` en status `proposed` o `accepted`.

## 4. Contrato funcional

Este feature no expone endpoints nuevos. Su contrato es **interno al framework** + **shape de errores** cara al cliente.

### 4.1 API pública nueva

```python
# framework.errors
class AppError(Exception): ...
class BusinessRuleError(AppError): ...
class TransientError(AppError): ...
class AuthProviderError(TransientError): ...
class InvalidCredentialsError(AppError): ...
class DataCorruptionError(AppError): ...
class ProgrammerError(AppError): ...
class ConfigError(ProgrammerError): ...  # D1 ampliada, anticipado para AC14 PR 2

# framework.foundry.errors
class FoundryRateLimitError(TransientError): ...
class FoundryUnavailableError(TransientError): ...
class FoundryAuthError(ConfigError): ...  # GAP-C: app identity del backend, no del usuario → 500
def classify_foundry_exception(exc: Exception) -> AppError | None: ...

# framework.utils.pii
def hash_user_id(user_id: str | uuid.UUID) -> str: ...
def redact_blob_path(path: str) -> str: ...

# framework.api.middleware.request_id
class RequestIdMiddleware: ...           # ASGI middleware
def validate_correlation_id(header_val: str) -> str: ...

# framework.api.error_handlers
def register_error_handlers(app: FastAPI) -> None: ...
```

### 4.2 Contratos modificados

```python
# framework.config
class AppCfg(BaseModel):
    env: Literal["local", "dev", "prod"] = "local"   # NEW
    log_salt: str = ""                                # NEW
    # ... rest unchanged

# framework.auth.external_validators — herencia añadida (D6)
class InvalidExternalTokenError(InvalidCredentialsError): ...
class EmailNotVerifiedError(InvalidCredentialsError): ...
class JWKSFetchError(AuthProviderError): ...

# framework.core.bootstrap.base — SIN CAMBIOS de signature
class BaseProvider(ABC):
    def mount(self, state: Any) -> None: ...   # signature intacta (D3)
```

### 4.3 Contratos externos modificados (cara al cliente)

```jsonc
// SSE event "error" — emitido por /workflows/{name}/stream
// ANTES (v0.1.0 framework):
{"type": "error", "content": {"message": "<str(exc)>", "code": "<type(exc).__name__>"}}

// DESPUÉS (este feature) — shape único, sin legacy:
{"type": "error", "content": {
    "error_code": "business.<id>" | "transient.<id>" | "auth.<id>" | "internal",
    "message": "<safe>",
    "retry": false | true,
    "correlation_id": "<request-id>"
}}
```

```jsonc
// HTTP error response — para AppError vía handler global (AC15)
HTTP/1.1 503 Service Unavailable
Content-Type: application/json
X-Request-Id: <correlation_id>

{
  "error_code": "transient.foundry_unavailable",
  "message": "Foundry temporarily unavailable. Retry in a moment.",
  "retry": true,
  "correlation_id": "<correlation_id>"
}

// HTTP error response — para HTTPException
{
  "detail": "Not found",
  "correlation_id": "<correlation_id>"
}

// HTTP error response — para RequestValidationError (422)
{
  "detail": [{"type": "...", "loc": ["body", "field"], "msg": "...", "input": "..."}],
  "correlation_id": "<correlation_id>"
}
```

## 5. Contrato técnico

### 5.1 Layout de archivos nuevos / modificados

```
backend/src/framework/
├── errors.py                          # NEW (D1, 8 clases base con ConfigError)
├── foundry/
│   ├── __init__.py                    # NEW
│   └── errors.py                      # NEW (Foundry errors + classify_foundry_exception)
├── utils/
│   ├── pii.py                         # NEW (hash_user_id, redact_blob_path)
│   └── logging.py                     # unchanged
├── api/
│   ├── error_handlers.py              # NEW (register_error_handlers, AC15)
│   ├── middleware/
│   │   ├── __init__.py                # NEW
│   │   └── request_id.py              # NEW
│   ├── server.py                      # MOD: monta RequestIdMiddleware + register_error_handlers
│   └── routers/
│       └── workflows_router.py        # MOD: SSE envelope clasificado + correlation_id
├── auth/
│   ├── external_validators.py         # MOD: herencia D6
│   ├── test_resolver.py               # MOD: 3 RuntimeError eliminados — 1×DataCorruptionError (D6, línea 193) + 2×ConfigError (líneas 81+166, hardening fail-fast por taxonomy)
│   ├── external_jwks.py               # MOD: log auth.jwks_fetch_failed con error_type
│   └── oauth_resolver.py              # MOD: clasifica DB transient vs bug (AC13)
├── core/bootstrap/
│   ├── lifespan.py                    # MOD: registra "migration" en health + AppCfg.environment enforcement de log_salt
│   ├── registry.py                    # MOD: emite event_code en logs bootstrap.*
│   └── providers/
│       ├── foundry_provider.py        # MOD: mount muta state.health[name] on fail (D3)
│       ├── blob_provider.py           # MOD: idem
│       └── credential_provider.py     # MOD: captura específica + exc_info=True
├── config.py                          # MOD: AppCfg.environment + AppCfg.log_salt + docstring TelemetryCfg
└── history_provider/
    ├── registry.py                    # MOD: log probe failure con exc_info=True
    └── adapters/file_storage_adapter.py  # MOD: captura específica o noqa con justificación

backend/
├── pyproject.toml                     # MOD: Ruff select += "BLE"; per-file-ignores temporal
└── tests/
    ├── unit/framework/
    │   ├── test_errors.py             # NEW (jerarquía + mapping clase → error_code/HTTP)
    │   ├── test_error_codes.py        # NEW (golden table parametrizada)
    │   ├── test_pii.py                # NEW (TDD — funciones puras)
    │   ├── foundry/
    │   │   └── test_errors.py         # NEW (classify_foundry_exception golden cases)
    │   └── api/
    │       └── test_correlation_id.py # NEW (validate_correlation_id golden cases)
    └── integration/framework/
        ├── test_correlation_middleware.py  # NEW (AC9)
        ├── test_error_handlers.py     # NEW (AC15)
        ├── test_sse_error_envelope.py # NEW (AC8)
        ├── test_bootstrap_mount_failure.py  # NEW (AC7)
        ├── test_migration_health.py   # NEW (AC10)
        └── test_oauth_resolver.py     # MOD (AC13 — clasificación T2.7 + auth flows pre-existentes, reusa fixtures _make_request/_claims/_user_row/_reset_caches)
```

### 5.2 `AppCfg.environment` + `hash_user_id` con fail-fast (D2)

```python
# framework/config.py — fragmento
from typing import Literal

class AppCfg(BaseModel):
    env: Literal["local", "dev", "prod"] = "local"
    log_salt: str = ""
    # ... rest

# framework/utils/pii.py
import hashlib
import uuid
from framework.config import get_settings
from framework.utils.logging import get_logger

_SALT_WARNED = False
logger = get_logger()

def hash_user_id(user_id: str | uuid.UUID) -> str:
    global _SALT_WARNED
    salt = get_settings().app.log_salt
    if not salt and not _SALT_WARNED:
        logger.warning("pii: salt missing — using unsalted hash",
                       event_code="pii.salt_missing")
        _SALT_WARNED = True
    raw = f"{user_id}{salt}".encode()
    return hashlib.sha256(raw).hexdigest()[:12]

def redact_blob_path(path: str) -> str:
    return hashlib.sha256(path.encode()).hexdigest()[:12]
```

```python
# framework/core/bootstrap/lifespan.py — fragmento AC14
settings = get_settings()
if settings.app.environment == "prod" and not settings.app.log_salt:
    logger.critical("pii: log_salt missing in prod — startup aborted",
                    event_code="pii.log_salt_missing_prod")
    raise ConfigError("AppCfg.log_salt is required when env='prod'")
```

### 5.3 Request-id middleware (AC9)

```python
# framework/api/middleware/request_id.py
import re
import uuid
from starlette.middleware.base import BaseHTTPMiddleware
from framework.utils.logging import bind_correlation_id, clear_contextvars

_VALID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

def validate_correlation_id(header_val: str) -> str:
    """Pure: si header_val matchea regla, retorna tal cual; si no, genera uuid4 hex."""
    if header_val and _VALID.fullmatch(header_val):
        return header_val
    return uuid.uuid4().hex

class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        rid = validate_correlation_id(request.headers.get("X-Request-Id", ""))
        request.state.correlation_id = rid
        bind_correlation_id(rid)
        try:
            response = await call_next(request)
            response.headers["X-Request-Id"] = rid
            return response
        finally:
            clear_contextvars()
```

### 5.4 Convención mount → `state.health` (D3, AC7)

**Sin cambio de signature**. Los providers riesgosos (foundry, blob) siguen este patrón:

```python
# framework/core/bootstrap/providers/foundry_provider.py — fragmento
def mount(self, state):
    state.foundry_client = None  # safe default antes del intento
    state.foundry_client_mini = None
    credential = getattr(state, "credential", None)
    if credential is None:
        logger.warning("foundry: no credential available — client not mounted",
                       event_code="bootstrap.provider_mount_skipped",
                       provider=self.name)
        state.health[self.name] = {"ok": False,
                                   "detail": "foundry mount skipped: no credential"}
        return
    try:
        from agent_framework.foundry import FoundryChatClient
        self._client = FoundryChatClient(...)
        state.foundry_client = self._client
        # ... mini client
        logger.info("foundry: clients mounted",
                    event_code="bootstrap.provider_mounted",
                    provider=self.name)
    except ClientAuthenticationError as exc:
        state.health[self.name] = {
            "ok": False,
            "detail": f"foundry mount failed: authentication error: {exc}",
        }
        logger.error("foundry: mount failed",
                     event_code="bootstrap.provider_mount_failed",
                     provider=self.name,
                     error_type=type(exc).__name__,
                     exc_info=True)
    except Exception as exc:  # noqa: BLE001 - last-resort: provider mount boundary
        state.health[self.name] = {
            "ok": False,
            "detail": f"foundry mount failed: {type(exc).__name__}: {exc}",
        }
        logger.error("foundry: mount failed (unclassified)",
                     event_code="bootstrap.provider_mount_failed",
                     provider=self.name,
                     error_type=type(exc).__name__,
                     exc_info=True)
```

### 5.5 Componente `"migration"` en health (AC10)

```python
# framework/core/bootstrap/lifespan.py — fragmento
_app.state.health = {}  # antes de cualquier provider

if settings.storage.backend == "postgres":
    if settings.storage.postgres_auto_migrate:
        try:
            ensure_database_exists(settings.storage.postgres_dsn)
            rev = run_migrations(settings.storage.postgres_dsn)
            _app.state.health["migration"] = {
                "ok": True,
                "detail": f"head={rev}",
            }
            logger.info("bootstrap: migration applied",
                        event_code="bootstrap.migration_applied",
                        head=rev)
        except Exception as exc:  # noqa: BLE001 - last-resort: migration is fail-loud boundary
            logger.critical("bootstrap: migration failed",
                            event_code="bootstrap.migration_failed",
                            error_type=type(exc).__name__,
                            exc_info=True)
            _app.state.health["migration"] = {
                "ok": False,
                "detail": f"auto-migrate failed: {type(exc).__name__}: {exc}",
            }
    else:
        _app.state.health["migration"] = {
            "ok": True,
            "detail": "skipped (auto_migrate=false)",
        }
        logger.info("bootstrap: migration skipped",
                    event_code="bootstrap.migration_skipped")
```

`/health/readiness` agrega `"migration"` a la lista `critical`.

### 5.6 SSE envelope canónico (AC8, D4)

```python
# framework/api/routers/workflows_router.py — fragmento
from framework.errors import (
    AuthProviderError,
    BusinessRuleError,
    InvalidCredentialsError,
    TransientError,
)

def _classify_for_envelope(exc: Exception, correlation_id: str) -> dict:
    if isinstance(exc, BusinessRuleError):
        return {"type": "error", "content": {
            "error_code": getattr(exc, "error_code", f"business.{type(exc).__name__}"),
            "message": str(exc),
            "retry": False,
            "correlation_id": correlation_id,
        }}
    if isinstance(exc, TransientError):  # incluye AuthProviderError y subclases Foundry
        if isinstance(exc, AuthProviderError):
            return {"type": "error", "content": {
                "error_code": getattr(exc, "error_code", f"auth.{type(exc).__name__}"),
                "message": "Authentication provider unavailable.",
                "retry": True,
                "correlation_id": correlation_id,
            }}
        return {"type": "error", "content": {
            "error_code": getattr(exc, "error_code", f"transient.{type(exc).__name__}"),
            "message": str(exc),
            "retry": True,
            "correlation_id": correlation_id,
        }}
    if isinstance(exc, InvalidCredentialsError):
        return {"type": "error", "content": {
            "error_code": getattr(exc, "error_code", f"auth.{type(exc).__name__}"),
            "message": "Invalid credentials.",
            "retry": False,
            "correlation_id": correlation_id,
        }}
    return {"type": "error", "content": {
        "error_code": "internal",
        "message": f"Internal error. Reference: {correlation_id}",
        "retry": False,
        "correlation_id": correlation_id,
    }}
```

### 5.7 Handlers globales HTTP (AC15)

```python
# framework/api/error_handlers.py
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from framework.errors import (
    AuthProviderError,
    BusinessRuleError,
    DataCorruptionError,
    InvalidCredentialsError,
    AppError,
    ProgrammerError,
    TransientError,
)
from framework.utils.logging import get_logger

logger = get_logger()

_STATUS_MAP: dict[type[AppError], int] = {
    BusinessRuleError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    InvalidCredentialsError: status.HTTP_401_UNAUTHORIZED,
    AuthProviderError: status.HTTP_503_SERVICE_UNAVAILABLE,
    TransientError: status.HTTP_503_SERVICE_UNAVAILABLE,
    DataCorruptionError: status.HTTP_409_CONFLICT,
    ProgrammerError: status.HTTP_500_INTERNAL_SERVER_ERROR,
}

def _resolve_status(exc: AppError) -> int:
    # Buscar por MRO; primer match gana
    for cls in type(exc).__mro__:
        if cls in _STATUS_MAP:
            return _STATUS_MAP[cls]
    return status.HTTP_500_INTERNAL_SERVER_ERROR

def _resolve_error_code(exc: AppError) -> str:
    if hasattr(exc, "error_code"):
        return exc.error_code
    if isinstance(exc, BusinessRuleError):
        return f"business.{type(exc).__name__}"
    if isinstance(exc, AuthProviderError):
        return f"auth.{type(exc).__name__}"
    if isinstance(exc, InvalidCredentialsError):
        return f"auth.{type(exc).__name__}"
    if isinstance(exc, TransientError):
        return f"transient.{type(exc).__name__}"
    if isinstance(exc, DataCorruptionError):
        return f"data.{type(exc).__name__}"
    return "internal"

def _is_retriable(exc: AppError) -> bool:
    return isinstance(exc, TransientError)

def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _miluca(request: Request, exc: AppError) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", "")
        http_status = _resolve_status(exc)
        if http_status >= 500:
            logger.critical("http: miluca error 5xx",
                            event_code="http.error_envelope_emitted",
                            error_type=type(exc).__name__,
                            exc_info=True)
        else:
            logger.warning("http: miluca error",
                           event_code="http.error_envelope_emitted",
                           error_type=type(exc).__name__)
        return JSONResponse(
            status_code=http_status,
            content={
                "error_code": _resolve_error_code(exc),
                "message": str(exc) or type(exc).__name__,
                "retry": _is_retriable(exc),
                "correlation_id": correlation_id,
            },
            headers={"X-Request-Id": correlation_id} if correlation_id else None,
        )

    @app.exception_handler(HTTPException)
    async def _http_exc(request: Request, exc: HTTPException) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", "")
        body = {"detail": exc.detail, "correlation_id": correlation_id}
        return JSONResponse(status_code=exc.status_code, content=body,
                            headers={"X-Request-Id": correlation_id} if correlation_id else None)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", "")
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": exc.errors(), "correlation_id": correlation_id},
            headers={"X-Request-Id": correlation_id} if correlation_id else None,
        )
```

## 6. Criterios de aceptación

### AC1 — Ruff detecta blind except

```gherkin
Given backend/pyproject.toml tiene "BLE" en tool.ruff.lint.select
When un dev agrega `except Exception` sin `# noqa: BLE001` justificado
Then `uv run ruff check .` (desde backend/) falla con código BLE001
```

### AC2 — Foundry errors clasificados

```gherkin
Given classify_foundry_exception se invoca con HttpResponseError status_code=429
Then retorna FoundryRateLimitError (instancia de TransientError)

Given classify_foundry_exception se invoca con ClientAuthenticationError
Then retorna FoundryAuthError (instancia de ConfigError, NO de InvalidCredentialsError ni AuthProviderError)
And el handler global lo mapea a HTTP 500 con log critical (config bug del backend)

Given classify_foundry_exception se invoca con ZeroDivisionError
Then retorna None (no clasifica bugs)
```

### AC3 — Payload incompatible no devuelve éxito silencioso (cubierto por feature consumidor)

Este AC vive en `analisis-pdf-bcp-visa@0.1.4`; aquí solo se exporta `DataCorruptionError` para que el feature lo use.

### AC4 — Logs no contienen `user_id` raw ni `blob_path` completo

```gherkin
Given un módulo importa hash_user_id y redact_blob_path
When emite logs con identificadores
Then los logs contienen user_id_hash o blob_ref (12 chars hex)
And no contienen el user_id o blob_path original
```

### AC5 — `BusinessRuleError` genera SSE seguro

```gherkin
Given un workflow lanza PdfParseError(BusinessRuleError)
When la request invoca POST /workflows/{name} y consume el stream
Then el evento SSE "error" tiene error_code prefijo "business."
And message es el str(exc) (mensaje user-facing controlado)
And retry == false
And correlation_id presente en content
And no aparece type(exc).__name__ como `code`
```

### AC6 — Bug inesperado emite envelope `internal` + log critical

```gherkin
Given un workflow lanza ZeroDivisionError (bug no clasificado)
When la request invoca POST /workflows/{name}
Then el evento SSE "error" tiene error_code == "internal"
And message == "Internal error. Reference: <correlation_id>"
And correlation_id presente en content
And no contiene str(exc) ni type(exc).__name__ real
And el servidor loguea workflow.stream_error_internal (critical) con exc_info=True
```

### AC7 — Provider mount failure marca health degraded

```gherkin
Given FoundryProvider.startup() retorna HealthResult(ok=True)
And su mount() lanza ClientAuthenticationError durante la construcción del cliente
When BootRegistry procesa el provider
Then app.state.health["foundry"] = {"ok": False, "detail": "foundry mount failed: ..."}
And state.foundry_client is None
And se emite log bootstrap.provider_mount_failed (error) con provider, error_type, exc_info
And /health/readiness reporta foundry en missing_critical → HTTP 503
```

### AC8 — SSE error envelope no filtra `str(exc)` para errores no clasificados

Cubierto por AC6.

### AC9 — Request-id middleware inyecta `correlation_id`

```gherkin
Given el middleware está montado
When una request llega sin header X-Request-Id
Then se genera un uuid v4 hex como correlation_id
And se incluye en response header X-Request-Id
And request.state.correlation_id == ese valor
And todo log emitido durante la request contiene correlation_id = ese valor

Given una request llega con X-Request-Id válido (8-64 chars [A-Za-z0-9_-])
Then se usa tal cual como correlation_id

Given una request llega con X-Request-Id inválido (muy corto / chars no permitidos)
Then se ignora y se genera uno nuevo
```

### AC10 — Auto-migrate failure no deja readiness verde

```gherkin
Given storage.postgres_auto_migrate == True
And auto-migrate lanza una excepción (DB unreachable, alembic error, etc.)
When el lifespan ejecuta startup
Then app.state.health["migration"].ok == False
And /health/readiness devuelve 503 con "migration" en missing_critical
And /health/liveness sigue respondiendo
And log bootstrap.migration_failed se emite (critical) con error_type y exc_info

Given storage.postgres_auto_migrate == False
When el lifespan ejecuta startup
Then app.state.health["migration"] = {"ok": True, "detail": "skipped (auto_migrate=false)"}
And /health/readiness reporta migration ok=True
And log bootstrap.migration_skipped (info) se emite

Given storage.postgres_auto_migrate == True
And auto-migrate corre exitosamente
Then app.state.health["migration"] = {"ok": True, "detail": "head=<rev>"}
```

### AC11 — `TelemetryCfg` documentado como reservado Fase 2

```gherkin
Given config.py mantiene TelemetryCfg
Then existe docstring/comentario explícito "reservado Fase 2 — exporter pipeline diferido"
And ADR-004 §7 referencia las settings
And ningún provider las consume (verificable por grep)
```

### AC12 — Helpers PII aplicados consistentemente

```gherkin
Given el repo backend/src/framework
When se ejecuta `grep -RnE "logger\.[a-z]+\([^)]*\b(user_id|blob_path|email)\s*=" backend/src/framework`
Then no hay matches (excepto en framework/utils/pii.py y framework/auth/* documentados como acceso interno no-log)
```

Nota: enforcement por grep documentado en `tasks.md`; opcional test programático.

### AC13 — `oauth_resolver` distingue DB transient vs bug

```gherkin
Given oauth_resolver realiza lookup de usuario en DB
When psycopg lanza OperationalError
Then se emite log auth.db_transient (warning)
And la response HTTP es 503 (no 401)

When psycopg lanza IntegrityError o DataError
Then se emite log auth.lookup_bug (critical) con exc_info
And la response HTTP es 500

When se lanza cualquier excepción no clasificada
Then se re-raise (no captura ciega)
And el handler global la convierte en 500 + log critical (vía ProgrammerError o catch-all final)
```

### AC14 — `log_salt` obligatorio en prod (NEW)

```gherkin
Given app.environment == "prod"
And app.log_salt == ""
When el backend inicia
Then startup falla antes de montar routers
And se emite log critical pii.log_salt_missing_prod
And ConfigError es la excepción levantada

Given app.environment == "local" o "dev"
And app.log_salt == ""
When hash_user_id("u1") se invoca por primera vez
Then retorna sha256("u1") hex truncado a 12 chars
And emite warning una vez (pii.salt_missing)
And no falla startup
```

### AC15 — HTTP error envelope canónico (NEW)

```gherkin
Given una request lanza una subclase de AppError
When el global exception handler la procesa
Then la respuesta tiene status apropiado por taxonomía (mapping de §5.7)
And el body contiene {error_code, message, retry, correlation_id}
And el header X-Request-Id coincide con correlation_id

Given una request lanza HTTPException(404, "Not found")
Then la respuesta conserva el shape default FastAPI
And agrega correlation_id al body
And X-Request-Id coincide

Given una request lanza RequestValidationError (422)
Then la respuesta conserva el shape default FastAPI con detail[] estructurado
And agrega correlation_id al body
And X-Request-Id coincide
```

## 7. Validaciones

| Tipo | Mecanismo |
|---|---|
| Pure functions (hash_user_id, redact_blob_path, validate_correlation_id, classify_foundry_exception, _classify_for_envelope) | TDD unit con golden values (ADR-002 Capa 1) |
| Mapping clase → error_code / HTTP status | Golden table parametrizada |
| Middleware | Unit + integration con `TestClient` + assert sobre headers y context |
| Handlers globales HTTP | Integration con `TestClient` + endpoint que `raise AppError` |
| Provider mount→health | Integration con FakeProvider o monkeypatch sobre foundry/blob |
| SSE envelope | Integration con factory falsa que lanza por tipo |
| oauth_resolver classification | Unit con `psycopg` exceptions mockeadas |
| Auto-migrate health | Integration con DSN inválido controlado |
| Ruff BLE | `uv run ruff check backend/` debe pasar; CI lo enforza |
| PII consistency | Grep documentado en `tasks.md`; opcional test programático |

## 8. Errores esperados

| Error | Clase | HTTP | Comportamiento |
|---|---|---|---|
| `InvalidExternalTokenError` (token expirado/aud/firma) | `InvalidCredentialsError` (vía D6) | 401 | log `auth.token_rejected` warning |
| `EmailNotVerifiedError` | `InvalidCredentialsError` (vía D6) | 401 o 403 según endpoint | log `auth.email_not_verified` warning |
| `JWKSFetchError` | `AuthProviderError` (vía D6) | 503 | log `auth.jwks_fetch_failed` warning |
| `psycopg.OperationalError` en oauth_resolver | re-raise → handler global 503 | 503 | log `auth.db_transient` warning |
| `psycopg.IntegrityError` en oauth_resolver | re-raise → handler global 500 | 500 | log `auth.lookup_bug` critical |
| Foundry/Blob mount falla | provider degraded vía `state.health` | 503 (vía readiness) | log `bootstrap.provider_mount_failed` |
| Auto-migrate falla | `health["migration"].ok=False` | 503 (vía readiness) | log `bootstrap.migration_failed` critical |
| `log_salt` vacío en prod | `ConfigError` en startup | startup abort | log `pii.log_salt_missing_prod` critical |
| Workflow node lanza `BusinessRuleError` | `BusinessRuleError` | 200 SSE | event con `error_code: business.*` |
| Workflow node lanza otra cosa | re-raise / wrap | 200 SSE | event con `error_code: internal` + log critical |

## 9. Golden data / escenarios ejecutables

### `hash_user_id`

```python
# Con salt vacío (D2 default):
assert hash_user_id("00000000-0000-0000-0000-000000000001") == "<sha256[:12] golden>"
# Con salt configurado:
# monkeypatch settings.app.log_salt = "test-salt"
assert hash_user_id("00000000-0000-0000-0000-000000000001") == "<distinct golden>"
```

### `redact_blob_path`

```python
assert redact_blob_path("users/abc/2026-05/statement.pdf") == "<sha256[:12] golden>"
```

### `validate_correlation_id`

```python
assert validate_correlation_id("") != ""  # genera uuid
assert re.fullmatch(r"[0-9a-f]{32}", validate_correlation_id(""))
assert validate_correlation_id("ab") != "ab"  # too short → regenerated
assert validate_correlation_id("valid_id_123") == "valid_id_123"
assert validate_correlation_id("abc-DEF_123-XYZ_456") == "abc-DEF_123-XYZ_456"
assert validate_correlation_id("a" * 65) != "a" * 65  # too long
assert validate_correlation_id("inv@lid!") != "inv@lid!"  # bad chars
```

### `classify_foundry_exception` (golden cases)

```python
# Cada caso documenta el input y la clase exacta esperada (no isinstance ambiguo)
from azure.core.exceptions import (
    ClientAuthenticationError, HttpResponseError, ServiceRequestError,
)

class _R:  # mock HttpResponseError response
    def __init__(self, code): self.status_code = code

assert isinstance(classify_foundry_exception(HttpResponseError(response=_R(429))),
                  FoundryRateLimitError)
assert isinstance(classify_foundry_exception(HttpResponseError(response=_R(503))),
                  FoundryUnavailableError)
assert isinstance(classify_foundry_exception(HttpResponseError(response=_R(500))),
                  FoundryUnavailableError)
assert isinstance(classify_foundry_exception(ClientAuthenticationError()),
                  FoundryAuthError)
assert isinstance(classify_foundry_exception(ServiceRequestError("timeout")),
                  FoundryUnavailableError)
assert classify_foundry_exception(ZeroDivisionError()) is None
assert classify_foundry_exception(ValueError("bad input")) is None
```

### Mapping clase → HTTP status (golden table)

```python
import pytest
from framework.errors import (
    BusinessRuleError, TransientError, AuthProviderError,
    InvalidCredentialsError, DataCorruptionError, ProgrammerError,
)
from framework.api.error_handlers import _resolve_status

@pytest.mark.parametrize("exc,expected", [
    (BusinessRuleError("x"), 422),
    (TransientError("x"), 503),
    (AuthProviderError("x"), 503),
    (InvalidCredentialsError("x"), 401),
    (DataCorruptionError("x"), 409),
    (ProgrammerError("x"), 500),
])
def test_status_mapping(exc, expected):
    assert _resolve_status(exc) == expected
```

### Provider mount → health (test con monkeypatch sobre FoundryProvider)

```python
# tests/integration/framework/test_bootstrap_mount_failure.py
def test_foundry_mount_failure_marks_health_degraded(monkeypatch, app):
    # Forzar que la construcción del FoundryChatClient lance
    monkeypatch.setattr(
        "agent_framework.foundry.FoundryChatClient",
        lambda **kw: (_ for _ in ()).throw(ClientAuthenticationError("bad")),
    )
    # Boot lifespan
    with TestClient(app) as client:
        response = client.get("/health/readiness")
    assert response.status_code == 503
    body = response.json()
    assert "foundry" in body["missing_critical"]
    assert app.state.health["foundry"]["ok"] is False
    assert app.state.foundry_client is None
```

## 10. Validaciones — TDD vs Integration (tabla canónica)

| Pieza | Tipo de test | Estrategia | Test file |
|---|---|---|---|
| `classify_foundry_exception` | Unit puro | TDD + golden cases (ADR-002) | `tests/unit/framework/foundry/test_errors.py` |
| `hash_user_id`, `redact_blob_path` | Unit puro | TDD + golden values | `tests/unit/framework/test_pii.py` |
| `validate_correlation_id` | Unit puro | TDD + golden cases | `tests/unit/framework/api/test_correlation_id.py` |
| Mapping clase → error_code | Unit puro | Golden table parametrizada | `tests/unit/framework/test_error_codes.py` |
| Mapping clase → HTTP status | Unit puro | Golden table parametrizada | mismo file |
| Jerarquía AppError (isinstance) | Unit puro | Golden cases | `tests/unit/framework/test_errors.py` |
| Request-id middleware | Integration | TestClient + assertion en header/contextvars/state | `tests/integration/framework/test_correlation_middleware.py` |
| Exception handlers HTTP | Integration | TestClient + endpoint que `raise AppError`/`HTTPException`/`RequestValidationError` | `tests/integration/framework/test_error_handlers.py` |
| SSE envelope error shape | Integration | TestClient + workflow stub que falla por tipo | `tests/integration/framework/test_sse_error_envelope.py` |
| Provider mount failure (foundry/blob) | Integration | Lifespan + monkeypatch sobre FoundryChatClient/BlobServiceClient | `tests/integration/framework/test_bootstrap_mount_failure.py` |
| Auto-migrate health (3 casos AC10) | Integration | Stub que raises en `run_migrations`; toggle `postgres_auto_migrate` | `tests/integration/framework/test_migration_health.py` |
| `oauth_resolver` clasificación | Unit | Mock `psycopg` exceptions en `_resolve_user_id_sync` + `MagicMock(_users_repo)` | `tests/unit/auth/test_oauth_resolver.py` (sección "T2.7 — oauth_resolver classification", reusa fixtures de auth flows pre-existentes) |
| `log_salt` enforcement prod (AC14) | Integration | Boot con `env="prod"` + `log_salt=""` → expect `ConfigError` | `tests/integration/framework/test_log_salt_enforcement.py` |
| Ruff BLE (AC1) | Static | `uv run ruff check backend/` debe pasar | n/a |
| PII grep (AC12) | Static / opcional test programático | Comando reproducible en `tasks.md` | `tests/integration/framework/test_pii_enforcement.py` (opcional) |

**Política TDD** (ADR-002): todas las funciones puras de §5.2/§5.3 + classifier Foundry tienen test con golden value escrito **antes** del código.

## 11. Decisiones cerradas

| D-id | Decisión | Justificación | Versión |
|---|---|---|---|
| D1 | Bases (8 clases) en `framework/errors.py` incluyendo `ConfigError(ProgrammerError)` anticipado para AC14 PR 2. Errores Foundry y `classify_foundry_exception()` puro en `framework/foundry/errors.py`. Errores del feature consumidor en su propio feature. | Separa 401 (credenciales malas) de 503 (proveedor caído). Evita colisión con `psycopg.IntegrityError`. Classifier vive una vez y todo feature consumidor lo invoca explícitamente. `ConfigError` evita doble taxonomía cuando lifespan valide config. | spec@0.1.0, ADR-004 |
| D2 | Reutilizar `AppCfg.environment` (ya existe) + agregar `AppCfg.log_salt: str = ""`. Fail-fast en `environment == "prod"` si salt vacío; warning una vez por proceso en `local`/`dev`. Sin rotación automática. | Postura de privacidad del proyecto incompatible con fail-open silencioso de PII en prod. Rotación rompe correlación histórica (intencional). No renombrar `environment` para evitar breaking change en TOMLs y consumidores. | spec@0.1.0, ADR-004 |
| D3 | `BaseProvider.mount()` **mantiene signature actual**. Los providers cuyo mount puede fallar (foundry, blob) mutan `state.health[self.name]` inline y emiten `bootstrap.provider_mount_failed`. | Cero cambio en `BaseProvider`/`BootRegistry`. Solo 2 providers necesitan la convención; abstraer ahora sería over-engineering. Reversible. | spec@0.1.0, ADR-004 |
| D4 | SSE error envelope único `{type, content: {error_code, message, retry, correlation_id}}`. Sin campo `code` legacy. | Verificado: ningún consumidor del SSE existe hoy (frontend usa polling — `analysis.service.ts`). Mantener campo deprecated agrega complejidad sin proteger a nadie. | spec@0.1.0, ADR-004 |
| D5 | Conteo fáctico de `except Exception` del feature `analisis-pdf-bcp-visa` por grep reproducible — diferido a `analisis-pdf-bcp-visa@0.1.4`. | El feature consumidor fija su scope con datos reales, no con el número narrativo de la historia. | (diferida; queda fuera de scope) |
| D6 | Reconciliación con `framework/auth/external_validators.py`: `InvalidExternalTokenError(InvalidCredentialsError)`, `EmailNotVerifiedError(InvalidCredentialsError)`, `JWKSFetchError(AuthProviderError)`. `RuntimeError("test_resolver upsert returned no row")` → `DataCorruptionError`. | Backward compat: nombres específicos del dominio auth se conservan. Handler global usa `isinstance` contra la base. | spec@0.1.0, ADR-004 |
| D7 | **`AppError` reemplaza `MilucaError` como raíz de taxonomía** (rename PATCH). Toda subclase (BusinessRuleError, TransientError, AuthProviderError, InvalidCredentialsError, DataCorruptionError, ProgrammerError, ConfigError) hereda de `AppError`. Handler global registrado como `app.add_exception_handler(AppError, ...)`. Boundary pattern `except AppError: raise` (oauth_resolver T2.16). Sin alias backward-compat. | Lenguaje ubicuo técnico: "AppError" describe el concepto (error tipado de aplicación). "MilucaError" mezclaba branding del producto con contrato técnico. Cambio sin impacto funcional: HTTP status, error_code values de subclases, retry, envelope shape, log routing IDÉNTICOS. Default literal `AppError.error_code = "miluca.unknown"` PRESERVADO por ser valor de contrato externo (consumidores podrían filtrar por este string). | spec@0.1.3, ADR-004 §D7 |

## 12. Riesgos conocidos

| Riesgo | Mitigación |
|---|---|
| Habilitar Ruff `BLE` rompe lint de 14 puntos en framework + ~10 en app | `per-file-ignores` time-boxed con TODO; refactor incremental dentro de este feature |
| `AppCfg.environment` con default `"local"` no protege automáticamente en prod | Fail-fast en startup mitiga; `config/sample.toml` documenta requerimiento prod explícitamente |
| Tests de boundaries de bootstrap requieren mocks complejos | Política §2.6 ADR-004: tests deseables, no obligatorios; justificación inline si no se cubre |
| `hash_user_id` sin salt en dev emite warning ruidoso | Aceptado; fuerza configuración consciente; documentar en `config/sample.toml` |
| OTel pasivo solo funciona si la lib está instalada | Aceptado; `_add_otel_context` ya tiene `except ImportError` |
| `postgres_auto_migrate=False` no detecta schema drift | Documentado en CONTEXT.md / ADR-004 §9; drift-check explícito diferido a `framework-base@0.2.0` |
| Rotación manual de `log_salt` rompe correlación histórica | Aceptado; operación intencional; documentar en runbook futuro (no requiere ADR separado) |
| Refactor de `external_validators` afecta imports en tests existentes | Herencia preserva clases; sin renombres; tests existentes pasan sin tocar |
| `redact_blob_path` con URL que incluye SAS query string (`?sig=...&se=...`) puede dejar pasar el token completo a logs | **Future**: añadir strip de query string en `redact_blob_path` antes de aplicar el patrón. PR 1 implementa redacción path-only; no se identificó uso actual con SAS en logs, pero queda como future hardening. |
| HTTPException 429 (no `AppError`) marca `retry=false` en envelope porque `_http_exception_handler` deriva `retry` de `status >= 500` | **Future**: extender mapeo de retry para incluir 429 (Too Many Requests) como retriable, consistente con `FoundryRateLimitError`. Edge case: solo aplica si código upstream lanza `HTTPException(429)` directo en lugar de un `AppError`. |

## 13. Evidencia requerida

- `uv run ruff check backend/` pasa con `BLE` habilitado (output adjunto en `evidencias/`).
- `uv run pytest backend/tests/unit/framework/ backend/tests/integration/framework/` pasa (output adjunto).
- Muestra de log antes/después: identificadores `user_id`/`blob_path` reemplazados por hash/ref.
- Snapshot de `/health/readiness` con provider Foundry mount-failed (degraded path).
- Snapshot de `/health/readiness` con `postgres_auto_migrate=False` (skipped path).
- Snapshot de respuesta HTTP 503 con shape canónico `{error_code, message, retry, correlation_id}`.
- Snapshot de SSE event `error` con `error_code: internal` + `correlation_id`.
- Lista de `# noqa: BLE001` restantes con justificación inline.
- Output del grep AC12 con 0 matches en `framework/`.
- Output del grep `event_code` para confirmar uso del campo aditivo en código framework.
- Evidencia AC14: boot con `env=prod` + `log_salt=""` aborta startup; boot con `env=local` + `log_salt=""` arranca con warning.

## 14. Resultado de grilling

- **Skills aplicados**: `grill-me` durante el chat previo (validación del scope ampliado de PR 3, primera ronda de decisiones); `grill-with-docs` en chat de aprobación (11 ramas críticas + CONTEXT.md update inline).

- **Observaciones del grill-with-docs**:

  1. **Catálogo eventos canónicos** — rename de `event` string a snake_case era destructivo. Resolución: `event_code` aditivo (campo nuevo), preserva `event` humano.
  2. **`AuthProviderError` ambiguo** — mezclaba "proveedor caído" (503) con "credenciales malas" (401). Resolución: separar en `AuthProviderError(TransientError)` + `InvalidCredentialsError(AppError)`; renombrar `BusinessError→BusinessRuleError` y `DataIntegrityError→DataCorruptionError` para evitar colisión con `psycopg.IntegrityError`.
  3. **`log_salt` fail-open en prod** — postura de privacidad incompatible. Resolución: agregar `AppCfg.environment` + fail-fast en prod; AC14 nuevo.
  4. **SSE envelope con `code` legacy transicional** — verificación FE reveló que no hay consumidor (`analysis.service.ts` usa polling). Resolución: envelope clean sin legacy + `correlation_id` agregado; H-1 eliminado; T3.7 eliminada.
  5. **AC10 ambiguo** sobre fallar readiness — resolución: A.1+B.2 (503 si falla, `skipped` explícito si desactivado, drift-check diferido).
  6. **D3 cambio de signature `mount() -> HealthResult | None`** era over-engineering — resolución: mutar `state.health[self.name]` inline desde el propio mount; sin cambio en `BaseProvider`/`BootRegistry`.
  7. **`FoundryRateLimitError` sin home claro** — resolución: módulo `framework/foundry/errors.py` con classifier puro `classify_foundry_exception()` que cada consumer invoca explícitamente.
  8. **`correlation_id` solo en header HTTP** — resolución: agregar al body de errores; AC15 nuevo (HTTP envelope canónico para AppError + adendo a HTTPException/422).
  9. **Jerarquía paralela con `external_validators`** — resolución: D6 (herencia). `InvalidExternalTokenError(InvalidCredentialsError)`, `EmailNotVerifiedError(InvalidCredentialsError)`, `JWKSFetchError(AuthProviderError)`.
  10. **TDD vs integration sin tabla canónica** — resolución: §10 con paths sugeridos por pieza.
  11. **CONTEXT.md desactualizado** — resolución: sub-sección nueva "Errores y observabilidad" + fila ADR-004 en §5; aplicado inline durante el grilling.

- **Cambios realizados sobre el draft inicial**:

  - Taxonomía: 6 clases base + 3 Foundry tipadas (vs 6 originales sin Foundry).
  - 2 ACs nuevos (AC14 log_salt prod, AC15 HTTP envelope).
  - 1 decisión nueva (D6 reconciliación external_validators).
  - 1 hallazgo eliminado (H-1 SSE coordination).
  - 1 task eliminada (T3.7).
  - Sección §10 nueva (TDD vs integration).
  - SSE envelope simplificado (sin `code` legacy).
  - `AppCfg.environment` nuevo.

- **Cross-references contra código real**:
  - `frontend/src/app/services/analysis.service.ts` confirmó polling (no SSE consumer).
  - `framework/core/bootstrap/lifespan.py:66` confirmó silent catch que motiva AC10.
  - `framework/core/bootstrap/providers/foundry_provider.py:94` y `blob_provider.py:113` confirmaron mount silent fail que motiva AC7.
  - `framework/auth/external_validators.py:66-130` confirmó jerarquía pre-existente que motiva D6.
  - `framework/api/server.py` confirmó ausencia de handlers globales (motiva AC15).
  - `backend/pyproject.toml` confirmó ausencia de `BLE` en `select` (motiva AC1).

- **Pendiente**: ninguno bloqueante. Spec listo para `approved`. Plan y tasks ajustados en consecuencia.

- **Rubber-duck post-PR1 #1 (walkthrough sistemático de 10 áreas)**:

  Después de implementar PR 1 (errors.py + foundry/errors.py + pii.py + middleware + error_handlers + 89 tests verdes), se hizo doble verificación con rubber-duck. Hallazgos:

  - **BUG-1 (fixed PR 1)**: `FoundryUnavailableError(AuthProviderError)` era semánticamente incorrecto. Foundry es servicio AI/ML, no proveedor de identidad. Resolución: cambiar a `FoundryUnavailableError(TransientError)`. Test actualizado para asegurar que NO hereda de `AuthProviderError`.
  - **BUG-2 (fixed PR 1)**: `_app_error_handler` routing de log levels por `status >= 500` causaba que `TransientError` (timeouts esperados, 503) emitiera `critical+exc_info` en cada falla transitoria. Resolución: refactor a routing por tipo (`ProgrammerError`/`DataCorruptionError` → critical; `TransientError` → warning; `InvalidCredentialsError`/`BusinessRuleError` → info). Test integration nuevo con `caplog` previene regresión.
  - **CONCERN-1 (fixed PR 1)**: implementación añadió `ConfigError(ProgrammerError)` (8va clase) anticipando AC14 en PR 2, pero spec/ADR decían "7 clases". Resolución: D1 ampliada documentada en §5.1, §11 tabla D-1, ADR §1 y tabla D-1 del ADR.
  - **CONCERN-2 (deferred — documented §12)**: `redact_blob_path` puede leak SAS token en query string.
  - **CONCERN-3 (fixed PR 1)**: test `test_warn_if_salt_missing_emits_once_per_process` solo verificaba sentinel, no el log emitido. Resolución: assertion adicional con `structlog.testing.capture_logs` para confirmar `event_code="pii.salt_missing"`.
  - **CONCERN-4 (deferred — documented §12)**: `_http_exception_handler` deriva `retry` de status (HTTPException 429 marca `retry=false`).

- **Rubber-duck post-PR1 #2 (verificación de DoD + consistencia inter-doc)**:

  Tras aplicar rubber-duck #1 se hizo una segunda pasada validando estados de artefactos, alineación spec/código/ADR/CONTEXT y completitud de DoD PR 1. Hallazgos:

  - **GAP-A (fixed)**: `feature.yaml.status` aún era `approved` post-implementación. Resolución: → `implemented` con notes sobre rubber-duck #1/#2.
  - **GAP-B (fixed)**: `tasks.md` T1.1–T1.15 tenían estado `todo` aunque ejecutados. Resolución: actualizados a `done` con evidencia real por task.
  - **GAP-C (fixed)**: contradicción spec ⇄ código ⇄ tasks sobre `FoundryAuthError` parent class. Spec decía `AuthProviderError` (503), código y tasks decían `InvalidCredentialsError` (401). Análisis semántico: la credencial rechazada es la **app identity del backend** (MI/SP), no del usuario → ninguna era correcta. Resolución unánime: `FoundryAuthError(ConfigError)` → 500 + log critical. Actualizado en código (`foundry/errors.py`), 4 tests (`test_errors.py` foundry, `test_error_handlers.py`, `test_error_codes.py`, `error_handlers.py` docstring), spec §5.1+§5.2+§5.5 AC2, ADR-004 §1+§4 tabla, CONTEXT.md, tasks.md T1.7, plan.md.
  - **GAP-D (fixed)**: T1.9 pedía documentar `log_salt` en `config/sample.toml` y no estaba. Resolución: añadido bloque comentado con explicación prod-mandatory + referencia ADR-004 §1 + AC14.
  - **GAP-E (fixed)**: tasks.md DoD PR 1 listaba **AC14 cubierto**, pero T1.9 sólo añade el campo `log_salt`; la validación `raise ConfigError` está en T2.4 (PR 2). Resolución: reclassificado como **AC14 parcial PR 1 / full PR 2**.
  - **GAP-F (documented)**: `oauth_resolver.py:147` tiene `# noqa: BLE001` inline **y** entrada en `per-file-ignores` (redundante). T2.7 PR 2 refactoriza completamente; la entrada per-file-ignore se elimina ahí.
  - **GAP-G (fixed)**: no existía `FEATURES/observability-and-error-handling/evidencias/`. Resolución: creado `evidencias/pr1/` con `pytest_full_suite.txt` (208/0/0), `ruff_ble_framework.txt` (clean), `grep_except_exception_baseline.txt` (14 ocurrencias, baseline para PR 2/3), `pytest_framework_verbose.txt`.

- **Rubber-duck post-PR1 #3 (consistencia inter-doc fina)**:

  Tras aplicar #2 se hizo una tercera pasada buscando residuos del GAP-C en tablas/escenarios secundarios:

  - **GAP-H (fixed)**: spec.md §5.5 AC2 escenario gherkin decía `(instancia de AuthProviderError)`. Resolución: → `(instancia de ConfigError, NO de InvalidCredentialsError ni AuthProviderError)` + nota explícita sobre mapeo 500.
  - **GAP-I (fixed)**: ADR-004 §4 tabla decía `FoundryAuthError(AuthProviderError) | 503 | warning operacional`. Resolución: → `FoundryAuthError(ConfigError) | 500 | log critical foundry.auth_failed`.
  - **GAP-J (fixed)**: CONTEXT.md §2 fila `classify_foundry_exception` mencionaba subclases sin status. Resolución: enriquecido con status mapping explícito y nota GAP-C.
  - **GAP-K (fixed)**: plan.md tenía 3 menciones de "7 clases base" (sección 1, tabla §3, sección §4 paso 1). Resolución: actualizadas a "8 clases base con `ConfigError`".

  Verificaciones que SÍ están consistentes (no requieren cambio):
  - spec.md líneas 425/441/497 `if isinstance(exc, AuthProviderError)` / `InvalidCredentialsError` en `_classify_for_envelope` y `_error_code_for` — siguen válidos: clasifican errores genéricos no-Foundry (ej. JWKS down → `JWKSFetchError(AuthProviderError)` → 503; `InvalidExternalTokenError(InvalidCredentialsError)` → 401). El handler global sigue diferenciando por jerarquía MRO correctamente.
  - spec.md línea 819 `assert isinstance(... ClientAuthenticationError(), FoundryAuthError)` — válido: solo afirma identidad del classifier, no parent.
