# ADR-004 — Observabilidad y manejo de excepciones cross-feature

- **Status**: accepted
- **Date**: 2026-05-16
- **Accepted-on**: 2026-05-16 (post `observability-and-error-handling@0.1.0` released)
- **Decision-makers**: jesus (owner), surgido del audit cross-feature post-`analisis-pdf-bcp-visa@v0.1.3`
- **Trigger**: el audit identificó que la observabilidad runtime mejoró con logs estructurados del workflow, pero el proyecto no tiene política transversal de logging, taxonomía de errores, PII redaction, severities ni reglas de degradación de health. Cada feature inventa su propio patrón, los `except Exception` mezclan bugs con errores de negocio, y los `# noqa: BLE001` actuales son decorativos (Ruff `BLE` no está en `select`).
- **Bump derivado**: nuevo feature `observability-and-error-handling@v0.1.0` (implementa la capability) + `analisis-pdf-bcp-visa@v0.1.4` (PATCH — consume la capability).

## Contexto

Durante la validación de `analisis-pdf-bcp-visa@v0.1.3` se detectaron 8 problemas (P1–P8) que comparten causa raíz: **ausencia de política transversal**. La ampliación de la auditoría a `backend/src/framework/` confirmó que el mismo patrón existe en framework:

- 14 ocurrencias de `except Exception` en framework (10 archivos), de las cuales **3 son críticas**:
  - `providers/foundry_provider.py:94` y `providers/blob_provider.py:113` — `mount()` falla pero `app.state.health[name]` quedó `ok=True` en `startup()` → readiness verde con client `None` (inconsistencia P2 trasladada al framework).
  - `api/routers/workflows_router.py:72` — SSE emite `{"message": str(exc), "code": type(exc).__name__}` al cliente sin clasificar y sin filtrar internos (P1 expuesto en el wire).
  - `auth/oauth_resolver.py:147` — convierte **cualquier** excepción de DB en `401 user lookup failed` (incluido bugs de programación) → P1 en framework.
- `framework/utils/logging.py` ya tiene `structlog` configurado con `_add_otel_context` pasivo y helper `bind_correlation_id()`, pero **ningún middleware lo invoca** → infraestructura inerte.
- `framework/config.py::TelemetryCfg` declara `otel_*` settings que ningún provider consume → dead config.
- `pyproject.toml` Ruff: `select = ["E","F","I","W","ERA"]` — `BLE` ausente.

El riesgo real no es que los errores estén silenciados — es que errores de naturaleza distinta (PDF corrupto, Foundry 429, token expirado, DB caída, bug de código, payload incompatible) terminan en el mismo bucket `status=failed` sin señal operacional clara, y datos sensibles (`user_id`, `blob_path`, `email`) pueden filtrarse a logs.

## Decisión

Adoptar una política transversal **KISS** en 9 dominios. La política se implementa en `observability-and-error-handling@v0.1.0` (framework-side) y se consume por todos los features (`analisis-pdf-bcp-visa@v0.1.4` es el primer adopter forzoso por proximidad al hallazgo).

### 1. Taxonomía de errores

**Clases base** viven en `backend/src/framework/errors.py`:

```python
class AppError(Exception):
    """Base para errores esperados de aplicación."""

class BusinessRuleError(AppError):
    """Error esperado de dominio o user input (PDF corrupto, payload no soportado). HTTP 400/409/422."""

class TransientError(AppError):
    """Error recuperable. HTTP 503 o retry interno."""

class AuthProviderError(TransientError):
    """Proveedor externo de auth (Google/MS JWKS) no disponible o inconsistente. HTTP 503."""

class InvalidCredentialsError(AppError):
    """Token externo inválido, expirado, mal firmado, audiencia incorrecta o usuario no federado. HTTP 401."""

class DataCorruptionError(AppError):
    """Dato persistido incompatible con la lógica actual. HTTP 409/500 según endpoint.

    Distinto de psycopg.IntegrityError (que es violación de constraint a nivel DB)."""

class ProgrammerError(AppError):
    """Bug de código (invariante violado, branch imposible alcanzado). HTTP 500 + log critical."""

class ConfigError(ProgrammerError):
    """Configuración inválida en startup (AppCfg incompleto/incoherente). HTTP 500 + log critical.

    D1 ampliada post rubber-duck PR 1: anticipado para `lifespan.py` AC14 en PR 2.
    Hereda de `ProgrammerError` porque un AppCfg inválido es bug de despliegue,
    no falla transitoria — debe abortar startup, no reintentar.
    """
```

Total: **8 clases base** (D1 ampliada).

**Subclases concretas Foundry** viven en `backend/src/framework/foundry/errors.py` con un classifier puro (D1):

```python
# framework/foundry/errors.py
from framework.errors import AuthProviderError, TransientError

class FoundryRateLimitError(TransientError): ...
class FoundryUnavailableError(TransientError): ...
class FoundryAuthError(ConfigError): ...  # GAP-C rubber-duck #2: hereda ConfigError, no AuthProviderError

def classify_foundry_exception(exc: Exception) -> "AppError | None":
    # HttpResponseError 429              -> FoundryRateLimitError
    # HttpResponseError 5xx              -> FoundryUnavailableError
    # ClientAuthenticationError          -> FoundryAuthError
    # ServiceRequestError / timeout      -> FoundryUnavailableError
    # unknown                            -> None
    ...
```

**Subclases concretas del feature consumidor** (`PdfParseError`, `PdfTooLargeError`, etc.) viven en el feature (ej. `app/analysis/errors.py`), no en framework. Heredan de la base apropiada (`BusinessRuleError`).

**Reconciliación con `framework/auth/external_validators.py` (D6)**: la jerarquía pre-existente (`InvalidExternalTokenError`, `JWKSFetchError`, `EmailNotVerifiedError`) se conserva por backward compatibility, pero pasa a heredar de las nuevas bases para que el handler global pueda clasificar por `isinstance` contra la base sin perder la semántica específica:

```python
# framework/auth/external_validators.py (post-feature)
class InvalidExternalTokenError(InvalidCredentialsError): ...
class EmailNotVerifiedError(InvalidCredentialsError): ...
class JWKSFetchError(AuthProviderError): ...
```

**Mapeo inicial obligatorio**:

| Fuente | Error externo | Clase AppError | HTTP | Comportamiento |
|---|---|---|---|---|
| Extractor | PDF corrupto/no parseable | `BusinessRuleError` / `PdfParseError` | 422 | log `analysis.step_failed` warning |
| Extractor | PDF demasiado grande | `BusinessRuleError` / `PdfTooLargeError` | 413 | log warning |
| Categorizer | Foundry `HttpResponseError(429)` | `FoundryRateLimitError(TransientError)` | 503 | retry/backoff o `failed_transient` |
| Categorizer | Foundry `HttpResponseError(5xx)`, `ServiceRequestError` | `FoundryUnavailableError(TransientError)` | 503 | retry/backoff |
| Categorizer | `ClientAuthenticationError` | `FoundryAuthError(ConfigError)` | 500 | log critical `foundry.auth_failed` — config bug del backend, no falla del usuario |
| OAuth resolver | JWT inválido / expirado / aud mismatch | `InvalidExternalTokenError(InvalidCredentialsError)` | 401 | log `auth.token_rejected` warning |
| OAuth resolver | JWKS fetch fail sin cache | `JWKSFetchError(AuthProviderError)` | 503 | log `auth.jwks_fetch_failed` warning |
| OAuth resolver | `psycopg.OperationalError` (DB caída) | re-raise / `TransientError` | 503 | log `auth.db_transient` warning |
| OAuth resolver | `psycopg.IntegrityError`/`DataError` | re-raise / `ProgrammerError` | 500 | log `auth.lookup_bug` critical (exc_info=True) |
| Routes | Payload analysis incompatible | `DataCorruptionError` | 409 | `requires_reanalysis` |
| Workflow | Bug inesperado | `ProgrammerError` (o re-raise) | 500 | log `*.workflow_bug` critical, fail loud |

### 2. Política de `except`

Reglas canónicas (enforced por Ruff `BLE001`, ver §3):

1. No usar `except Exception` salvo en **boundaries explícitos**.
2. **Boundaries permitidos**:
   - Lifespan/bootstrap con graceful degradation.
   - Último recurso para persistir falla del workflow.
   - Adaptadores de librerías externas que re-clasifican explícitamente a una clase de §1.
   - Stream/SSE outer envelope que clasifica antes de emitir al cliente.
3. Todo `except Exception` permitido debe llevar **simultáneamente**:
   - `# noqa: BLE001` con justificación inline real (no decorativa),
   - `logger.exception(...)` o `logger.<level>(..., exc_info=True)`,
   - re-raise, conversión a `AppError`, o actualización explícita de health/SSE envelope.
4. Nunca devolver éxito parcial silencioso si el dato persistido está corrupto.
5. Nunca convertir bugs de programación en errores user-facing normales sin señal operacional (log `critical` + métrica reservada).
6. Tests del boundary son **deseables**; no obligatorios para boundaries de bootstrap que requieren mocks excesivos (justificar inline).

### 3. Structured logging — eventos canónicos

Logger: `structlog` ya configurado en `framework/utils/logging.py` (no se reescribe).

**Catálogo canónico de eventos** vía campo estructurado **`event_code`** (no rename del `event` string original). El campo `event` de structlog queda como mensaje humano para `ConsoleRenderer` local. `event_code` permite agrupación por dashboards / queries futuras sin churn de logs existentes.

Ejemplo:

```python
logger.info(
    "bootstrap: starting miluca backend",   # event humano (legacy preservado)
    event_code="bootstrap.startup_begin",   # event_code canónico estable
    storage_backend=settings.storage.backend,
)
```

**Tabla de `event_code` canónicos** (nombre estable, snake_case con prefijo de dominio):

| Dominio | event_code | Nivel | Cuándo |
|---|---|---|---|
| bootstrap | `bootstrap.startup_begin` | info | Inicio de lifespan |
| bootstrap | `bootstrap.provider_starting` | info | Antes de cada `provider.startup()` |
| bootstrap | `bootstrap.provider_ready` | info | Provider startup OK |
| bootstrap | `bootstrap.provider_degraded` | warning | `HealthResult(ok=False)` con `fail_fast=False` |
| bootstrap | `bootstrap.provider_mount_failed` | error | Provider mount falló y mutó `state.health[self.name]` (§9) |
| bootstrap | `bootstrap.startup_complete` | info | Todos los providers procesados |
| bootstrap | `bootstrap.shutdown_complete` | info | Lifespan teardown OK |
| bootstrap | `bootstrap.migration_failed` | critical | Auto-migrate lanzó (§9) |
| bootstrap | `bootstrap.migration_skipped` | info | `postgres_auto_migrate=False` |
| pii | `pii.salt_missing` | warning | `log_salt` vacío en local/dev (una vez por proceso) |
| pii | `pii.log_salt_missing_prod` | critical | `log_salt` vacío en prod → fail-fast en startup |
| auth | `auth.token_validated` | debug | id_token externo OK |
| auth | `auth.token_rejected` | warning | `InvalidCredentialsError`/`InvalidExternalTokenError` |
| auth | `auth.email_not_verified` | warning | Google `email_verified=false` |
| auth | `auth.db_transient` | warning | `psycopg.OperationalError` en lookup → 503 |
| auth | `auth.lookup_bug` | critical | Excepción no clasificada en lookup → 500 |
| auth | `auth.jwks_fetch_failed` | warning | Fetch falló, sirviendo stale o levantando `JWKSFetchError` |
| workflow | `workflow.factory_loaded` | info | `WorkflowProvider` cargó una factory |
| workflow | `workflow.stream_started` | info | SSE stream abierto |
| workflow | `workflow.stream_error_business` | warning | Cliente recibe mensaje user-facing |
| workflow | `workflow.stream_error_transient` | warning | Cliente recibe `retry=true` |
| workflow | `workflow.stream_error_auth` | warning | Cliente recibe `error_code: auth.*` |
| workflow | `workflow.stream_error_internal` | critical | Cliente recibe `internal`; servidor loguea exc completa |
| workflow | `workflow.stream_completed` | info | SSE stream cerró normal |
| http | `http.error_envelope_emitted` | debug | Handler global emitió envelope para AppError |
| analysis | `analysis.workflow_started` | info | Inicio de análisis |
| analysis | `analysis.step_started` | info | Inicio de extractor/categorizer |
| analysis | `analysis.step_completed` | info | Step OK |
| analysis | `analysis.step_failed` | warning/error | Step falla (nivel según clase de error) |
| analysis | `analysis.retry_scheduled` | warning | `TransientError` con retry |
| analysis | `analysis.workflow_completed` | info | Análisis completo |
| analysis | `analysis.workflow_failed` | error | Falla esperada persistida |
| analysis | `analysis.workflow_bug` | critical | Excepción no clasificada / `ProgrammerError` |
| analysis | `analysis.failure_persistence_failed` | critical | `mark_failed` lanzó |
| analysis | `analysis.payload_incompatible` | error | Payload no valida vs schema actual |

**Campos canónicos** (nombres estables, no inventar sinónimos):

| Campo | Regla |
|---|---|
| `event_code` | Catálogo canónico (tabla anterior). Estable a largo plazo. |
| `correlation_id` | Request-id inyectado por middleware (§5). Presente en todo log dentro del scope de la request. |
| `elapsed_ms` | Duración en milisegundos. **No usar `duration_ms`** en código nuevo. |
| `analysis_id`, `pdf_id` | UUIDs internos. Permitidos. |
| `user_id_hash` | Hash del user_id (§4). **No loguear `user_id` raw.** |
| `blob_ref` | Referencia redacted (§4). **No loguear `blob_path` completo.** |
| `step` | `extractor`, `categorizer`, etc. |
| `error_type` | Nombre de la clase `AppError` (string estable, ej. `"BusinessRuleError"`). |
| `error_code` | Código semántico estable (ej. `"transient.foundry_rate_limit"`). |
| `attempt` | Número de intento (1-indexed). |
| `model_version`, `prompt_version` | Si aplica al step. |
| `input_hash` | Hash determinista del input del nodo. |

### 4. PII policy

Helpers obligatorios en `backend/src/framework/utils/pii.py`:

```python
def hash_user_id(user_id: str | uuid.UUID) -> str:
    """sha256(user_id + settings.app.log_salt)[:12]. Determinístico por proceso."""

def redact_blob_path(path: str) -> str:
    """sha256(path)[:12] o similar. Nunca devuelve el path completo."""
```

**Gating de entornos (D2 refinado)**: el feature reutiliza `AppCfg.environment: Literal["local", "dev", "prod"]` (ya existente en `framework/config.py:48`) para distinguir comportamiento crítico por entorno; no se renombra ni se duplica.

**Configuración del salt (D2 refinado)**: `AppCfg.log_salt: str = ""`.

- En `local` / `dev`: si `log_salt == ""`, `hash_user_id` emite **warning una vez por proceso** (`pii.salt_missing`) y opera sin salt (`sha256(user_id)[:12]`).
- En `prod`: si `log_salt == ""`, el backend **falla en startup** (`ConfigError`) antes de servir tráfico, emitiendo `pii.log_salt_missing_prod` (critical). Razón: la postura de privacidad del proyecto (CONTEXT.md §1: "PDFs y data del usuario aislados") es incompatible con fail-open silencioso de PII.
- Rotar el salt es operación manual y rompe correlación histórica — comportamiento intencional. No hay rotación automática en v0.1.0.

**Prohibido loguear**:

- contenido del PDF, texto extraído del PDF,
- `blob_path` completo,
- `email`,
- nombre del usuario,
- `user_id` raw,
- card number completo,
- transacciones completas (merchant + monto + fecha juntos) cuando no es necesario.

**Permitido**:

- `card_last4` (parcialmente sensible, solo logs locales/evidencia),
- `user_id_hash`, `blob_ref` (vía helpers),
- conteos, sumas, métricas agregadas.

**Enforcement**: AC12 exige que un mecanismo (grep documentado o test) detecte el uso directo de los identificadores prohibidos en `logger.*` calls.

### 5. Request-id / correlation-id

Middleware mínimo en `backend/src/framework/api/middleware/request_id.py`, montado en `create_app()` **antes** de cualquier router.

**Política**:

- Header de entrada: `X-Request-Id`. Si presente y matchea `^[A-Za-z0-9_-]{8,64}$`, se usa tal cual. Si falla validación o ausente, se genera `uuid.uuid4().hex`.
- Llama `bind_correlation_id(rid)` al inicio de la request.
- Llama `clear_contextvars()` al finalizar (incluso en excepción).
- Echo en response header `X-Request-Id`.

Todos los logs por-request emitidos por structlog incluirán automáticamente `correlation_id` vía `merge_contextvars`.

### 6. Severities

| Nivel | Cuándo usarlo |
|---|---|
| `debug` | Eventos de alto volumen útiles solo en troubleshooting. Off por default en prod. |
| `info` | Eventos del happy path (start/complete, mounts, cargas). |
| `warning` | Errores recuperables, degradación parcial, `TransientError`, `BusinessError` cuando es "user input invalid", JWKS fetch fail con fallback stale. |
| `error` | Falla esperada persistida (`workflow_failed`), provider mount failed, payload incompatible. |
| `critical` | Bug de programación (`workflow_bug`, `auth.lookup_bug`), `failure_persistence_failed`, `bootstrap.migration_failed`. Señal operacional para investigar. |

**Regla**: una falla user-facing rutinaria **no** es `critical`. `critical` es ruido intencional para humanos.

### 7. OTel — Fase 2 reservada

`framework/utils/logging.py::_add_otel_context` ya inyecta `trace_id` y `span_id` **pasivamente** si `opentelemetry` está instalado. Esto se conserva (no requiere config).

`framework/config.py::TelemetryCfg` (`otel_enabled`, `otel_exporter_endpoint`, `otel_service_name`, `otel_sample_rate`) **queda reservado para Fase 2** (pipeline activo de exporters hacia Azure Monitor / App Insights). En v0.1.0 ningún provider lo consume; el código se conserva intencionalmente para evitar churn cuando se active.

ADR-004 reserva los siguientes nombres de métricas/contadores (no se implementan):

| Métrica | Tipo | Descripción |
|---|---|---|
| `analysis_started_total` | counter | Análisis iniciados |
| `analysis_completed_total` | counter | Análisis completados |
| `analysis_failed_total{reason}` | counter | Análisis fallidos por clase de error |
| `analysis_retry_total{reason}` | counter | Reintentos por `TransientError` |
| `analysis_stuck_running_total` | counter | Filas `running` con antigüedad excesiva |
| `analysis_step_elapsed_ms` | histogram | Duración por step |
| `categorizer_foundry_latency_ms` | histogram | Latencia Foundry |
| `payload_incompatible_total` | counter | Payloads incompatibles |

### 8. SSE error envelope seguro (D4)

**Shape canónico único** que `workflows_router.py` debe emitir cuando captura un error en el stream. **Sin campo `code` legacy** (no hay consumidor previo confirmado: el frontend usa polling, no SSE; verificado en `frontend/src/app/services/analysis.service.ts`).

```json
{
  "type": "error",
  "content": {
    "error_code": "business.<id>" | "transient.<id>" | "auth.<id>" | "internal",
    "message": "<safe user-facing message>",
    "retry": false,
    "correlation_id": "<request-id>"
  }
}
```

**Reglas**:

- `BusinessRuleError` → `error_code = "business.<...>"`, `message` derivado del error, `retry=false`.
- `TransientError` (incluye `FoundryRateLimitError`/`FoundryUnavailableError`) → `error_code = "transient.<...>"`, `message` derivado, `retry=true`.
- `AuthProviderError` / `InvalidCredentialsError` → `error_code = "auth.<...>"`, `message` genérico, `retry=false`.
- Cualquier otro → `error_code = "internal"`, `message = "Internal error. Reference: <correlation_id>"`, `retry=false`. **Servidor loguea `workflow.stream_error_internal` con nivel `critical` y `exc_info=True`.**
- **Nunca emitir `str(exc)` ni `type(exc).__name__` al cliente** salvo para errores ya clasificados como `AppError`.

### 8bis. HTTP error envelope para `AppError` (AC15)

**Handler global** en `framework/api/error_handlers.py` registrado vía `register_error_handlers(app)` en `create_app()`:

```jsonc
// AppError (cualquier subclase) — shape canónico
HTTP/1.1 503 Service Unavailable
Content-Type: application/json
X-Request-Id: <correlation_id>

{
  "error_code": "transient.foundry_unavailable",
  "message": "Foundry temporarily unavailable. Retry in a moment.",
  "retry": true,
  "correlation_id": "<correlation_id>"
}

// HTTPException (router 404, manual 4xx) — shape default FastAPI + correlation_id
{
  "detail": "Not found",
  "correlation_id": "<correlation_id>"
}

// RequestValidationError (422) — shape default + correlation_id
{
  "detail": [{"type": "...", "loc": [...], "msg": "...", "input": "..."}],
  "correlation_id": "<correlation_id>"
}
```

**Mapping clase → HTTP status** (golden table — testeada en `test_error_codes.py`):

| Clase | HTTP | retry |
|---|---|---|
| `BusinessRuleError` | 422 (default; subclases pueden override a 400/409) | false |
| `TransientError` | 503 | true |
| `AuthProviderError` | 503 | true |
| `InvalidCredentialsError` | 401 | false |
| `DataCorruptionError` | 409 (default; subclases pueden override a 500) | false |
| `ProgrammerError` | 500 | false |

**Mapping clase → `error_code` string** (golden table): cada subclase de `AppError` puede declarar `error_code: ClassVar[str]`; default es `<base>.{class_name_snake}`.

### 9. Health degradation rules

**Convención para `mount()` (D3 refinado — no cambia signature)**:

`BaseProvider.mount(state) -> None` mantiene su signature actual. Los providers cuyo `mount()` puede fallar (foundry, blob) siguen esta convención inline:

```python
def mount(self, state):
    state.foundry_client = None  # safe default antes del intento
    try:
        state.foundry_client = build_foundry_client(...)
    except ClientAuthenticationError as exc:
        state.health[self.name] = {
            "ok": False,
            "detail": f"foundry mount failed: authentication error: {exc}",
        }
        logger.error(
            "foundry: mount failed",
            event_code="bootstrap.provider_mount_failed",
            provider=self.name,
            error_type=type(exc).__name__,
            exc_info=True,
        )
        return
    # ... resto del cableo OK
```

Razones para esta convención en vez de cambiar signature:

- Cero cambio en `BaseProvider`/`BootRegistry` → cero riesgo de romper providers existentes.
- Patrón ya existe (mount muta `state.foundry_client`). Mutar `state.health[self.name]` es la misma técnica.
- Solo dos providers (`foundry`, `blob`) tienen mount riesgoso; el resto retorna `None` implícito sin cambio.
- Reversible: si el patrón crece más allá de dos providers, se puede abstraer en `framework-base@0.2.0`.

**Auto-migrate**: `lifespan.py` registra un componente lógico `"migration"` en `app.state.health`.

| Caso | `health["migration"]` | `/health/readiness` |
|---|---|---|
| `postgres_auto_migrate=True` y éxito | `{"ok": True, "detail": "head=<alembic_rev>"}` | 200 |
| `postgres_auto_migrate=True` y falla | `{"ok": False, "detail": "<clasificación>"}` + log `bootstrap.migration_failed` critical | **503** con `"migration"` en `missing_critical` |
| `postgres_auto_migrate=False` | `{"ok": True, "detail": "skipped (auto_migrate=false)"}` + log `bootstrap.migration_skipped` info | 200 |

Esto cierra AC10. **Riesgo conocido y diferido**: con `postgres_auto_migrate=False`, el operador asume la responsabilidad de aplicar migrations. v0.1.0 **no compara** `alembic_version.version_num` contra `script.get_current_head()` para detectar drift. Schema drift check explícito se difiere a `framework-base@0.2.0`.

## Decisiones cerradas

| ID | Decisión | Justificación |
|---|---|---|
| D1 | Bases en `framework/errors.py` (8 clases con `ConfigError(ProgrammerError)` añadida post rubber-duck PR 1). Errores Foundry y `classify_foundry_exception()` puro en `framework/foundry/errors.py`. Errores del feature consumidor en el propio feature. Renombres: `BusinessError → BusinessRuleError`, `DataIntegrityError → DataCorruptionError`. Nueva clase `InvalidCredentialsError` (401) separada de `AuthProviderError` (503). `AuthProviderError` ahora hereda `TransientError`. `ConfigError` anticipado para `lifespan.py` AC14 en PR 2. | Separa claramente 401 (credenciales malas) de 503 (proveedor caído). Evita colisión semántica con `psycopg.IntegrityError`. Reusable: el classifier vive una vez y todo feature consumidor lo invoca explícitamente. `ConfigError` evita doble taxonomía cuando lifespan valide AppCfg en startup. |
| D2 | Reutilizar `AppCfg.environment` existente + agregar `AppCfg.log_salt: str = ""`. Fail-fast en `environment == "prod"` si salt vacío; warning una vez por proceso en `local`/`dev`. Sin rotación automática. | KISS — no renombrar `environment` evita breaking change. Postura de privacidad del proyecto incompatible con fail-open silencioso de PII en prod. Rotación rompe correlación histórica (intencional). |
| D3 | `BaseProvider.mount()` **mantiene signature actual**. Los providers cuyo mount puede fallar (foundry, blob) mutan `state.health[self.name]={"ok":False,"detail":...}` inline y emiten `bootstrap.provider_mount_failed`. | Cero cambio en `BaseProvider`/`BootRegistry`. Cero riesgo de romper providers existentes. Solo 2 providers necesitan la convención; abstraer ahora sería over-engineering. |
| D4 | SSE error envelope único `{type:"error", content:{error_code, message, retry, correlation_id}}`. **Sin** campo `code` legacy. | Verificado: ningún consumidor del SSE existe hoy (frontend usa polling — `analysis.service.ts` confirmado). Mantener campo deprecated para contrato sin consumidor agrega complejidad sin proteger a nadie. `correlation_id` agrega valor real para soporte futuro. |
| D5 | Conteo fáctico de `except Exception` del feature `analisis-pdf-bcp-visa` por grep reproducible — **diferido a `analisis-pdf-bcp-visa@0.1.4`**. | El feature consumidor fija su scope con datos reales, no con el número narrativo de la historia (que decía 11; el audit ve 7 con `noqa` declarado). |
| D6 | Reconciliación con `framework/auth/external_validators.py`: `InvalidExternalTokenError` y `EmailNotVerifiedError` pasan a heredar `InvalidCredentialsError`; `JWKSFetchError` pasa a heredar `AuthProviderError`. `RuntimeError("test_resolver upsert returned no row")` cambia a `DataCorruptionError`. | Backward compat 100%: nombres específicos del dominio auth se conservan. Handler global puede usar `isinstance(exc, InvalidCredentialsError)` y agarrar ambas jerarquías. Evita jerarquía paralela. |
| D7 | **AppError como raíz de taxonomía** (rename PATCH de `MilucaError`). Toda la taxonomía y handlers (`framework/errors.py`, `framework/api/error_handlers.py`, boundary pattern `except AppError: raise` en `auth/oauth_resolver.py`) usa `AppError` como nombre raíz. Renombrados además: `_app_error_handler` (handler global), `event_code="http.app_error"` (log line del handler), `test_*_app_error_*` (test fn names). NO se introduce alias `MilucaError = AppError` (preservaría deuda). | Lenguaje ubicuo técnico — "AppError" describe el concepto (error tipado de aplicación), "Miluca" era branding del producto que no debe filtrarse en contratos del framework. Sin cambio funcional: HTTP status mapping, error_code values de subclases, retry semantics, handlers globales y MRO permanecen idénticos. Único string que conserva branding por ser **valor de contrato externo**: default `AppError.error_code = "miluca.unknown"` (visible sólo si alguien hace `raise AppError(...)` sin override — antipattern; renombrar este valor sería breaking change de error_code que requeriría bump MAJOR del feature). |

## Consecuencias

**Positivas**:

- Errores clasificables uniformemente; bugs hacen ruido (critical), errores esperados se reportan limpios (warning).
- Separación nítida HTTP 401 (credenciales) vs HTTP 503 (proveedor) en auth → soporte y dashboards pueden diferenciar.
- Logs con `event_code` canónico + campos estables → debugging y futura ingestion en Azure Monitor es predecible **sin churn** de mensajes humanos.
- PII raw deja de aparecer en logs por convención + helpers + grep test. Prod fail-fast garantiza salt configurado.
- Readiness deja de mentir cuando `mount()` o auto-migrate fallan.
- SSE y HTTP error envelopes comparten shape canónico (un solo contrato a aprender) con `correlation_id` propagado.
- Foundation lista para activar OTel exporter (Fase 2) sin re-arquitectura.

**Negativas / costos**:

- Habilitar Ruff `BLE` rompe lint hasta refactor → mitigado con `per-file-ignores` time-boxed (deadline: cerrar al mergear PR 3 del feature `observability-and-error-handling@0.1.0`).
- `AppCfg.environment` es un campo nuevo que todo deployment futuro debe setear (default `"local"` no protege en prod si el operador no lo cambia — el fail-fast en startup mitiga).
- `hash_user_id` sin salt configurado emite warning ruidoso al boot en dev → aceptado para forzar configuración consciente.
- Refactor de `external_validators` cambia jerarquía (aditivo, backward compat por herencia) → tests existentes siguen verdes.

**No-objetivos (explícitos / future considerations)**:

- Pipeline OTel completo hacia Azure Monitor / App Insights.
- Sentry o alerting externo obligatorio.
- Retry distribuido / circuit breaker global.
- i18n de `message` (hoy EN puro).
- `criticality` granular por provider (foundry/blob/storage críticos; checkpoint opcional).
- `retry_after_ms` en el envelope de errores transient.
- Schema drift check (comparar `alembic_version` vs `head`) cuando `postgres_auto_migrate=False`.
- ADR separado para rotación de `log_salt` (queda documentado como nota en CONTEXT.md / spec §11).
- Cola externa de jobs / Redis.
- MAF `CheckPointProvider` full.

## Features afectados

- **Nuevo**: `/FEATURES/observability-and-error-handling/spec.md` @ `v0.1.0` (implementa la capability en framework).
- **Bump**: `/FEATURES/analisis-pdf-bcp-visa/spec.md` → `v0.1.4` (PATCH — consume la capability, refactor de excepciones del feature). `depends_on: ADR-004 + observability-and-error-handling@>=0.1.0`.
- **Refs**: `/FEATURES/framework-base/spec.md` referenciará ADR-004 en `depends_on` cuando se publique el siguiente bump del framework (sin cambios funcionales adicionales en este ADR).
- **`CONTEXT.md`** (si existe) registra ADR-004 en la tabla de decisiones cross-feature.

## Pendientes para los specs derivados

- **`observability-and-error-handling@0.1.0`** debe materializar §1–§9 + §8bis en tasks ejecutables (errors base + subclases foundry + classifier puro, helpers PII, `AppCfg.environment`, middleware request-id, BLE allowlist time-boxed, `event_code` aditivo en código, convención `state.health` mutation en mount foundry/blob, componente `"migration"` en health con `skipped` explícito, clasificación oauth_resolver, herencia `external_validators`, SSE envelope canónico + HTTP error handlers globales).
- **`analisis-pdf-bcp-visa@0.1.4`** debe contar exactamente los `except Exception` del feature por grep reproducible (**D5** — la historia original dice 11; el audit ve 7 con `noqa` declarado; el spec del feature fija el número fáctico antes de aprobarse).
