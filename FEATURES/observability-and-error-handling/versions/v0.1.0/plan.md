---
feature: observability-and-error-handling
artifact: plan
version: 0.1.7
status: approved
depends_on:
  - spec@0.1.3
  - adr-004
---

# Plan de implementación — `observability-and-error-handling@0.1.0`

## 1. Contexto

ADR-004 + spec@0.1.3 definen **qué** se entrega. Este plan define **cómo** se implementa en 3 PRs incrementales, manteniendo el árbol verde en cada paso. Cada PR es revisable independientemente y degrada en orden seguro si se aborta uno.

El plan refleja los refinamientos del grilling `grill-with-docs` (spec §14):

- Taxonomía expandida a 8 clases base (incluye `ConfigError(ProgrammerError)` post rubber-duck PR 1) + 3 Foundry tipadas con classifier puro. `FoundryAuthError` hereda `ConfigError` (no `InvalidCredentialsError`) por GAP-C rubber-duck #2.
- `AppCfg.environment` + fail-fast prod para `log_salt` (AC14).
- Handlers globales HTTP con shape canónico (AC15).
- SSE envelope clean sin `code` legacy (H-1 eliminado).
- Convención `state.health` mutation desde mount (sin cambio de signature).
- Reconciliación con `external_validators` vía herencia (D6).

## 2. Alcance técnico

Mismo que `spec.md §3.1` (15 ítems) descompuesto en 3 PRs:

- **PR 1 — Foundations + Error envelope**: errores base + Foundry errors tipados + classifier puro, helpers PII, `AppCfg.environment`, request-id middleware, handlers globales HTTP (AC15), Ruff BLE + allowlist temporal, `TelemetryCfg` documentado.
- **PR 2 — Mount health + Auth classify + Reconciliación**: convención `state.health` mutation en foundry/blob, componente `"migration"` en health (3 casos AC10), `oauth_resolver` clasifica auth/DB/bug, herencia D6 en `external_validators`, `RuntimeError → DataCorruptionError` en `test_resolver`.
- **PR 3 — SSE envelope + catálogo `event_code` + cierre**: `workflows_router` envelope canónico con `correlation_id`, rollout de `event_code` aditivo en bootstrap/auth/workflow/analysis, refactor de `except Exception` restantes con `# noqa: BLE001` justificado, vaciado de allowlist Ruff.

Al cerrar PR 3, todos los AC1–AC15 quedan verificables y la allowlist temporal de Ruff se vacía o queda mínima con justificación inline.

## 3. Componentes impactados

| Componente | Acción | PR |
|---|---|---|
| `framework/errors.py` | **NEW** — 8 clases base (D1, ampliada con `ConfigError` post rubber-duck PR 1) | 1 |
| `framework/foundry/__init__.py` | **NEW** | 1 |
| `framework/foundry/errors.py` | **NEW** — 3 Foundry errors + `classify_foundry_exception` (D1) | 1 |
| `framework/utils/pii.py` | **NEW** — `hash_user_id`, `redact_blob_path` (D2) | 1 |
| `framework/api/middleware/__init__.py` | **NEW** | 1 |
| `framework/api/middleware/request_id.py` | **NEW** — `RequestIdMiddleware`, `validate_correlation_id` | 1 |
| `framework/api/error_handlers.py` | **NEW** — `register_error_handlers`, mappings (AC15) | 1 |
| `framework/api/server.py` | **MOD** — monta `RequestIdMiddleware` + `register_error_handlers` | 1 |
| `framework/config.py` | **MOD** — `AppCfg.environment`, `AppCfg.log_salt`; docstring "Fase 2" en `TelemetryCfg` | 1 |
| `config/sample.toml` | **MOD** — documentar `env` y `log_salt` (requerido en prod) | 1 |
| `framework/core/bootstrap/providers/foundry_provider.py` | **MOD** — mount muta `state.health` on fail (D3) | 2 |
| `framework/core/bootstrap/providers/blob_provider.py` | **MOD** — idem (mount MI) | 2 |
| `framework/core/bootstrap/providers/credential_provider.py` | **MOD** — captura específica (`ClientAuthenticationError`); `exc_info=True` | 2 |
| `framework/core/bootstrap/lifespan.py` | **MOD** — componente `"migration"` en health (3 casos AC10) + enforcement `log_salt` prod (AC14) | 2 |
| `framework/api/routers/health_router.py` | **MOD** — agregar `"migration"` a `critical` | 2 |
| `framework/auth/oauth_resolver.py` | **MOD** — clasificar `psycopg.OperationalError` vs `IntegrityError` vs bug (AC13) | 2 |
| `framework/auth/external_validators.py` | **MOD** — herencia D6 | 2 |
| `framework/auth/external_jwks.py` | **MOD** — log motivo del fetch fail antes de servir stale | 2 |
| `framework/auth/test_resolver.py` | **MOD** — `RuntimeError → DataCorruptionError` (D6) | 2 |
| `framework/core/bootstrap/registry.py` | **MOD** — emitir `event_code` en logs bootstrap.* | 3 |
| `framework/api/routers/workflows_router.py` | **MOD** — `_classify_for_envelope()` + envelope canónico + `correlation_id` (AC8) | 3 |
| `framework/history_provider/registry.py` | **MOD** — log con `exc_info=True`; clasificación | 3 |
| `framework/history_provider/adapters/file_storage_adapter.py:56` | **MOD** — captura específica o justificación BLE inline | 3 |
| `backend/pyproject.toml` | **MOD** — `select += "BLE"`; `per-file-ignores` temporal | 1 (allowlist) → 3 (vaciado) |
| `backend/tests/unit/framework/` | **NEW** — 6 test files | 1–3 |
| `backend/tests/integration/framework/` | **NEW** — 6 test files | 1–3 |

## 4. Estrategia de implementación

### PR 1 — Foundations + Error envelope (no breaking, aditivo)

1. **Crear `framework/errors.py`** con 8 clases base (D1, ampliada con `ConfigError(ProgrammerError)` post rubber-duck PR 1).
   - Test smoke: `from framework.errors import *`; `isinstance(AuthProviderError("x"), TransientError) is True`; `isinstance(AuthProviderError("x"), AppError) is True`.
2. **Crear `framework/foundry/errors.py`** con `FoundryRateLimitError`, `FoundryUnavailableError`, `FoundryAuthError` y `classify_foundry_exception(exc)`.
   - TDD obligatorio (ADR-002 Capa 1): golden cases por status code y por tipo de excepción azure.
3. **Crear `framework/utils/pii.py`** con `hash_user_id`, `redact_blob_path`.
   - TDD obligatorio: golden values exactos (con salt vacío y con salt configurado).
4. **Agregar `AppCfg.log_salt: str = ""`** (`AppCfg.environment` ya existe; se reutiliza sin cambios). Documentar en `config/sample.toml` con bloque comentado explicando `log_salt` (obligatorio en prod).
5. **Crear `framework/api/middleware/request_id.py`** con `validate_correlation_id` (puro, TDD) y `RequestIdMiddleware`.
6. **Crear `framework/api/error_handlers.py`** con `register_error_handlers(app)` (AC15).
   - Mappings clase → HTTP status y clase → `error_code` testeados con golden table parametrizada.
7. **Montar middleware + handlers** en `framework/api/server.py::create_app()`:
   - `RequestIdMiddleware` se monta **antes** de los routers (después de `CORSMiddleware` si aplica).
   - `register_error_handlers(app)` se invoca tras montar middleware.
8. **Documentar `TelemetryCfg`** en `framework/config.py` con docstring "reservado Fase 2 — ver ADR-004 §7; ningún provider lo consume en v0.1.x" (AC11).
9. **Habilitar Ruff `BLE`** en `backend/pyproject.toml`:

   ```toml
   [tool.ruff.lint]
   select = ["E", "F", "I", "W", "ERA", "BLE"]

   [tool.ruff.lint.per-file-ignores]
   "__init__.py" = ["F401"]
   # TODO(observability-and-error-handling@0.1.0 PR 2/3): refactor catches and remove allowlist
   "src/framework/core/bootstrap/registry.py" = ["BLE001"]
   "src/framework/core/bootstrap/lifespan.py" = ["BLE001"]
   "src/framework/core/bootstrap/providers/foundry_provider.py" = ["BLE001"]
   "src/framework/core/bootstrap/providers/blob_provider.py" = ["BLE001"]
   "src/framework/core/bootstrap/providers/credential_provider.py" = ["BLE001"]
   "src/framework/core/bootstrap/providers/storage_provider.py" = ["BLE001"]
   "src/framework/api/routers/workflows_router.py" = ["BLE001"]
   "src/framework/auth/external_jwks.py" = ["BLE001"]
   "src/framework/history_provider/registry.py" = ["BLE001"]
   "src/framework/history_provider/adapters/file_storage_adapter.py" = ["BLE001"]
   ```

10. **Tests PR 1**:
    - `tests/unit/framework/test_errors.py` (jerarquía + smoke).
    - `tests/unit/framework/test_error_codes.py` (mapping clase → error_code/HTTP, golden table).
    - `tests/unit/framework/test_pii.py` (TDD golden).
    - `tests/unit/framework/foundry/test_errors.py` (TDD golden classifier).
    - `tests/unit/framework/api/test_correlation_id.py` (TDD golden).
    - `tests/integration/framework/test_correlation_middleware.py` (AC9 con TestClient).
    - `tests/integration/framework/test_error_handlers.py` (AC15 con TestClient).
    - Pytest verde.
11. **Smoke manual**: bootear backend local, 1 request, ver `correlation_id` en logs + `X-Request-Id` en response + body de error con shape canónico (forzar error 422 con payload inválido).
12. **Verificar `ruff check`** pasa (la allowlist temporal hace que el verde sea posible).
13. **Marcar ADR-004 → `accepted`** al merge de PR 1.

**DoD PR 1**: AC1 (parcial, allowlist), AC2, AC9, AC11, AC14, AC15 verificables end-to-end.

### PR 2 — Mount health + Auth classify + Reconciliación

1. **`FoundryProvider.mount()`**: setear `state.foundry_client = None` y `state.foundry_client_mini = None` al inicio; capturar específicamente `ImportError`, `ClientAuthenticationError`; mantener `except Exception` final con `# noqa: BLE001 - last-resort: provider mount boundary` y `exc_info=True`; **mutar `state.health[self.name]`** con `{"ok": False, "detail": ...}` y emitir log `bootstrap.provider_mount_failed` con `event_code` y `error_type`.
2. **`BlobProvider.mount()`** (path MI línea 113): misma estructura para `ClientAuthenticationError` y boundary final.
3. **`CredentialProvider.startup()`**: cambiar `except Exception` a captura específica para excepciones azure-identity esperadas; restante con `# noqa: BLE001` + justificación; cambiar `logger.warning` a `logger.error(..., exc_info=True)` cuando es real failure.
4. **Modificar `lifespan.py`**:
   - Validar `app.environment == "prod"` and `log_salt == ""` → emitir log critical `pii.log_salt_missing_prod` y `raise ConfigError(...)` **antes** de cualquier provider (AC14).
   - Tras `app.state.health = {}`, registrar 3 casos AC10 según `postgres_auto_migrate` + outcome:
     - `True` + éxito → `{"ok": True, "detail": "head=<rev>"}` + log `bootstrap.migration_applied` (info).
     - `True` + falla → `{"ok": False, "detail": "<error>"}` + log `bootstrap.migration_failed` (critical, `exc_info=True`). Mantener `# noqa: BLE001 - last-resort: migration fail-loud boundary`.
     - `False` → `{"ok": True, "detail": "skipped (auto_migrate=false)"}` + log `bootstrap.migration_skipped` (info).
5. **`health_router.readiness()`**: agregar `"migration"` a la lista `critical`.
6. **Refactor `oauth_resolver._resolve_user_id_sync`**:
   - Eliminar el `except Exception` catch-all en línea 147.
   - Capturar `psycopg.OperationalError` → log `auth.db_transient` warning → re-raise como `TransientError` (handler global la convierte a 503).
   - Capturar `psycopg.errors.IntegrityError` y `psycopg.errors.DataError` → log `auth.lookup_bug` critical (`exc_info=True`) → re-raise como `DataCorruptionError` o `ProgrammerError` (handler global → 500).
   - Otras excepciones → re-raise (no captura ciega).
7. **Reconciliación D6 en `external_validators.py`**:
   - `class InvalidExternalTokenError(InvalidCredentialsError): ...`
   - `class EmailNotVerifiedError(InvalidCredentialsError): ...`
   - `class JWKSFetchError(AuthProviderError): ...`
   - Tests existentes de auth deben seguir verdes sin tocar.
8. **`test_resolver.py:193`**: `raise DataCorruptionError("test_resolver upsert returned no row")` en vez de `RuntimeError`.
9. **`external_jwks.py:80`**: agregar `logger.warning("auth: jwks fetch failed", event_code="auth.jwks_fetch_failed", jwks_uri=jwks_uri, error_type=type(exc).__name__, error=str(exc))` antes de servir stale; mantener `# noqa: BLE001` con justificación inline real.
10. **Tests PR 2**:
    - `tests/integration/framework/test_bootstrap_mount_failure.py` (AC7 foundry + blob).
    - `tests/integration/framework/test_migration_health.py` (AC10 3 casos).
    - `tests/integration/framework/test_log_salt_enforcement.py` (AC14 prod fail-fast + dev warning).
    - `tests/unit/auth/test_oauth_resolver.py` (sección T2.7 — AC13 clasificación; reusa fixtures pre-existentes).
    - Pytest verde + suite legacy de auth verde.
11. **Reducir allowlist Ruff**: eliminar de `per-file-ignores` los archivos cuyos `except Exception` ya están justificados con `# noqa: BLE001` inline tras el refactor.

**DoD PR 2**: AC2 (full), AC7, AC10, AC13, AC14 verificables; readiness no miente; herencia D6 sin tests rotos.

### PR 3 — SSE envelope + catálogo `event_code` + cierre

1. **`workflows_router.py`**: implementar `_classify_for_envelope(exc, correlation_id)` (spec §5.6) y reemplazar el envelope actual. **Sin** campo `code` legacy.
2. **Loguear `workflow.stream_error_internal`** (critical, `exc_info=True`) con `correlation_id` y `error_type` para casos `internal`.
3. **Rollout de `event_code` aditivo** en código framework (ADR-004 §3) — campo nuevo en cada `logger.*` call sin cambiar el `event` string humano:
   - `bootstrap.*` en `registry.py`, `lifespan.py`, providers.
   - `auth.*` en `oauth_resolver.py`, `external_jwks.py`, `external_validators.py`.
   - `workflow.*` en `workflows_router.py`.
   - `pii.*` en `pii.py` (ya emitido desde PR 1).
   - `http.*` en `error_handlers.py` (ya emitido desde PR 1).
4. **Refactor `history_provider/registry.py:137`** (provider probe): cambiar `logger.error` a `logger.error(..., event_code="storage.provider_probe_failed", exc_info=True, error_type=type(exc).__name__)`.
5. **Refactor `history_provider/adapters/file_storage_adapter.py:56`**: capturar específicamente las excepciones de I/O esperadas o agregar `# noqa: BLE001` con justificación real; eliminar el silent catch si no aporta valor.
6. **Vaciar (o reducir al mínimo) allowlist Ruff**: las entradas que queden DEBEN tener `# noqa: BLE001 - <justificación real>` inline.
7. **Verificar AC12 (PII enforcement)**:
   - Documentar comando grep en `tasks.md`.
   - Opcional: agregar test programático `test_pii_enforcement.py` que ejecute el grep y falle si encuentra matches.
8. **Tests PR 3**:
   - `tests/integration/framework/test_sse_error_envelope.py` (AC5, AC6, AC8 con factory que lanza por tipo).
   - Opcional: `tests/integration/framework/test_pii_enforcement.py` (AC12 programático).
   - Pytest verde global (todas las suites).
9. **Smoke E2E manual**: bootear backend, ejecutar workflow que lanza `BusinessRuleError` y otro que lanza `ZeroDivisionError`; capturar SSE events; verificar shape canónico con `correlation_id`.
10. **Marcar `feature.yaml` → `verified`** tras evidencias recolectadas.
11. **Crear snapshot `versions/v0.1.0/`** con todos los artefactos + `manifest.yaml` + `evidencias/`.
12. **Actualizar `CHANGELOG.md`** del feature con secciones `Added`, `Changed`, `Decisions` (D1–D6), `Findings` (H-2, H-3). Nota: H-1 eliminado tras grilling.

**DoD PR 3 / Release**: AC1 sin allowlist (o solo justificada), AC4, AC5, AC6, AC8, AC12 verificables. Feature en `released`. Snapshot creado.

## 5. Estrategia de pruebas

Ver spec §10 (tabla canónica TDD vs Integration). Resumen por PR:

| PR | Unit puro (TDD) | Integration |
|---|---|---|
| 1 | test_errors, test_error_codes, test_pii, foundry/test_errors, api/test_correlation_id | test_correlation_middleware, test_error_handlers |
| 2 | test_oauth_resolver (sección T2.7 classify) | test_bootstrap_mount_failure, test_migration_health, test_log_salt_enforcement |
| 3 | — | test_sse_error_envelope, (opcional) test_pii_enforcement |

**Política TDD** (ADR-002): test con golden value se escribe **antes** del código para todas las funciones puras listadas.

**Política boundaries**: tests de mount failure y auto-migrate failure se hacen con `monkeypatch` sobre factories (`FoundryChatClient`, `run_migrations`) o `FakeProvider`, no con mocks profundos del SDK Azure.

## 6. Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| `AppCfg.environment="local"` por default no protege en prod si operador olvida setear | Fail-fast en startup mitiga (raise antes de servir tráfico). `config/sample.toml` documenta `env` y `log_salt` con bloque destacado. |
| Refactor `oauth_resolver.py` rompe tests existentes de 401 flow | Correr `pytest backend/tests/` completo en PR 2; herencia D6 preserva clases originales sin cambio de import. |
| Allowlist Ruff temporal queda permanente | Cada entrada lleva TODO con feature/versión; PR 3 elimina las que ya no necesita. CI futuro (deuda) debe vetar nuevas entradas. |
| Salt config nuevo (`log_salt`) rompe Pydantic validation existente | Default `""` válido en local/dev; prod enforced en lifespan, no en Pydantic. |
| Falla en propagar `correlation_id` por contextvars en código async | `structlog.contextvars` ya está en processors. Verificar con TestClient async en PR 1 (AC9). |
| Handler global captura excepciones que algún router quería mostrar verbose | Solo capturamos `AppError`, `HTTPException`, `RequestValidationError`. Otros `Exception` los maneja FastAPI default (500 sin body custom). Documentar en CHANGELOG. |
| Tests de mount failure dependen de monkeypatching de SDK | Mitigación: monkeypatch sobre el factory (`FoundryChatClient`), no sobre internals; documentar pattern como referencia. |
| `postgres_auto_migrate=False` con schema drift no se detecta | Documentado como riesgo en spec §12; drift-check diferido a `framework-base@0.2.0`. |

## 7. Dependencias y restricciones

- **Depends on**:
  - `ADR-004` (status proposed → accepted al mergear PR 1).
  - `framework-base@>=0.1.0` (lifespan, BootRegistry, providers existentes, structlog config).
  - `structlog`, `psycopg`, `fastapi`, `starlette`, `azure-identity`, `azure-core` ya presentes.
- **No agrega dependencias nuevas**. KISS estricto.
- **Restricción Python**: 3.13 (sintaxis `Literal[...]` y `X | None` requieren ≥3.10; ya es target).
- **Restricción compatibilidad**: `BaseProvider.mount` **sin cambio de signature** preserva todos los providers existentes y externos.

## 8. Impacto operativo

| Área | Impacto |
|---|---|
| Boot del backend | +1 check al inicio (`log_salt` enforcement prod); +1 step (`health["migration"]`); +1 middleware request-id; +1 registro de handlers. Latency negligible (~ms). |
| Per-request | +1 middleware (request-id) + handlers globales en path de error. Overhead ~µs en happy path. |
| Logs en local | Más limpios: con `correlation_id` por request, `event_code` canónico en logs, sin `user_id` raw. **Warning ruidoso al boot si `log_salt` vacío** (intencional). |
| Logs en prod | JSON renderer ya activo; `event_code` preparado para ingesta futura en Azure Monitor. Fail-fast si `log_salt` no configurado. |
| Health endpoints | `/health/readiness` ahora reporta `"migration"` como crítico. Si auto-migrate falla, readiness 503 (antes pasaba silente). **Posible impacto en orquestadores que dependen de readiness verde**: documentar en CHANGELOG. |
| Frontend (SSE) | Cambio de shape `code` → `error_code` + `correlation_id`. **Sin transición**: no hay consumer hoy (verificado contra `analysis.service.ts` que usa polling). |
| Frontend (HTTP) | Errores `AppError` ahora vienen con shape canónico `{error_code, message, retry, correlation_id}` en vez de FastAPI default. `HTTPException`/`422` solo añaden `correlation_id` al body existente. |
| Migraciones DB | Sin cambios de schema. |

### H-2.12 — T2.7 oauth_resolver classify (auth-leak fix + spec AC13 compliance + rubber-duck #9 correction)

**Contexto**: T2.7 implementa la clasificación de errores en `framework/auth/oauth_resolver.py`. **Estado previo (auth-leak crítico)**: cualquier excepción posterior a `dispatch_validator` se envolvía como `_unauthorized("user lookup failed")` (HTTP 401). Esto significaba que **una DB caída se reportaba como credenciales inválidas**, contradiciendo ADR-004 §1 (taxonomía) y AC13.

**Rubber-duck #9 (verificación post-implementación)** detectó **2 desviaciones del spec AC13** en el primer commit. Corregido antes de cierre:

| # | Spec AC13 §5.1 / lines 687-701 manda | Primera implementación | Corrección aplicada |
|---|---|---|---|
| D-fix-1 | `event_code = "auth.db_transient"` (línea 63) | `"auth.db_unavailable"` | Renombrado a `auth.db_transient` |
| D-fix-2 | IntegrityError/DataError → **HTTP 500** + log `auth.lookup_bug` critical (líneas 695-697) | `DataCorruptionError` → 409 + log `auth.db_corruption` error | Cambiado a `ProgrammerError` 500 + log `auth.lookup_bug` critical exc_info=True |

Origen del bug: `plan.md` línea 136 contenía un error propio ("re-raise como DataCorruptionError o ProgrammerError (handler global → 500)") — pero `DataCorruptionError` mapea a **409** en `error_handlers.py:54`, no a 500. La cadena spec → plan → implementación arrastró el error hasta rubber-duck #9.

**Lección meta crítica**: verificar primera implementación **contra spec literal**, no contra plan derivado. Un plan puede contener errores que se propagan en cadena.

**Refactor final aplicado** (spec-compliant, KISS):

```python
except psycopg.OperationalError as exc:
    _logger.warning("auth: db unreachable...",
        event_code="auth.db_transient", exc_type=type(exc).__name__)
    raise TransientError("user lookup unavailable",
        error_code="auth.db_transient") from exc
except (psycopg.IntegrityError, psycopg.DataError) as exc:
    _logger.critical("auth: integrity violation...",
        exc_info=True, event_code="auth.lookup_bug", exc_type=type(exc).__name__)
    raise ProgrammerError("user lookup bug",
        error_code="auth.lookup_bug") from exc
except Exception as exc:  # noqa: BLE001 — boundary catch-all → ProgrammerError
    _logger.critical("auth: unclassified exception...",
        exc_info=True, event_code="auth.lookup_bug", exc_type=type(exc).__name__)
    raise ProgrammerError("user lookup bug",
        error_code="auth.lookup_bug") from exc
```

**Mapeo HTTP via global handler — alineado con spec AC13**:
- `OperationalError` → 503 `transient.unavailable` (retry=true), log `auth.db_transient` warning
- `IntegrityError`/`DataError` → **500** `programmer.bug`, log `auth.lookup_bug` critical exc_info
- Cualquier otra (incluye `ProgrammingError` SQL syntax, `RuntimeError`, etc.) → **500** `programmer.bug`, log `auth.lookup_bug` critical exc_info
- `InvalidExternalTokenError` → sigue siendo 401 (sin tocar)
- `EmailNotVerifiedError` → sigue siendo 403 (sin tocar)

**CONCERN-5 (future)**: semántica de IntegrityError → 500 puede ser cuestionable cuando es race condition genuina (e.g. dos requests insertando mismo email). Spec AC13 actual lo trata como bug porque indica schema drift. Reevaluar en próximo MINOR si telemetría muestra IntegrityErrors frecuentes en operación normal.

**Anti-leak**: `detail` siempre genérico. `str(exc)` original jamás aparece en envelope. Sólo `type(exc).__name__` se loguea como `exc_type` structlog key.

**6+ mutation tests obligatorios (DoD ampliado del usuario)**:

| Mutación testeada | Test | Asserción clave |
|---|---|---|
| M1: TransientError → InvalidCredentialsError (auth-leak) | `test_db_operational_error_classified_as_transient` | `not isinstance(raised, InvalidCredentialsError)` + `error_code == "auth.db_transient"` |
| M2: InvalidCredentialsError → TransientError | `test_invalid_external_token_still_returns_401_not_503` | `HTTPException.status_code == 401` |
| M3: retry=true → retry=false | `test_db_operational_error_classified_as_transient` | `isinstance(raised, TransientError)` |
| M4: detail genérico → str(exc) leak | `test_classified_error_does_not_leak_raw_exception_detail` (parametrizado 4 fragmentos secret) | needle NO presente en `raised.message`/`args` |
| M5a: log.critical(exc_info=True) → warning (Unknown path) | `test_programmer_error_path_logs_critical_with_exc_info` | `fake_log.critical.called` + `kwargs["exc_info"] is True` |
| M5b: log.critical(exc_info=True) → warning (Integrity path) | `test_db_integrity_error_logs_critical_with_exc_info` (NEW post rubber-duck #9) | `fake_log.critical.called` + `exc_info is True` + `event_code == "auth.lookup_bug"` |
| M5c: Transient path escala critical | `test_transient_error_path_logs_warning_without_stack` | `fake_log.warning.called` + `not fake_log.critical.called` |
| M6: raise → swallow (None return) | `test_resolver_never_returns_none_on_db_failure` | `pytest.fail()` si retorna en vez de raise |

**Tests adicionales (clasificación completa)**:
- `test_db_integrity_error_classified_as_programmer_bug` (post rubber-duck #9, reemplaza al original `_classified_as_data_corruption`)
- `test_db_programming_error_classified_as_programmer_bug`
- `test_unknown_runtime_error_classified_as_programmer_bug`

**GAP-BBB (coverage gate desde RED — regla H-2.11)**: tras GREEN, `coverage report` mostró líneas 72-77 (`_users_repo()` factory) no cubiertas. Añadidos 2 tests: `test_users_repo_factory_raises_when_postgres_dsn_missing` + `test_users_repo_factory_returns_repo_when_dsn_present`. **Cobertura final: 100% (71/71)**.

**Suite**: 286 → **301 passed** (+15 tests T2.7).

**Lint**: `ruff check src/framework/auth/oauth_resolver.py tests/unit/auth/test_oauth_resolver.py` → All checks passed.

**H-2.7 progreso**: `oauth_resolver.py` queda con única entrada `# noqa: BLE001` justificada inline. Entrada en `pyproject.toml per-file-ignores` removible en T2.11.

**Evidencia**: `evidencias/t2_7_oauth_resolver_classify.txt` (23 tests verdes + coverage 100%).

**Impacto en contrato (spec-compliant final)**:
- DB unreachable → 503 `auth.db_transient` retry=true (antes 401 auth-leak).
- IntegrityError/DataError → 500 `auth.lookup_bug` log critical exc_info (antes 401 auth-leak; segunda iter: 409 data_corruption desviada de spec).
- Programmer bug → 500 `auth.lookup_bug` log critical exc_info (antes 401 auth-leak).
- InvalidExternalTokenError → 401 (sin cambio).
- EmailNotVerifiedError → 403 (sin cambio).

**Rubber-duck #10 — hallazgos adicionales tras compliance fix de #9 (cerrados bajo regla "cero deuda técnica")**:

| # | Hallazgo | Severidad | Acción |
|---|---|---|---|
| **RD10-1** | Comment header en `test_oauth_resolver.py` líneas 191-208 todavía decía "DB integrity/data → DataCorruptionError (HTTP 409)" — contradice impl + spec | medium (docs drift, runtime OK) | ✅ **CERRADO**: header reescrito con reglas spec AC13 + M5a/b/c desglosado |
| **RD10-2** | Spec §13.2.7 (líneas 247 + 884) mencionaba archivo nuevo `test_oauth_resolver_classify.py`; tests T2.7 fueron añadidos al existente `tests/unit/auth/test_oauth_resolver.py` (reusa 4 fixtures: `_make_request`, `_claims`, `_user_row`, `_reset_caches`) | low (estructural, no AC) | ✅ **CERRADO**: PATCH spec → 0.1.1. Línea 247 y 884 ahora documentan `test_oauth_resolver.py` con justificación de reuso de fixtures. Cascada: plan@0.1.1 + tasks@0.1.1. |
| **RD10-3** | **ADR-004 §1 línea 108 auto-contradicción**: tabla decía `OAuth resolver | psycopg.IntegrityError/DataError | DataCorruptionError | 500` — pero `_STATUS_MAP[DataCorruptionError] = 409` en `framework/api/error_handlers.py:54`. La fila se auto-contradecía. | medium (ADR cross-feature drift) | ✅ **CERRADO**: ADR-004 PATCH inline — celda "Class" cambiada de `DataCorruptionError` → `ProgrammerError` (HTTP cell 500 ya correcto, log `auth.lookup_bug critical` ya correcto). Ahora consistente con `_STATUS_MAP` real + spec AC13 + mi impl. |

**Justificación SDD del PATCH spec 0.1.0 → 0.1.1 (RD10-2)**:
- Tipo de cambio: **redacción / alineación de layout con realidad implementada**. No cambia ningún AC, ningún contrato externo, ningún comportamiento runtime.
- Criterio SDD `§11 Versionado`: "Redacción, aclaración o cambio interno sin contrato → PATCH". Cumple.
- Cascada: `plan@0.1.1` (referencia `spec@0.1.1`), `tasks@0.1.1` (referencia `spec@0.1.1` + `plan@0.1.1`). Sin cambio funcional.

**Justificación SDD del PATCH ADR-004 (RD10-3)**:
- Tipo de cambio: corrección de inconsistencia interna documental (tabla §1 fila 108). Sin cambio de decisión arquitectónica, solo alinea celda "Class" con celda "HTTP" y con `_STATUS_MAP` real.
- ADRs no versionan semver; el `Status` permanece `proposed`. Cambio editorial trazable vía git log.
- No requiere PR cross-feature porque no afecta `depends_on` de otras specs ni cambia comportamiento — sólo corrige nombre de clase para que sea consistente con HTTP 500 ya declarado en la misma fila.

**Verificación final post rubber-duck #10**:
- Tests: 23 passed, coverage 100% (71/71)
- Lint: All checks passed
- Suite completa: 301 passed
- 0 gaps documentales abiertos. 0 deuda técnica.

### H-2.13 — T2.8 + T2.9 D6 reconciliación (external_validators MRO + test_resolver RuntimeError elimination)

**Contexto**: T2.8 y T2.9 implementan la decisión D6 de spec (`external_validators` + `test_resolver` deben usar taxonomía framework, no `Exception`/`RuntimeError` desnudos). Se ejecutaron con TDD estricto (RED → GREEN → coverage gate) y rubber-duck pre-implementación para verificar consistencia spec ↔ código ↔ `_STATUS_MAP`.

**T2.8 — external_validators + external_jwks (D6 MRO reconciliation)**:

| Clase legacy                  | Antes               | Después                          | HTTP via _STATUS_MAP | error_code                  |
|-------------------------------|---------------------|----------------------------------|----------------------|------------------------------|
| `InvalidExternalTokenError`   | `Exception`         | `InvalidCredentialsError`        | 401                  | `auth.token_rejected`        |
| `EmailNotVerifiedError`       | `Exception`         | `InvalidCredentialsError`        | 401 (override 403 en oauth_resolver) | `auth.email_not_verified` |
| `JWKSFetchError`              | `Exception`         | `AuthProviderError`              | 503 retry=true       | `auth.jwks_fetch_failed`     |

**Backward compat 100%**:
- Nombres de clase preservados.
- `oauth_resolver.py:144` `except EmailNotVerifiedError` sigue catch (MRO no rompe except específico).
- `oauth_resolver.py:146` `except InvalidExternalTokenError` sigue catch.
- `external_validators._verify_with_jwks:96` sigue convirtiendo `JWKSFetchError` → `InvalidExternalTokenError` (decisión intencional: durante validación de token específico del usuario, presentar 401 no 503).
- Single-arg construction (`InvalidExternalTokenError("msg")`) sigue funcionando por `AppError.__init__(message, *, error_code=None)`.

**Mutation tests M1-M5 (test_external_validators_d6.py)**:
- M1: si `InvalidExternalTokenError` pierde herencia → handler retorna 500 (no 401). Test `test_invalid_external_token_maps_to_401`.
- M2: si `JWKSFetchError` pierde `TransientError` → no `retry=true`. Test `test_jwks_fetch_error_is_retryable`.
- M3: si `EmailNotVerifiedError` pierde `InvalidCredentialsError` → handler retorna 500. Test `test_email_not_verified_maps_to_401_via_mro`.
- M4: si alguien elimina `except EmailNotVerifiedError` en oauth_resolver → test source-grep falla.
- M5: si alguien elimina `except InvalidExternalTokenError` en oauth_resolver → test source-grep falla.

**Resultado T2.8**: 28 tests, todos verdes. Cobertura clases D6 (3 declaraciones + error_code) = 100%.

**T2.9 — test_resolver elimina TRES `RuntimeError` (no solo línea 193 spec D6)**:

| Línea | Caso                                       | Antes               | Después                                 |
|-------|--------------------------------------------|---------------------|------------------------------------------|
| 81    | Import-time guard `env == prod`           | `RuntimeError`      | `ConfigError(error_code="config.test_resolver_in_prod")` |
| 166   | Request-time `postgres_dsn` vacío          | `RuntimeError`      | `ConfigError(error_code="config.test_resolver_missing_dsn")` |
| 193   | Upsert RETURNING None (D6 literal)        | `RuntimeError`      | `DataCorruptionError(error_code="data.test_resolver_upsert_no_row")` |

**Justificación clasificación** (rubber-duck pre-RED):
- Líneas 81+166 son **errores de configuración** del backend (test_resolver cargado donde no debe / config DB faltante). `ConfigError(ProgrammerError)` mapea a HTTP 500 y permite distinguir bugs de config en logs. Spec D6 sólo menciona explícitamente línea 193, pero tasks.md T2.9 criterio "grep verifica que no queda RuntimeError(" obliga a eliminar las 3 → opté por `ConfigError` (consistente con AC14 fail-fast `log_salt`).
- Línea 193 sigue spec D6 verbatim: `DataCorruptionError` (HTTP 409). Coherente con docstring `framework/errors.py:80`: "Ejemplo: upsert que debía retornar fila no retorna ninguna" — caso EXACTO. Sin contradicción ADR-004 ↔ `_STATUS_MAP` (a diferencia de RD10-3 oauth_resolver).

**Mutation tests M1-M3 (test_test_resolver_classification.py)**:
- M1: si línea 81 → `BaseException` genérica → silent bootstrap en prod (riesgo seguridad). Test `test_prod_guard_raises_config_error_not_runtime_error`.
- M2: si línea 166 → silent → endpoint cae sin causa visible. Test `test_upsert_raises_config_error_when_dsn_missing`.
- M3: si línea 193 → `ProgrammerError` → HTTP 500. Test `test_upsert_raises_data_corruption_when_returning_none` lock-in del 409.
- Grep guard: `test_no_runtime_error_remaining_in_test_resolver_module` falla si vuelve a aparecer `raise RuntimeError(`.

**Test isolation fix** (descubierto post-GREEN):
- `TestProdGuardClassification` hace `sys.modules.pop("framework.auth.test_resolver", None)` para forzar re-import con env mockeado.
- Eso invalida cualquier referencia previa al módulo. `TestPostgresDsnFailFast` y `TestUpsertReturningNone` fallaban en suite completa porque su `from framework.auth import test_resolver as tr` a nivel módulo apuntaba a la versión vieja.
- **Fix**: import + pop dentro del cuerpo de cada test, antes del `patch.object(tr, ...)`. Lock-in en suite completa: **336/0/0**.

**Backward compat existing tests**:
- `test_test_resolver.py::test_guard_raises_when_prod_env` actualizado: `pytest.raises(RuntimeError, ...)` → `pytest.raises(ConfigError, ...)`. Resto de tests del módulo intactos.

**Verificación final post rubber-duck T2.8+T2.9**:
- Tests añadidos: 28 (T2.8) + 7 (T2.9) = +35.
- Suite completa: 301 → **336 passed, 0 failed, 3 deselected** (23.39s).
- Coverage líneas modificadas: **100%** en clases D6 (external_validators/external_jwks) y en las 3 ramas RuntimeError→ConfigError/DataCorruptionError (test_resolver).
- Lint módulos T2.8/T2.9: All checks passed.
- Grep guard: `raise RuntimeError(` ausente en `test_resolver.py` ✅.
- 0 deuda técnica nueva. Pre-existing I001 en `api/auth.py` + `lookup_cache.py` siguen pendientes (fuera de scope T2.8/T2.9 — corresponden a T2.10/T2.11 cleanup).

**Rubber-duck #11 — gaps cerrados post T2.8/T2.9 (regla cero-deuda)**:

| # | Hallazgo | Severidad | Acción |
|---|---|---|---|
| **RD11-1** | `external_jwks.py:9` docstring decía "JWKSFetchError → 401 al cliente" — drift post-T2.8 porque por MRO ahora JWKSFetchError mapea a 503 (lo que se convierte a 401 es la captura+re-raise en `_verify_with_jwks`, no la clase por sí sola). Lección RD10-1 reaplicada: docs drift ≠ runtime, debe verificarse contra implementación post-cambio. | medium (docs drift idéntica patrón RD10-1) | ✅ **CERRADO**: docstring reescrito explicando MRO 503 default + path InvalidExternalTokenError 401 cuando captured en `_verify_with_jwks`. |
| **RD11-2** | `spec.md` §13 línea 215 listado de archivos modificados decía "test_resolver.py # MOD: RuntimeError → DataCorruptionError" — describe solo 1 de los 3 cambios reales (T2.9 eliminó 3 RuntimeError porque tasks.md criterio "grep verifica no queda RuntimeError(" es más amplio que el D6 verbatim). | low (spec layout drift, no AC) | ✅ **CERRADO**: PATCH spec → 0.1.2. Línea 215 documenta 3 changes: 1×DataCorruptionError (D6 línea 193) + 2×ConfigError (líneas 81+166 hardening fail-fast). Cascada plan@0.1.2 + tasks@0.1.2. D6 (línea 68 spec / línea 405 ADR-004) se mantiene como decisión histórica enfocada en el caso upsert. |
| **RD11-3** | `oauth_resolver._users_repo():72` `raise RuntimeError("...requiere [storage].postgres_dsn configurado")` — pre-existing RuntimeError en bootstrap fail-fast, FUERA del scope literal de T2.7/T2.9 pero **dentro del spirit del feature observability-and-error-handling** (D6 establece taxonomía coherente para auth). Detectado por grep `raise RuntimeError(` post T2.9. | medium (taxonomía inconsistente intra-módulo auth) | ✅ **CERRADO T2.15**: extracto a `ConfigError(ProgrammerError)` con `error_code="config.oauth_resolver_missing_dsn"`. Test existente `test_users_repo_factory_raises_when_postgres_dsn_missing` reescrito (espera ConfigError + verifica error_code). Suite 336 passed. Grep `raise RuntimeError(` en `oauth_resolver.py`: 0 matches ✅. Bump tasks/plan → 0.1.3 (añadido T2.15 + T2.16). |
| **RD11-4** | `users_repo.upsert_on_login:150` `raise RuntimeError("upsert_on_login no retornó fila")` — patrón IDÉNTICO a D6 línea 193 (`test_resolver` upsert sin fila), pero en otro módulo (`users_repo`). **Doble fix arquitectural requerido**: (a) raise `DataCorruptionError` desde users_repo; (b) en `oauth_resolver.resolve_oauth_user` añadir `except AppError: raise` ANTES del catch-all `except Exception` (línea 186) porque actualmente el catch-all RE-CLASIFICA cualquier AppError como ProgrammerError, perdiendo la clasificación DataCorruptionError. | medium-high (taxonomía + arquitectura catch-all hierarchy) | ✅ **CERRADO T2.16**: (a) users_repo importa `DataCorruptionError` y raise con `error_code="data.users_upsert_returned_no_row"` + message sin PII (no incluye provider/email/subject); (b) oauth_resolver añade `except AppError: raise` como PRIMER except del segundo try block (línea 159, antes de psycopg.OperationalError línea 170, IntegrityError/DataError línea 185 y catch-all Exception línea 203). 8 tests añadidos: 4 unit (DataCorruption + anti-PII + happy + grep guard) + 4 integration en oauth_resolver (DataCorruption preserved + BusinessRule preserved defensive + no critical log on preservation + anti-leak cross-layer). Coverage oauth_resolver 100% (73/73). Suite **344 passed**. Grep `raise RuntimeError(` en `framework/auth/`: **0 matches** ✅. D6 ahora full. |

**Regla aprendida T2.16 (incorporar a plan boundary patterns)**:
- En cualquier boundary con catch-all `except Exception`, si código aguas abajo puede raise AppError ya clasificada, OBLIGATORIO añadir `except AppError: raise` como PRIMER except del bloque try.
- Justificación: sin esto, el catch-all reclasifica silenciosamente toda AppError como ProgrammerError (taxonomía D1/D6 rota, HTTP status incorrecto, error_code falso).
- Observabilidad: el `except AppError: raise` NO debe loggear (sería ruido + falso positivo de alerta) — el observability ya lo emitió el código que raised la AppError originalmente. Test `test_preserved_app_error_does_not_emit_critical_log` enforza esto.
- Esta regla debe aplicarse a TODOS los boundaries con catch-all del framework (próximos PRs: bootstrap.lifespan, providers, workflows_router). Tracked como `boundary-pattern` ADR-004 §6 extension (posible PATCH ADR-004 en SHIP final).

**Justificación SDD PATCH spec 0.1.1 → 0.1.2 (RD11-2)**:
- Tipo: **redacción / alineación de layout con realidad implementada**. No cambia AC ni contrato externo.
- Criterio SDD §11 Versionado: "Redacción, aclaración o cambio interno sin contrato → PATCH". Cumple.

**Justificación SDD PATCH tasks 0.1.3 → 0.1.4 + plan 0.1.3 → 0.1.4 (T2.16 closed)**:
- Tipo: **completion de task previamente trackeada `todo`**. Misma generalización D6 ya documentada en bump anterior.
- Spec NO cambia: D6 sigue siendo decisión histórica del upsert; los nuevos archivos siguen el patrón sin contradecir.
- Adicional: typo cleanup `MilukaError` → `AppError` en plan.md / tasks.md / feature.yaml (cero deuda documental: la clase runtime se llama `AppError`).

**Re-verificación post T2.16 (RD11 fully closed)**:
- Tests: **344 passed** (336 + 4 unit T2.16 users_repo + 4 integration T2.16 oauth_resolver).
- Lint módulos T2.8/T2.9/T2.15/T2.16: All checks passed.
- Grep "→ 401 al cliente" en `framework/auth/`: 0 matches drift ✅.
- Grep `raise RuntimeError(` en `framework/auth/`: **0 matches** ✅ (D6 full).
- Grep `MilukaError` typo en FEATURES/: 0 matches ✅ (corregido a AppError).
- Grep versiones stale `spec@0.1.[01]|plan@0.1.[0-3]|tasks@0.1.[0-3]` en FEATURES/: 0 matches consistentes con bumps actuales.
- Catch ordering oauth_resolver.py: `except AppError` (L159) → `except psycopg.OperationalError` (L170) → `except (IntegrityError, DataError)` (L185) → `except Exception` (L203) ✅.
- **D6 ahora FULL**: taxonomía consistente en todo `framework/auth/` (5 archivos: test_resolver, external_validators, external_jwks, oauth_resolver, users_repo).
- 0 deuda técnica oculta RD11. T2.16 cerrado.

### H-2.14 — Rename `MilucaError` → `AppError` (D7) — lenguaje ubicuo técnico (post-RD11)

**Contexto**: tras cerrar RD11/T2.16, auditoría reveló que toda la taxonomía de errores usaba `MilucaError` como nombre raíz — branding del producto en lugar de lenguaje ubicuo técnico. El concepto correcto es `AppError` (error tipado de aplicación). Cambio semántico, NO funcional: HTTP status mapping, error_code values de subclases, retry semantics, handlers globales y MRO permanecen idénticos.

**Alcance del rename**:

| Categoría | Cambio | Archivos |
|---|---|---|
| Clase raíz taxonomía | `MilucaError` → `AppError` | `framework/errors.py` |
| Imports + type hints | `MilucaError` → `AppError` | `framework/api/error_handlers.py`, `framework/api/server.py`, `framework/auth/oauth_resolver.py` |
| Handler global fn name | `_miluca_error_handler` → `_app_error_handler` | `framework/api/error_handlers.py` |
| Log event_code | `"http.miluca_error"` → `"http.app_error"` | `framework/api/error_handlers.py` |
| Log message | `"unclassified MilucaError"` → `"unclassified AppError"` | `framework/api/error_handlers.py` |
| Boundary pattern | `except MilucaError: raise` → `except AppError: raise` | `framework/auth/oauth_resolver.py` |
| Test fn names | `test_*_miluca_error_*` → `test_*_app_error_*` | 6 test files |
| Test helpers | `_build_app_with_base_miluca_error` → `_build_app_with_base_app_error` | `tests/integration/framework/test_error_handlers.py` |
| Docs SDD | `MilucaError` → `AppError` | spec.md, plan.md, tasks.md, feature.yaml |
| ADR-004 | `MilucaError` → `AppError` + D7 nueva decisión | docs/adrs/ADR-004 |
| CONTEXT.md | `MilucaError` → `AppError` (clase raíz taxonomía) | CONTEXT.md |

**Decisiones de scope (preservar para no romper contrato externo)**:

| Símbolo | Decisión | Justificación |
|---|---|---|
| `AppError.error_code = "miluca.unknown"` (default literal) | **Preservar** | Es valor de contrato externo: consumidores (frontend, dashboards, alertas) pueden filtrar por este string. Renombrar requeriría bump MAJOR. Aplica sólo al antipattern `raise AppError(...)` sin subclase. Documentado como decisión consciente en D7. |
| `miluca_app` (Postgres role en `users_repo.py:10`) | **Preservar** | Es nombre de rol Postgres en infra del producto, no clase de framework. Distinto concepto. |
| `miluca_test_app` (Postgres role en `test_rls_users.py`) | **Preservar** | Idem rol Postgres. |
| `miluca_secret` (string literal en tests `test_oauth_resolver.py`) | **Preservar** | Test fixture string para redaction test — branding intencional para probar PII guard. |
| `evidencias/pr1/pytest_framework_verbose.txt` + `evidencias/pr2/t2_16_users_repo_data_corruption.txt` | **Preservar (snapshots inmutables)** | Per SDD §3, snapshots no se modifican post-creación. Contienen `MilucaError` como historia fáctica del momento. |

**Por qué NO alias `MilucaError = AppError`**:
- Per regla cero-deuda: alias preservaría el nombre incorrecto e invitaría a nuevos usos. La criterio explícito del rename: "No se introduce alias MilucaError = AppError, porque eso preservaría el nombre incorrecto y perpetuaría deuda técnica."

**Validación post-rename**:
- Tests: **344 passed, 0 failed, 3 deselected** (22.83s). Suite IDÉNTICA pre/post — confirma rename semántico sin cambio funcional.
- Ruff archivos tocados: All checks passed (post auto-fix I001 import order).
- Grep `MilucaError` en `backend/src + backend/tests + docs + FEATURES + CONTEXT.md` excluyendo snapshots inmutables: **0 matches** ✅.
- Grep `miluca_error` excluyendo snapshots: **0 matches** ✅.
- Status HTTP mapping verificado idéntico (`_STATUS_MAP` solo cambió `MilucaError: 500` → `AppError: 500`).
- error_code values de subclases idénticos: `business.rule_violation`, `transient.unavailable`, `auth.provider_unavailable`, `auth.invalid_credentials`, `data.corruption`, `programmer.bug`, `config.invalid` ✅.
- Boundary pattern oauth_resolver.py:159 ahora `except AppError: raise` ✅.

**Justificación SDD PATCH spec 0.1.2 → 0.1.3 + plan/tasks → 0.1.5 (D7 rename)**:
- Tipo: **rename semántico de identificador raíz de taxonomía**. No cambia AC, no cambia error_code values, no cambia HTTP status, no cambia retry semantics, no cambia handler routing, no cambia envelope shape.
- Spec SE bumpea: el spec referencia `MilucaError` en §5.1 (D1), §13 (archivos), AC2/AC4, mapping table — todos referencian la clase raíz por nombre. Rename del nombre raíz es cambio textual del spec → PATCH per §11 ("Redacción, aclaración o cambio interno sin contrato → PATCH").
- Plan/tasks bumpean en cascada porque referencian spec@0.1.3 actualizado.
- ADR-004 D7 añadido (sin bump ADR — D7 es decisión nueva dentro del mismo ADR; ADR es proposed → accepted post-feature SHIP).

**Lección aprendida (incorporar a guidelines del proyecto)**:
- Auditar branding del producto en identificadores de framework debe ser parte de la fase REVIEW. "AppError" describe el concepto; "MilucaError" mezcla branding con contrato técnico. Mismo principio aplica a futuras clases base, decorators, helpers de framework.

### H-2.15 — Cierre T2.10 + T2.3 + T2.11 (AC1 + reducción BLE allowlist) con TDD obligatorio

**Contexto**: tras cerrar rename AppError, quedaban 3 tasks pendientes del PR 2 vinculadas a AC1 ("excepciones clasificadas + log estructurado en boundaries"). El usuario invocó la regla "TDD first en todo momento" — todo cambio debe iniciar con un test que falle antes de la implementación.

**T2.10 — external_jwks structured logging (AC1)**:

| Acción | Decisión | Justificación |
|---|---|---|
| Path 1: stale-served | `_logger.warning("auth: JWKS fetch failed, serving stale cache", event_code="auth.jwks_fetch_failed", jwks_uri, error_type, stale_served=True)` | Operator debe saber que el cache está sirviendo modo degradado para correlacionar con incidentes del proveedor (Google/Microsoft) y reaccionar antes de que el TTL real expire. |
| Path 2: no-cache | mismo schema con `stale_served=False`, después raise JWKSFetchError | Operator necesita visibilidad ANTES de la 503 que verá el cliente. Sin log, JWKSFetchError aparece sin contexto en el handler global. |
| Anti-leak | `error=str(exc)` NO emitido — solo `error_type` (clase) | httpx exception messages pueden contener URLs internas, tokens en query strings, hostnames. Mutation: si alguien añade `error=str(exc)` → test `test_fetch_error_log_does_not_leak_exception_message` FAIL. |
| Inline noqa | `# noqa: BLE001 - last-resort: JWKS HTTP fetch boundary (httpx + json may raise diverse types: ConnectError, TimeoutException, HTTPStatusError, JSONDecodeError, ValueError); structured warning below emits classification` | Catch-all justificado: el SDK httpx + Python json + el propio JWKSFetchError pueden raise tipos diversos en este boundary. Clasificación se hace via `error_type` en el log structured. |

**T2.3 — credential_provider classify (AC1)**:

| Acción | Decisión | Justificación |
|---|---|---|
| Except clause #1 (narrowest) | `except CredentialUnavailableError` → WARNING `event_code="credential.unavailable"` | Chain agotado típicamente = dev sin `az login`. WARNING (no ERROR) para no escalar a alerta. |
| Except clause #2 | `except ClientAuthenticationError` → ERROR `event_code="credential.client_auth_failed"` | AAD rechazó credenciales = config inválida en prod (MI sin permisos, wrong tenant). ERROR para escalar. |
| Except clause #3 (catch-all) | `except Exception` → ERROR `event_code="credential.probe_unexpected"` + inline noqa | Bug genuino no clasificable. Distinto event_code para que dashboards puedan alertar separado. Inline noqa justifica que async azure SDK puede raise tipos no en jerarquía pública (httpx, ssl, anyio). |
| **Orden crítico** | `CredentialUnavailableError` DEBE ir antes de `ClientAuthenticationError` | `CredentialUnavailableError` ES subclase de `ClientAuthenticationError` (azure.identity hierarchy). Si se invierte el orden, el branch unavailable nunca se ejecuta (mutation detectada por `test_credential_provider_classifies_credential_unavailable_error`). |

**T2.11 — BLE allowlist cleanup**:

| Acción | Decisión | Justificación |
|---|---|---|
| Eliminadas 6 entradas | `foundry_provider`, `blob_provider`, `credential_provider`, `lifespan`, `oauth_resolver`, `external_jwks` | Todas ya con inline `# noqa: BLE001 - <razón>` post refactors T2.x. Per-file ignore = redundante. |
| Quedan 5 entradas | `registry`, `storage_provider`, `workflows_router`, `history_provider/registry`, `history_provider/adapters/file_storage_adapter` | Tracked para PR 3 / future tasks: requieren refactor + justificación inline antes de remover del allowlist. |
| ERA001 pre-existente en `config.py` | Inline `# noqa: ERA001 - section header, not commented-out code` | Falso positivo del linter (sección header `# Settings (top-level)`). Aplicado para no romper full-repo `ruff check`. |

**Coverage gates aplicados (regla H-2.11 "cero código sin test")**:

| Módulo | Coverage previo | Coverage final | Tests añadidos |
|---|---|---|---|
| `framework.auth.external_jwks` | ~87% (lines 93, 136, 141-147 missing) | **100% (67/67)** | 3 T2.10 (logging) + 4 coverage gates (response sin keys / concurrent collapse / find_key happy / find_key uncached) |
| `framework.core.bootstrap.providers.credential_provider` | ~84% (lines 92-101 missing) | **100% (38/38)** | 4 T2.3 (auth / unavailable / catch-all / anti-leak) + 4 coverage gates (happy / shutdown / shutdown noop / mount) |

**Rubber-duck #12 — gaps cerrados post T2.10/T2.3/T2.11**:

| # | Hallazgo | Severidad | Acción |
|---|---|---|---|
| RD12-1 | Test inicial T2.10 usaba `caplog.at_level(...)` + `structlog.reset_defaults() + configure(stdlib.LoggerFactory)`. Funcionaba al correrlo aislado pero **fallaba al correr la suite completa** porque el conftest global ya tiene structlog configurado con `PrintLoggerFactory()` — el setup local conflictúa con el cache `cache_logger_on_first_use=True` y deja a otros tests sin output capturable. | medium-high (test isolation fragility) | ✅ **CERRADO**: refactor a `structlog.testing.capture_logs()` (helper nativo de structlog que intercepta sin re-configurar). 100% test isolation. Suite completa 359/0/0. |
| RD12-2 | TDD inicial T2.3 colocó `except ClientAuthenticationError` ANTES de `except CredentialUnavailableError`. Test unavailable empezó a fallar tras GREEN. Investigación reveló que `CredentialUnavailableError(ClientAuthenticationError)` — orden inverso correcto = narrowest-first. | high (silent classification bug) | ✅ **CERRADO**: reordenado a narrowest-first. Test `test_credential_provider_classifies_credential_unavailable_error` ahora pasa Y previene la regresión: si alguien invierte el orden de los excepts, el test FAIL inmediatamente. |
| RD12-3 | TDD inicial T2.10 `test_fetch_response_without_keys_array_raises_jwks_fetch_error` esperaba el mensaje "no 'keys' array" directamente del JWKSFetchError raised. Fall: el outer try/except envuelve cualquier Exception (incluido JWKSFetchError) → re-raise "failed to fetch JWKS... and no cached fallback". | low (test assertion drift, no behavior) | ✅ **CERRADO**: assertion ajustada a `exc_info.value.__cause__` para verificar la cadena raise-from preservada. Mutation: si alguien rompe el `from exc` en el outer except, `__cause__` queda None y el test FAIL. |
| RD12-4 | 24 ruff errors ERA001/I001/F401 en `tests/integration/test_analysis_routes.py`, `tests/integration/test_pdfs_*`, `tests/unit/workflows/test_*` — pre-existentes, NO en scope observability. | informational (out of scope) | ✅ **Documentado** como tracked por feature `analisis-pdf-bcp-visa`. Lint scope T2.3/T2.10/T2.11: All checks passed. |

**Re-verificación post T2.10/T2.3/T2.11**:
- Suite full: **359 passed, 0 failed, 3 deselected** (was 344 post-rename, +15 tests).
- Coverage `external_jwks` + `credential_provider` = 100%.
- Lint scope (6 src + 2 tests): All checks passed.
- BLE allowlist: 11 → 5 entries en `pyproject.toml`.
- Grep `MilucaError` excluyendo snapshots: **0 matches** ✅ (rename preservado).
- Grep `raise RuntimeError(` en `framework/auth/`: **0 matches** ✅ (T2.16 preservado).
- AC1 PR 2 scope ahora FULL: external_jwks + credential_provider clasifican excepciones específicas con structured logging.

**Justificación SDD bumps**:
- Plan 0.1.5 → 0.1.6: H-2.15 documentado.
- Tasks 0.1.5 → 0.1.6: T2.3, T2.10, T2.11 marcados done con TDD detallado.
- Spec sin cambio (AC1 ya estaba documentado; ahora cumplido).
- ADR-004 sin cambio (D7 sigue válido).

### H-2.16 — Cierre PR 3: SSE envelope canónico + 4-criteria audit + cero allowlist (AC5/AC6/AC8/AC12 + AC1 final)

**Contexto**: PR 3 cierra el feature `observability-and-error-handling@0.1.0` en framework. Objetivos del usuario explícitos:
1. Eliminar las **5 allowlist BLE restantes** en `pyproject.toml`.
2. Cerrar **AC3/4/5/6/8/12** (SSE envelope sin filtraciones + PII enforcement + provider classification).
3. Verificar que **cada `except Exception`** en `backend/src/framework/` cumple los 4 criterios: boundary justification, exc_info policy, typed classification, anti-PII sanitization.

**Auditoría inicial**:
- BLE allowlist: **5 entries** (`registry`, `storage_provider`, `workflows_router`, `history_provider/registry`, `file_storage_adapter`).
- Census `except Exception` en framework: **13 catches** distribuidos en 8 archivos.
- 3 deudas REALES identificadas: `workflows_router.py:72` (envelope leak `str(exc)` + sin `event_code`), `file_storage_adapter.py:54` (bare swallow sin log ni noqa), `registry.py:97` (sin inline noqa + `error=str(exc)` inconsistente con politica anti-PII).

#### T3.1 + T3.2 + T3.9 — workflows_router SSE envelope canónico (AC5/AC6/AC8)

| Acción | Decisión | Justificación |
|---|---|---|
| `_classify_for_envelope(exc, correlation_id) -> dict` puro | Función separada del caller; sin I/O ni logger | Spec §5.6 separa clasificación (pura, testeable) de logging (efecto). El classifier devuelve solo el envelope; el caller decide qué loggear. KISS + testability. |
| Orden MRO: `AuthProviderError` ANTES de `TransientError` | `AuthProviderError(TransientError)` — narrowest-first | Misma lección que T2.3 (`CredentialUnavailableError < ClientAuthenticationError`). Si se invierte, AuthProvider nunca emite canonical message y filtra `str(exc)`. Mutation test parametrizado lo cubre. |
| AuthProviderError + InvalidCredentialsError → CANONICAL message | `"Authentication provider unavailable."` / `"Invalid credentials."` — NO `str(exc)` | Provider messages pueden contener tenant_ids, JWKS URIs, tokens, emails. AC8 explícito. Mutation: si alguien cambia a `str(exc)`, test `test_auth_provider_does_not_leak_str_exc` FAIL. |
| BusinessRuleError + TransientError → `str(exc)` permitido | message = `str(exc)` | Spec §5.6: workflow author OWNS la cadena de estos casos (es contrato negocio user-facing). Distinto de AppError genérico. |
| `ProgrammerError`, `DataCorruptionError`, AppError base, Exception desconocida → `internal` | message = `f"Internal error. Reference: {correlation_id}"` — NO `str(exc)`, NO `type(exc).__name__` | Cliente no debe poder distinguir bug Python (ZeroDivisionError) de DataCorruption interno. Ambos = "internal" desde su perspectiva. AC6 explícito. |
| `internal` SIEMPRE loguea CRITICAL antes del envelope | `logger.critical(..., event_code="workflow.stream_error_internal", error_type=type(exc).__name__, exc_info=True)` | Operator debe ver el bug INMEDIATO en logs (con stacktrace) mientras el cliente recibe envelope sanitizado. AC6 + AC8. |
| Casos clasificados → WARNING `event_code="workflow.stream_error_classified"` | Distinto event_code de internal | Permite dashboards separar bugs (alert pageable) de business/transient (esperados). |
| Sin campo `code` legacy | Solo `error_code` | D4 spec §5.6: envelope canonical sin duplicación. Mutation test: `assert "code" not in content`. |
| Inline noqa BLE001 con justificación | `# noqa: BLE001 - last-resort: SSE stream boundary; classifier sanitizes, log critical fires` | El boundary es legítimo (cliente recibe SSE no puede crashear la conexión). Justifica que la clasificación + log están en la misma función. |
| `correlation_id` desde `request.state.correlation_id` | Fallback a `validate_correlation_id(None)` si middleware no aplicado | Robusto a tests que no monten `RequestIdMiddleware`. |
| Coverage gate KISS | Eliminada rama defensive `elif isinstance(exc, AppError)` | Era dead branch (no se podía construir test) → "no deuda" prohíbe untestable. |
| 16 unit tests + 9 integration tests | TDD RED → GREEN paso a paso | RED inicial falló por `ImportError` (esperado). Bug encontrado durante implementación: `_resolve_current_user` no existe, es `resolve_current_user`. Bug encontrado durante integration: factories sin `yield` son coroutines, NO async generators → `_to_async_iter(coroutine)` raise `TypeError`. Fix: añadir `yield {...}` antes del `raise`. |

#### T3.7 — file_storage_adapter typed classification (AC1 extensión)

| Acción | Decisión | Justificación |
|---|---|---|
| `except Exception:` bare swallow | Reemplazado por `except (json.JSONDecodeError, ValidationError, ValueError) as exc:` | Narrow boundary sin necesitar `# noqa: BLE001` (sale del scope de `BLE001`). Estos son los 3 tipos esperables en JSON line corruption. Cualquier otro (OSError, MemoryError) propaga. |
| `line_number` en log | `enumerate(f, start=1)` provee numeración 1-based | Operator puede localizar la línea corrupta en el archivo sin descifrar offsets. |
| Estructura del warning | `event_code="file_storage.corrupted_line_skipped"`, `path=str(self._path)`, `line_number=line_num`, `error_type=type(exc).__name__`, **NO `line=raw_content`** | AC4/AC12: el contenido raw puede contener PII (user history items con paths con user_id). Solo metadata: path del archivo, número de línea, tipo de error. |
| 3 tests TDD | (a) corrupted JSON line → skip + warning, (b) validation error → skip + warning, (c) IO error (chmod 000) → PROPAGA (no se traga) | Mutation guards: si alguien re-añade bare except, test (c) FAIL (debería propagar pero quedaría tragado). |

#### T3.6 + registry.py:97 + blob_provider — preservar stacktrace

| Acción | Decisión | Justificación |
|---|---|---|
| `history_provider/registry.py` log | Añadido `event_code="storage.provider_probe_failed"` | Coherencia con namespace `storage.*` del spec §3. |
| `registry.py:97` shutdown | `error=str(exc)` → `error_type=type(exc).__name__` + `event_code="bootstrap.shutdown_error"` + inline noqa | `str(exc)` puede leak. `error_type` es siempre seguro (class name). |
| `blob_provider.py:51` + `:90` | Añadido `logger.error(..., exc_info=True, event_code=...)` ANTES de `return HealthResult(ok=False, detail=error_type)` | **Bug encontrado durante audit**: el bare `except Exception as exc: return HealthResult(ok=False, detail=str(exc))` perdía stacktrace silenciosamente. Operator veía health=degraded sin contexto. Fix: log critical con `exc_info=True` antes del return. Mismo patrón que `mark_mount_failed`. |

#### T3.8 — BLE allowlist = 0 (AC1)

| Estado | Entries removidas | Justificación |
|---|---|---|
| Antes PR 3 | 5 entries | `registry`, `storage_provider`, `workflows_router`, `history_provider/registry`, `file_storage_adapter`. |
| Después PR 3 | **0 entries** (framework) | Cada `except Exception` ahora tiene inline `# noqa: BLE001 - <razón>` con justificación concreta. |
| Único restante | `"__init__.py" = ["F401"]` | NO relacionado a BLE — es para re-exports legítimos. |
| Comentario en pyproject | "La regla cero-deuda prohíbe añadir nuevas entradas sin ADR" | Hace visible cualquier intento futuro de agregar allowlist temporal en PR review. |

#### T3.10 + T3.11 — PII enforcement programático (AC4/AC12)

| Acción | Decisión | Justificación |
|---|---|---|
| `tests/integration/framework/test_pii_enforcement.py` | 2 tests con regex multi-línea que grepa `logger.<level>(..., user_id=<raw>, blob_path=<raw>, email=<raw>)` en todos los `.py` de `src/framework/` | AC12 se vuelve **CI-guarded** y no solo manual. Si en futuro alguien añade `logger.info(..., user_id=raw)`, el test FAIL al PR. |
| Allowlist | `utils/pii.py` (define los helpers), `auth/current_user.py` (mantiene `user_id` en estructura interna, no en log emit) | Falsos positivos legítimos. |
| Acepta valores ya redactados | `user_id_hash=`, `blob_ref=`, `*_hash=` permitidos | El test enforcement = no raw, no = no telemetría. |

#### 4-criteria audit (rubber-duck final — programmatic)

**Script Python in-line** (camina `framework/`, encuentra cada `except Exception`, examina ventana de 30 líneas):

| Criterio | Verificación |
|---|---|
| (a) Boundary justification | Inline `# noqa: BLE001 - <razón>` en la línea del except |
| (b) exc_info policy | `exc_info=True` en el primer logger.* posterior, O delega a helper (`mark_mount_failed`) |
| (c) Typed classification | `event_code=`, `error_type=`, O delega a helper, O `raise ...Error(...) from exc` |
| (d) Anti-PII sanitization | NO `str(exc)` ni `f"...{exc}..."` directo a log/return user-facing |

**Resultado**: **13/13 OK** después de los fixes (5 inicialmente REVIEW eran (3) delegaciones a `mark_mount_failed` correctas + (2) genuine bugs en `blob_provider:51/90` ya fixed).

**Lecciones aprendidas (incorporar a guidelines)**:
1. **`async def f(...): raise X`** sin `yield` es **coroutine**, NO async generator. En tests SSE, las factories deben yield antes del raise para ser async iterators reales.
2. **`mark_mount_failed` helper** centraliza los 4 criterios en un solo lugar — auditorías futuras DEBEN reconocer el patrón delegado para evitar false positives.
3. **`blob_provider` perdía stacktrace** antes de PR 3 (bare except → return). Fix: log critical con exc_info=True ANTES del return. Patrón aplicable a cualquier provider que retorne `HealthResult(ok=False)`.
4. **KISS sobre defensive code**: rama `elif isinstance(exc, AppError)` en `_classify_for_envelope` era untestable (classifier ya cubría AppError sin tocar esa rama). Eliminada → coverage 100% sin trampas.
5. **PII enforcement como test**: convertir el grep manual T3.10 en test programático T3.11 transforma una check humana en CI-guarded. Anti-drift.
6. **`event_code` namespacing**: `bootstrap.*` (7), `auth.*` (5), `workflow.*` (3), `storage.*` (1), `file_storage.*` (1), `credential.*` (3). Naming convention propuesta para PRs futuros: `<subsystem>.<verb_or_state>`.

**Re-verificación PR 3**:
- Suite full: **391 passed, 0 failed, 3 deselected** (+32 vs 359 PR 2 baseline).
- Coverage `workflows_router` = **100% (56/56)**.
- Coverage `file_storage_adapter` = **100% (83/83)**.
- Lint `src/framework/` + tests tocados: **All checks passed**.
- BLE allowlist framework: **5 → 0**.
- 4-criteria audit: **13/13 OK** (14 grep matches − 1 comentario referencial en `oauth_resolver.py:163`).
- AC5 (envelope canonical), AC6 (internal no leak), AC8 (auth no leak), AC12 (PII enforced): **FULL**.
- AC4 (correlation_id en cada log de error): cubierto por structlog contextvars + RequestIdMiddleware.

**Rubber-duck #13 final (post-doc updates) — gaps detectados y cerrados**:

| # | Hallazgo | Severidad | Acción |
|---|---|---|---|
| RD13-1 | `CONTEXT.md` línea 114 todavía decía "body de errores **Miluca**" (legado del rename D7 — la celda `correlation_id` de la tabla §"Errores y observabilidad" no fue actualizada en H-2.14). El usuario del rename request lo había pedido explícitamente como punto 8: "Actualizar CONTEXT.md: en 'Errores y observabilidad', la raíz de la taxonomía debe ser AppError, no MilucaError". | medium (doc drift contractual) | ✅ **CERRADO**: línea 114 actualizada a "body de errores `AppError`". Grep `Miluca` en `CONTEXT.md + docs + spec/tasks/feature.yaml` excluyendo (a) snapshots inmutables (evidencias/pr1/, pr2/), (b) referencias históricas explícitas en plan.md H-2.14, (c) constantes preservadas (`miluca_app`, `miluca.unknown`, `miluca_secret`) = **0 matches** ✅. Suite 391 verde post-fix. |
| RD13-2 | `tasks.md` originalmente declaraba "13 catches" en DoD PR 3, pero `grep -RIn "except Exception" src/framework/` retorna 14 matches. Verificado: 1 es comentario en `oauth_resolver.py:163` documentando el catch-all (`# `except Exception` línea ~191 reclasificaría toda AppError como ProgrammerError...`). Catches REALES = 13. | informational (precisión doc) | ✅ **CERRADO**: DoD line aclara "14 grep matches (1 es comentario referencial en `oauth_resolver.py:163` documentando catch-all en línea ~191) = **13 catches reales** auditados". |
| RD13-3 | `tasks.md` T3.5 originalmente reportaba "3 matches `event_code="workflow`". Re-grep real: 2 matches (`stream_error_internal`, `stream_error_classified`). DoD threshold pide ≥ 2 — cumple, pero el conteo doc era impreciso. | informational | ✅ **CERRADO**: T3.5 actualizado a "**2 matches** (== 2 mínimo)". |
| RD13-4 | `tasks.md` T3.3 originalmente reportaba "7 matches `event_code="bootstrap`". Re-grep real: 9 matches (8 emits reales + 1 referencia en docstring `base.py:67`). DoD threshold pide ≥ 6 — cumple, pero el conteo doc era impreciso. | informational | ✅ **CERRADO**: T3.3 actualizado a "**9 matches** (8 emits + 1 docstring), >= 6". |

**Lección meta RD13-1**: el rename D7 (H-2.14) listó como "alcance" el CONTEXT.md ("`MilucaError` → `AppError` (clase raíz taxonomía)" en plan.md§9 línea 452), pero el grep verificador de H-2.14 corrió SOLO sobre `backend/src + backend/tests + docs + FEATURES`, NO sobre `CONTEXT.md` en root. Esto dejó pasar el residuo "errores Miluca" en CONTEXT.md línea 114 sin detectarlo. Lección para futuros renames: **el grep guard del rename debe incluir EXPLÍCITAMENTE todos los paths declarados en alcance** (CONTEXT.md, ADRs, FEATURES) y debe correrse antes de marcar la task done — no en `# Validaciones obligatorias` opcionales.

**Justificación SDD bumps**:
- Plan 0.1.6 → 0.1.7: H-2.16 documentado (con RD13 cierre).
- Tasks 0.1.6 → 0.1.7: T3.1–T3.11 marcados done con TDD evidence detallado; T3.12 skipped justificado (cubierto por T3.9); T3.13–T3.15 quedan todo (SHIP requiere autorización explícita).
- Spec sin cambio (todos los AC ya estaban definidos; ahora cumplidos).
- ADR-004 sin cambio.
- CONTEXT.md actualizado en línea 114 (cierre RD13-1 — residuo de D7 detectado por este rubber-duck).

**Lección aprendida**:
- TDD-first detecta `narrowest-first` exception ordering bugs ANTES de prod. Sin el test específico de `CredentialUnavailableError`, el branch unavailable habría quedado dead-code clasificado como `ClientAuthenticationError` ERROR (level wrong, alerting wrong).
- `structlog.testing.capture_logs()` > `caplog.at_level()` para suites que ya tienen structlog configurado globalmente.
- Coverage gates desde RED (no post-hoc) atrapan paths defensive code no ejecutados por specs principales (find_key, shutdown noop, mount).

### H-2.11 — Rubber-duck #8: funciones feature sin test/cobertura (regla "cero código sin test")

**Contexto**: tras H-2.10, el usuario invocó **regla ampliada**: "NO PUEDE EXISTIR FUNCIONES DESARROLLADAS COMO PARTE DEL FEATURE SIN TEST NI COBERTURA". Auditoría con `coverage report` sobre todos los módulos feature reveló **11 GAPs adicionales** — código feature con cobertura parcial.

**Análisis previo**: cobertura inicial 93% (542/578 lines). Después del cierre **97%** (557/574). **Los 12 módulos feature core quedan en 100%**:
`errors.py`, `pii.py`, `request_id.py`, `error_handlers.py`, `bootstrap/base.py`, `bootstrap/lifespan.py`, `bootstrap/registry.py`, `bootstrap/providers/{foundry,blob,storage,credential,workflow}_provider.py`.

**11 GAPs cerrados**:

- **GAP-UU** (dead code en `framework/utils/logging.py`): `bind_correlation_id()` y `clear_contextvars()` declaradas como helpers pero **0 callers** en `src/` y `tests/`. El middleware usa `structlog.contextvars.bind_contextvars/unbind_contextvars` directamente. → **Eliminadas** (KISS).
- **GAP-VV** (`_status_for_exception` fallback línea 68): excepciones cuyo MRO no contiene AppError → `return 500` sin test. 2 tests añadidos.
- **GAP-WW** (`_correlation_id_from` header fallback líneas 79-80): app sin `RequestIdMiddleware` → fallback a `X-Request-Id` header. 2 tests añadidos.
- **GAP-XX** (`_app_error_handler` else branch línea 121): `AppError` directo (no subclase) → log critical `unclassified AppError`. 1 test.
- **GAP-YY** (`BootRegistry.startup` fail_fast — L65, L82, L84-88): 3 tests (exception raise, ok=False raise, fail_slow warning continue).
- **GAP-ZZ** (`lifespan` boot abort L144-150): `os._exit` interceptado, valida `exit_calls == [1]` tras `ProviderStartupError`. 1 test.
- **GAP-AAA** (`BootRegistry.shutdown` boundary L97-98): provider broken raise → otros providers continúan stop. 1 test.
- **Cobertura `blob_provider`** (6 líneas feature): 6 tests cubriendo connection_string vacío, MI startup degraded, defensive client=None, Azurite create container, TimeoutError, MI mount happy log.
- **Cobertura `storage_provider`** (L41-43 probe failed): 1 test.

**Total nuevo**: **17 tests añadidos** (no contando dead code eliminado). Suite **269 → 286 passed**.

**Restantes 17 stmts no cubiertos — todos pre-existentes fuera del scope feature** (justificados):
- `history_provider/registry.py` líneas 35-41, 53-54, 81-84, 165 — pure helpers (`_generic_criteria_filter`, `_generic_criteria_to_where`, `_build_file_adapter`, `ValueError` en backend desconocido). Pre-existentes desde antes del feature. La función `verify()` que SÍ es feature (boundary BLE línea 137, GAP-TT) está 100% cubierta.
- `utils/logging.py` líneas 24-27 — `_add_otel_context` rama OTEL trace_id/span_id detectado. Pre-existente.

**Lección meta**:
1. **Coverage automatizado** debe ser parte del DoD: no basta con "tests verdes", hace falta `coverage report --show-missing` sobre los módulos feature antes de marcar task done.
2. **Dead code es deuda técnica**: helpers feature sin caller deben eliminarse (regla YAGNI), no toleradas como "para uso futuro".
3. **Defensive code requiere test directo**: las guards `if x is None` no se cubren con tests del happy path; necesitan tests específicos del estado defensivo.
4. **Fallback paths siempre olvidados**: `_status_for_exception` defaulting a 500, `_correlation_id_from` header fallback, `else` branches en `_app_error_handler`. Patrón: cualquier `else`/`return X` que no tiene assert directo es candidato a regresión silenciosa.
5. **Boundary paths (BLE001) requieren test del exception explícita**: `registry.shutdown` y `lifespan` `os._exit` no se ejercitan con tests happy path; necesitan mock de `os._exit` + provider que raise.
6. **Checklist DoD ampliado para T2.7+**:
   - [ ] `coverage report --include="<scope>" --show-missing` → 0 missing en módulos feature.
   - [ ] Dead code eliminado (helpers sin caller, imports sin uso).
   - [ ] Cada `else`/`elif` tiene test directo.
   - [ ] Cada boundary BLE001 tiene test del exception explícito.
   - [ ] Cada defensive guard (`if x is None`, `if not x`) tiene test directo.

**Evidencia**:
- `evidencias/pr2/mount_failures/pytest_after_no_untested_code.txt` — coverage report 12 módulos @ 100%, suite 286/0/0.

**Impacto en contrato**: none — solo añadidos tests + eliminación de helpers sin caller (cambio API privada del módulo `utils/logging`).

### H-2.10 — Cierre obligatorio de GAPs "no-cerrar" bajo regla cero deuda técnica (rubber-duck #7 follow-up)

**Contexto**: tras presentar H-2.9 con 3 GAPs declarados "NO cerrar (justificados)" (GAP-AA, GAP-BB, GAP-GG), el usuario invocó la **regla de oro: NO DEUDA TÉCNICA — cerrar TODOS los gaps antes de avanzar**. Auditoría adicional descubrió 2 GAPs no listados (GAP-SS, GAP-TT). Total: 5 GAPs cerrados en el mismo commit.

**5 GAPs cerrados**:

- **GAP-AA** (acoplamiento integration test ↔ Postgres real): stub explícito de `framework.database.auto_migrate.{ensure_database_exists, run_migrations}` con lambdas no-op dentro de `test_integration_foundry_mount_failure_readiness_503`. El test ya no depende del estado externo de Postgres; verifica únicamente el path AC7 (mount failure → readiness 503).
  - Mutation verificado: simular `ensure_database_exists` raise pre-stub demuestra que el stub es esencial (cuando se quita, el test depende del ambiente).

- **GAP-BB** (semántica `RuntimeError` ambigua): introduje clase `MountConfigurationError(RuntimeError)` en `framework/core/bootstrap/base.py` (subclase de RuntimeError → mantiene retro-compatibilidad con cualquier `except RuntimeError`). Foundry y Blob credential-missing branches usan `MountConfigurationError("credential not available at mount time")`. El campo público `detail` queda `"MountConfigurationError"`, distinguible de `"RuntimeError"` cuando el cliente externo raise.
  - Mutation verificado (M1): revertir `MountConfigurationError(...)` → `RuntimeError(...)` → `test_credential_missing_marks_health_degraded` FAIL con `assert detail == "MountConfigurationError"`. ✅

- **GAP-GG** (defensive code sin cobertura directa): 2 tests añadidos:
  - `test_mark_mount_failed_initializes_state_health_when_missing` — usa clase `_BareState` sin atributo `health`. Sin la guard `if not hasattr(state, "health")...`, el helper raise `AttributeError`.
  - `test_mark_mount_failed_initializes_state_health_when_none` — usa clase `_NullHealthState` con `health = None`. Sin la guard, raise `TypeError: 'NoneType' object does not support item assignment`.
  - Mutation verificado (M2): borrar las 2 líneas de guard → ambos tests FAIL. ✅

- **GAP-SS** (nuevo, low — descubierto en auditoría adicional): `credential_provider.py` empty token branch (`token.token is empty`) no tenía test directo + el `detail` legacy era `"DefaultAzureCredential returned empty token. Run \`az login\`."` (friendly string en campo público).
  - Fix: `detail = "EmptyToken"`. Hint friendly removido del campo público; cualquier observabilidad ahora pasa por logs.
  - Test: `test_credential_provider_empty_token_branch_detail_sanitized` con mock credential que retorna `AccessToken(token="", expires_on=...)`.
  - Mutation verificado (M3): revertir a friendly string → test FAIL con `assert detail == "EmptyToken"`. ✅

- **GAP-TT** (nuevo, medium — descubierto en auditoría adicional): `framework/history_provider/registry.py:139` `report["checkpoint"] = {..., "error": str(exc)}` se propaga vía `StorageProvider.verify()` → `StorageProvider.extra` → `registry.startup()` que expande `**result.extra` en `app.state.health["providers"]["checkpoint"]["error"]` → JSON público de `/health/*`. `str(exc)` típicamente contiene DSN postgres con credentials.
  - Fix: campo `error` removido del dict público; reemplazado por `error_type = type(exc).__name__`. Log agregado con `error_type` + `exc_info=True` y boundary `# noqa: BLE001 - last-resort: provider probe boundary (GAP-TT)`.
  - Test: `test_history_provider_verify_failure_error_field_sanitized` simula probe failure con secret en DSN; assertea `"error" not in report["checkpoint"]` AND `secret not in str(report)`.
  - Mutation verificado (M4): revertir `error_type` → `error: str(exc)` → test FAIL con `assert "error" not in report["checkpoint"]`. ✅

**Cobertura final** (`test_bootstrap_mount_failure.py`): 20 tests (12 originales T2.1/T2.2/T2.12 + 4 rubber-duck #7 + 4 cierre obligatorio).

**Evidencia**:
- `evidencias/pr2/mount_failures/pytest_after_zero_debt.txt` — 20/20 verde + suite **269 passed / 0 skipped / 0 failed** + lints `All checks passed!` + tabla mutaciones.
- Lint pre-existente H-2.7 reducido oportunísticamente: 3 ERA001 en `framework/history_provider/registry.py:71-73` (commented-out code) colapsados en un único comment narrativo. Lint del subset tocado pasa con 0 errores.

**Impacto en contrato**: minor — mismo shape JSON, valor más estable y libre de PII en `detail`. Nueva clase `MountConfigurationError` es interna (no parte de la taxonomía pública de `framework/errors.py`).

**Lección meta crítica**:
1. **Declaraciones "decisión explícita NO cerrar (justificada)" son inaceptables bajo regla de cero deuda técnica**. Justifican posponer, no descartar. Cada justificación previa fue refutada por mutación o por auditoría:
   - GAP-AA: el riesgo de fragility por divergencia era hipotético; el stub explícito ES la forma correcta (igual que cualquier fixture).
   - GAP-BB: una clase `MountConfigurationError(RuntimeError)` es trivial y resuelve el ambigüedad sin breaking change.
   - GAP-GG: defensive code sin test ES TDD decorativo (la rama existe "por si acaso" pero nadie verifica que protege).
2. **Auditoría adicional bajo "cero deuda" SIEMPRE revela GAPs no listados** (GAP-SS, GAP-TT no estaban en el inventario original de rubber-duck #7). Patrón: cuando se acepta el principio cero-deuda, expandir el scope de auditoría al código adyacente que comparta la misma class de problema (AC15/GAP-P en este caso → todos los campos públicos `detail/extra/error` de TODOS los providers).
3. **Regla actualizada para T2.7+**: antes de marcar task como done, ejecutar checklist: (a) ¿hay defensive code sin test directo? (b) ¿hay campos públicos `detail/extra/error/message` con `str(exc)` o substrings de input? (c) ¿hay branches sin happy/sad test pairs? (d) ¿existen "decisiones no-cerrar" pendientes? Si cualquier respuesta es sí → no avanzar, cerrar primero.

### H-2.9 — Rubber-duck #7: GAPs ignorados a propósito en T2.1/T2.2/T2.12 cierre obligatorio

**Contexto**: tras cerrar T2.1/T2.2/T2.12 con 12 tests verde + 3 mutaciones, rubber-duck #7 examinó (a) los otros providers no tocados y (b) el código recién escrito buscando GAPs ignorados a propósito o no vistos.

**4 GAPs encontrados — todos cerrados en el mismo commit (regla "cero deuda técnica")**:

- **GAP-MM** (medium-high, bug real): `FoundryProvider.mount()` con cliente `full` OK pero `mini` raise — `state.foundry_client` retenía el cliente full a pesar de `mark_mount_failed`. Features que acceden directo a `state.foundry_client` sin chequear health usarían cliente parcial.
  - Fix: añadir `state.foundry_client = None; state.foundry_client_mini = None` en el `except` (no solo reset de `self._client`).
  - Test: `test_foundry_mount_partial_failure_resets_state_clients_to_none` con counter-based mock (1ra construcción OK, 2da raise).
  - Mutation verificado: borrar las dos líneas de reset → test fail.

- **GAP-PP** (medium, GAP-W class extension): `storage_provider.py:27` `return HealthResult(ok=False, detail=f"build_providers error: {exc}")`. `StorageProvider.name="providers"` está en critical readiness → leak vía `/health/readiness` (DSN postgres típicamente en str(exc)).
  - Fix: `detail=type(exc).__name__`. Log usa `error_type` (en vez de `error=str(exc)`); stacktrace queda en `exc_info=True`.
  - Boundary marcado `# noqa: BLE001 - last-resort: storage startup boundary (GAP-PP)`.
  - Mutation verificado.

- **GAP-QQ** (medium): `credential_provider.py:42` `detail=f"DefaultAzureCredential probe failed: {exc}. Run \`az login\`."`. `str(exc)` de `DefaultAzureCredential` típicamente contiene `tenant_id`, `subscription_id`, `client_id`. Aparece en components del JSON público.
  - Fix: `detail=type(exc).__name__`. El hint friendly "Run az login" se mueve al log warning (visible dev, no expuesto a clientes).
  - Boundary marcado `# noqa: BLE001 - last-resort: credential probe boundary (GAP-QQ)`.
  - También cambié `"DefaultAzureCredential returned empty token. Run az login."` → `"EmptyToken"` por simetría.
  - Mutation verificado.

- **GAP-RR** (medium): `workflow_provider.py:54` `errors.append(f"{name}: {exc}")`. `result.extra["errors"]` se expone via `**result.extra` en JSON público (registry hace expansión completa con `**result.extra`). `str(exc)` de `LoadError` típicamente contiene paths internos (`/internal/paths/to/secret_module.py`).
  - Fix: `errors.append(f"{name}: {type(exc).__name__}")`. Log usa `error_type`, mantiene `exc_info=True`.
  - Mutation verificado.

**Decisiones explícitas (NO cerradas en este round, justificadas)**:

- **GAP-AA** (low, integration test acoplamiento Postgres): el integration test `test_integration_foundry_mount_failure_readiness_503` invoca el lifespan real, que ejecuta `auto-migrate` antes del registry. Si Postgres está down, el test falla por motivo no relacionado con AC7. **Decisión**: NO bloquear — el resto de la suite ya tiene esta dependencia (`stub_lifespan_dependencies` no stub-ea auto-migrate, lo cual es intencional para preservar el ordering real). Fix requeriría stub adicional de `framework.database.auto_migrate.{ensure_database_exists, run_migrations}` que añade fragility por divergencia con producción. Documentado como riesgo conocido.

- **GAP-BB** (low, semántica `RuntimeError` para credential missing): el branch `credential is None` usa `RuntimeError("credential not available at mount time")` para que el helper marque `error_type=RuntimeError`. Esto colisiona con `FoundryChatClient(...) → RuntimeError(...)` en distinguishability. **Decisión**: NO refactor en este round — `phase="mount"` ya distingue mount-failure de startup-failure; una clase específica (`CredentialMissingError`) sería over-engineering hasta que aparezca un dashboard que necesite distinguir. Refactor candidato si T3.* lo requiere.

- **GAP-GG** (very low, defensive code sin cobertura): `if not hasattr(state, "health") or state.health is None: state.health = {}` en `mark_mount_failed` no tiene test directo (los tests usan `_FakeState` que siempre inicializa `health={}`). **Decisión**: NO test — la rama es defensive contra futuros tests que olviden inicializar; añadir test sería redundante con el patrón actual. Si alguien borra la rama, los tests no fallan, pero el comportamiento sigue siendo correcto para el flujo real (state.health se inicializa en `_registry.startup`).

**Evidencia**:
- `evidencias/pr2/mount_failures/pytest_after_rubber_duck_7.txt` — 16/16 verde (12 originales + 4 nuevos).
- `evidencias/pr2/mount_failures/pytest_full_suite_after_rubber_duck_7.txt` — suite **265 passed / 0 skipped / 0 failed**.
- Mutation tests verificados in-session (4/4): GAP-MM (state reset), GAP-PP (storage detail), GAP-QQ (credential detail), GAP-RR (workflow errors).

**Impacto en contrato**: minor — todos los providers ahora exponen `detail` sanitizado en `/health/*` siguiendo AC15 uniformemente. Sin breaking change al shape JSON.

**Lección meta**: el rubber-duck previo asumió que solo foundry/blob necesitaban cambio porque eran los providers explícitos en AC7. **No re-aplicó AC15/GAP-P class al resto de providers que también exponen `detail` vía el mismo registry**. La regla actualizada: **cualquier campo público (detail/extra/error) de cualquier provider — no solo los críticos — debe ser sanitizado consistentemente**, porque la lista de "críticos" puede cambiar en futuro PRs (ej: PR 3 añade "workflow" a critical) sin que se recuerde sanitizar.

### H-2.8 — AC7 mount health + leaks pre-existentes en registry/blob (PR 2, T2.1/T2.2/T2.12 cierre)

- **Síntoma original** (motivo del task): `FoundryProvider.mount()` y `BlobProvider.mount()` swallow exception silenciosamente (solo logean), dejando `state.health[name] = {ok: True}` (del HealthResult de startup) aunque el cliente no se construyó. `/health/readiness` reporta 200 pero llamadas reales a workflows fallan con `AttributeError: 'NoneType' object has no attribute ...`.
- **Causa raíz**: ausencia de convención mount-mutation. El registro publica `state.health` desde `HealthResult` de `startup()`, pero `mount()` no tiene contrato para reportar fallo (`mount` retorna `None`). Cualquier excepción en construcción de cliente quedaba como log warning/error sin propagación a health.
- **Fix verificado** (T2.1/T2.2):
  1. Helper `framework.core.bootstrap.base.mark_mount_failed(state, provider_name, exc, logger)` — mutua `state.health[name] = {"ok": False, "detail": type(exc).__name__, "phase": "mount"}` y emite log critical con `event_code="bootstrap.provider_mount_failed"`, `error_type`, `exc_info=True`.
  2. `FoundryProvider.mount()` ahora cubre 3 branches: `credential is None` → mark degraded; happy path → publica `foundry_client`/`foundry_client_mini`; boundary `except Exception: # noqa: BLE001 - last-resort: provider mount boundary (AC7)` → reset clients + `mark_mount_failed`.
  3. `BlobProvider.mount()` análogo para MI mode (connection_string mode mount es trivial — solo publica el client construido en startup).
- **Hallazgos adicionales cerrados** (mismo commit, deuda relacionada GAP-P):
  - **GAP-W** (`registry.py:52`): `result_data = {"ok": False, "detail": str(exc)}` cuando `provider.startup()` raise — leak DSN/credentials vía `/health/readiness`. Fix: `detail = type(exc).__name__`. También sanitizado log `error_type` (en lugar de `error=str(exc)` — el stacktrace completo permanece en `exc_info=True`).
  - **GAP-X** (`blob_provider.py:47`): `f"BlobServiceClient init error: {exc}"` en startup connection_string error path. Fix: `type(exc).__name__`.
  - **GAP-Y** (`blob_provider.py:87`): `f"container access failed: {exc}"` en `_verify_or_create_container`. Fix: `type(exc).__name__`.
- **Evidencia**:
  - `evidencias/pr2/mount_failures/pytest_t2.1_t2.2_t2.12.txt` — 12/12 tests verde.
  - `evidencias/pr2/mount_failures/pytest_full_suite_after_t2.1_t2.2_t2.12.txt` — suite 261 passed.
  - Mutation tests verificados in-session (3/3 detectados): revertir `detail = type(exc).__name__` → `f"{type}: {exc}"`, quitar `exc_info=True`, revertir registry `str(exc)` — cada mutación produce fail directo.
- **Impacto en contrato**: minor (AC7 finalmente cumplido; previo era silent bug). Sin breaking change externo: `/health/readiness` ya retornaba JSON con `components` field — ahora `detail` es clase de error en vez de string libre, lo que es **estrictamente más estricto** (sanitización).
- **Reglas rubber-duck #6 aplicadas desde el inicio (no remediadas)**:
  1. Sanitización `detail` a clase de error desde la primera versión del helper.
  2. Asserts sobre `state.health[name]` directos (no solo `/health/readiness == 503`) — protege contrato AC7 contra refactors de readiness aggregation.
  3. Asserts mutation-detectables: `is True`/`is False` estricto, `error_type == "..."` exacto, `assert <secret_payload> not in detail`.
  4. Cobertura matricial: credential None + client raises + log critical + happy path × foundry + blob.

### H-2.7 — Deuda técnica pre-existente de lint en `src/framework/` (detectada al pasar ruff sin `--select`)

- **Síntoma**: tras correr `uv run ruff check src/framework/ tests/integration/framework/` sin `--select BLE`, se reportan **13 errores pre-existentes** en módulos que NO fueron tocados por T2.5/T2.6/T2.13:
  - `src/framework/auth/external_jwks.py` — I001 (imports)
  - `src/framework/auth/external_validators.py` — I001, F401 (`jwt.PyJWKClient` unused)
  - `src/framework/auth/lookup_cache.py` — I001
  - `src/framework/auth/oauth_resolver.py` — I001
  - `src/framework/auth/test_resolver.py` — I001
  - `src/framework/api/auth.py` — I001
  - `src/framework/config.py:158` — ERA001 (commented-out code)
  - `src/framework/history_provider/adapters/file_storage_adapter.py` — F401×2
  - `src/framework/history_provider/registry.py:71-73` — ERA001×3
- **Causa raíz**: rubber-duck #4/#5/#6 previos solo corrieron `ruff check --select BLE` (regla específica del feature observability). Sin filtro, todas las reglas activas en `pyproject.toml` (`extend-select = ["I", "F", "E", "ERA", ...]`) reportan deuda acumulada antes del feature.
- **Hallazgos en esta sesión (cerrados)**:
  - 3 errores E402 en `test_log_salt_enforcement.py` por imports después de cuerpo (GAP-N test wiring) → movidos al top.
  - 1 error E501 en docstring largo → reformateado.
  - 1 error F401 `pytest` unused en `test_correlation_middleware.py` (residuo PR 1) → removido.
  - Total: 5 errores introducidos/heredados-del-feature **cerrados**.
- **Decisión scope**: los 13 lints restantes pertenecen a módulos cuyo scope natural está en tasks PR 2 posteriores:
  - **T2.7 (oauth_resolver)** debe limpiar lints de `oauth_resolver.py`, `lookup_cache.py`, `test_resolver.py`, `api/auth.py`.
  - **T2.8 (D6 external_validators)** debe limpiar lints de `external_validators.py` (incluido F401 de `PyJWKClient` que puede revelar reconciliación pendiente).
  - **T2.10 (external_jwks logging)** debe limpiar lints de `external_jwks.py`.
  - `config.py` y `history_provider/*` **NO son scope de observability-and-error-handling** — quedan como deuda referencia documentada en este hallazgo. No bloquean PR 2.
- **Criterio de verificación por task**:
  - T2.7/T2.8/T2.10 deben dejar `uv run ruff check <su_modulo>` en 0 errores como parte de su DoD ampliado.
  - Al final de PR 2, `uv run ruff check src/framework/auth/` debe ser 0 errores (suma de T2.7+T2.8+T2.10 cleanups).
- **Evidencia**: `evidencias/pr2/migration_health/pytest_after_all_gaps_closed.txt` (suite 249/0/0) + `uv run ruff check tests/integration/framework/` → All checks passed.
- **Impacto en contrato**: none.
- **Reflexión meta**: agregar a CI un job dedicado de `ruff check src/ tests/` (sin select) habría detectado esto antes. Considerar al final de PR 2 (T2.11 cleanup BLE).

### H-2.6 — Rubber-duck #6 detectó info-leak en `health["migration"]["detail"]` + 3 gaps cobertura

- **Síntoma**: tras cerrar T2.5/T2.6/T2.13, rubber-duck #6 identificó 6 gaps en cobertura tests + un info-leak real:
  - **GAP-P (medium, real bug)**: `migration_health["detail"] = f"{error_type}: {exc}"` exponía `str(exc)` en `/health/readiness` JSON. `psycopg.OperationalError` y `sqlalchemy` errors típicamente incluyen DSN, user, host en sus mensajes. Endpoint de Kubernetes es público → **violación AC15** (no leak PII/infra en cliente).
  - **GAP-Q' (medium)**: test B (`migration_health_failed`) verificaba `log_level == "critical"` pero no `exc_info=True`. Idéntico al GAP-M de PR 1.
  - **GAP-O (low-medium)**: combinación `backend != "postgres" + auto_migrate=True` no testeada — regresión silenciosa si alguien refactoriza el condicional perdiendo el guard.
  - **GAP-R (low)**: test B no verificaba el field `error_type` en el log critical — telemetría agregada (alertas/dashboards) podría romperse sin alarma.
  - **GAP-S (descartado)**: test C no diferenciaba backend=postgres vs backend=file en rama skipped — mismo branch, baja ganancia. Cerrado parcialmente por GAP-O.
  - **GAP-U (reflexión meta)**: el stub `configure_logging` en `_stub_registry_and_features` es frágil. T2.12 mount tests debe heredar el patrón o promoverlo a `tests/integration/framework/conftest.py`.
- **Fix verificado**:
  1. **GAP-P** — `src/framework/core/bootstrap/lifespan.py` línea 110: `detail = f"{error_type}: {exc}"` → `detail = error_type` (solo clase). El mensaje completo + stacktrace siguen capturados en log critical via `exc_info=True`, accesibles a App Insights pero NO al endpoint público.
  2. **GAP-Q'** — `test_migration_health_failed_when_run_migrations_raises` añadido assert `record.get("exc_info") is True` (estricto: `False is not None == True` haría el assert defectuoso; usar identidad).
  3. **GAP-O** — nuevo test `test_migration_health_skipped_when_backend_is_file_even_with_auto_migrate_true` (4to escenario): verifica que `backend="file" + auto_migrate=True` → skipped sin invocar ensure/run.
  4. **GAP-R** — assert `record.get("error_type") == "RuntimeError"` añadido en test B.
- **Mutation tests ejecutados**:
  - GAP-P: revertir `detail` a `f"{error_type}: {exc}"` → test FALLA con `assert detail == "RuntimeError"`. ✅
  - GAP-Q': cambiar `exc_info=True` a `exc_info=False` en lifespan → test FALLA con `exc_info=False`. ✅ (Iteración 1 del assert fue defectuosa; corregido a `is True` estricto.)
- **Evidencia**: `evidencias/pr2/migration_health/pytest_after_rubber_duck_6.txt` — **247 passed / 0 skipped / 0 failed** (+1 vs 246 por GAP-O nuevo test).
- **Impacto en contrato**:
  - GAP-P es behavior fix: `health["migration"]["detail"]` cambia de `"RuntimeError: alembic upgrade failed..."` a `"RuntimeError"`. Endpoint público lo expone — clients que parsean el detail string para extraer "what went wrong" podrían romperse. **Recomendado MINOR bump**. Sin embargo dentro de PR 2 el cambio se gestiona como hardening del propio AC10 (mismo release `0.1.0`), no requiere bump separado.
- **Reflexión meta para PR 2 restante**:
  - Patrón "TDD decorativo" sigue siendo el principal vector de gaps: cada vez que el helper expone un campo al cliente público o usa `exc_info`, debemos preguntar explícitamente "¿hay assert que rompe si lo quito?".
  - Promover `_stub_registry_and_features` y stub de `configure_logging` a fixture compartido cuando T2.12 lo necesite.

### H-2.5 — Segundo síntoma de `cache_logger_on_first_use` en `lifespan.py` (H-2.1 análogo)

- **Síntoma**: durante GREEN de T2.5, los 3 tests lifespan (`test_migration_health_*_when_run_migrations_*`) detectaban que el log `bootstrap.migration_applied/failed/skipped` aparecía en stdout pero NO en `structlog.testing.capture_logs()`. Idéntico patrón al H-2.1 ya resuelto en `pii.py`.
- **Causa raíz (dos partes)**:
  1. `lifespan.py` línea 29 tenía `logger = get_logger()` cacheado a nivel módulo (mismo bug que H-2.1).
  2. **Nuevo**: `configure_logging(...)` se invoca como primera operación dentro del lifespan (línea 75). Eso reinstala todos los structlog processors, **eliminando el processor `capture_logs` que el test acababa de instalar**. Aún con `get_logger()` lazy, los logs post-`configure_logging` van a stdout en JSON, no al buffer del capture.
- **Fix verificado**:
  1. Refactor `lifespan.py`: eliminar `logger = get_logger()` module-level; usar `get_logger()` lazy dentro de `lifespan()` y dentro de `enforce_log_salt_or_raise()`.
  2. Nueva fixture `_stub_registry_and_features` en `test_migration_health.py` neutraliza `configure_logging` via `monkeypatch.setattr(lifespan_module, "configure_logging", lambda *_a, **_kw: None)`. Esto preserva los processors instalados por `capture_logs` durante la ejecución del lifespan.
- **Evidencia**: `evidencias/pr2/migration_health/pytest_full_suite_after_t2.5_t2.6_t2.13.txt` — **246 passed / 0 skipped / 0 failed**.
- **Impacto en contrato**: none.
- **Reflexión meta para T2.1+T2.2 (mount health)**: cualquier test integration del lifespan que verifique structlog events DEBE neutralizar `configure_logging`. Patrón establecido para reuso. Considerar extraer a fixture compartida en `tests/integration/framework/conftest.py` cuando T2.12 lo requiera.

### H-2.4 — alembic.ini missing `path_separator` causes DeprecationWarning under Alembic 1.14+

- **Síntoma**: suite de tests emite `DeprecationWarning: No path_separator found in configuration; falling back to legacy splitting on spaces, commas, and colons for prepend_sys_path. Consider adding path_separator=os to Alembic config.` desde `alembic/config.py:612`. Se observa en 3 archivos integration que cargan Alembic vía auto-migrate/fixtures Postgres: `test_analysis_routes.py` (6), `test_pdfs_cleanup.py` (2), `test_pdfs_routes.py` (11). Total: 19 warnings.
- **Causa raíz**: `backend/alembic.ini` define `version_path_separator = os` (split de `version_locations`) pero **NO** define `path_separator = os` (split de `prepend_sys_path`). Son dos keys distintas introducidas en momentos diferentes del ciclo de vida de Alembic. Al leer `prepend_sys_path = src` sin `path_separator` definido, Alembic 1.14+ ejecuta el fallback legacy `re.compile(r", *|(?: +)|\:")` y emite el deprecation.
- **Impacto hoy**: ninguno funcional — `prepend_sys_path = src` no contiene separadores, legacy y moderno producen `["src"]`. Solo ruido en logs de test.
- **Impacto futuro**: time-bomb para Alembic 2.0 — el fallback legacy se eliminará. Si alguien edita el ini para soportar multi-path (ej. `prepend_sys_path = src:libs`), el nuevo default podría splitear distinto y romper silenciosamente el resolver de imports en migrations.
- **Decisión scope**: piggyback con T2.5/T2.6 (migration health) — comparten dominio "componente migration" y el fix es trivial (1 línea). Rechazada opción hotfix separado por overhead documental desproporcionado al cambio.
- **Fix propuesto** (a aplicar en T2.5):
  ```ini
  [alembic]
  script_location = alembic
  prepend_sys_path = src
  path_separator = os          # ← añadir
  version_path_separator = os
  ```
- **Criterio de verificación** (vinculado a T2.5):
  1. Los 3 tests citados (`test_analysis_routes.py`, `test_pdfs_cleanup.py`, `test_pdfs_routes.py`) NO emiten `DeprecationWarning` con substring `path_separator` ni `prepend_sys_path` tras el fix.
  2. Suite completa con Postgres up sigue verde (≥240 passed / 0 failed).
  3. Evidencia: `evidencias/pr2/migration_health/pytest_no_alembic_warning.txt` con `0 warnings` (o solo warnings no-Alembic) en la sección summary.
- **Impacto en contrato**: none (solo configuración).
- **Riesgo residual**: ninguno detectado; el valor `os` mantiene equivalencia con el comportamiento legacy actual.

### H-2.3 — TDD decorativo en T2.4: helper testeado pero wiring integration ausente (GAP-N + GAP-M cierre)

- **Síntoma**: rubber-duck #5 detectó que `enforce_log_salt_or_raise` tenía 6 tests verdes pero ningún test garantizaba que `lifespan.py` realmente lo invoque **antes** de `_registry.startup`. Análogamente, `_app_error_handler` testaba el `levelname` (`WARNING`/`CRITICAL`/`INFO`) pero no el flag `exc_info=True` declarado por BUG-2.
- **Causa raíz**: TDD aplicado solo al nivel de helper puro; no se cerró el ciclo con un test de wiring. Riesgo concreto: si alguien borra la línea `enforce_log_salt_or_raise(...)` del lifespan, los 6 tests siguen verdes pero AC14 se rompe en producción.
- **Fix verificado**:
  1. **GAP-N (medium)** — añadidos 2 tests integration en `test_log_salt_enforcement.py`:
     - `test_lifespan_aborts_before_providers_when_prod_and_empty_salt` — monkeypatchea `_registry.startup` con un side-effect (`provider_started: list[bool]`); si el wiring se borra, `_registry.startup` se invoca y el assert detecta la regresión. **Mutation test ejecutado**: comentando la invocación en lifespan, el test falla; restaurando, pasa.
     - `test_lifespan_proceeds_to_providers_when_prod_and_salt_present` — caso positivo: con salt válido procede a montar providers (stubbeados).
  2. **GAP-M (minor)** — añadidos 3 asserts en `test_error_handlers_log_levels.py`:
     - `test_programmer_error_logged_as_critical`: assert `record.exc_info is not None` en records CRITICAL.
     - `test_data_corruption_logged_as_critical`: idem.
     - `test_transient_error_does_not_include_exc_info`: assert negativo (TransientError no debe incluir stacktrace).
- **Evidencia**: `evidencias/pr2/log_salt_enforcement/pytest_full_suite_gap_m_n_closed.txt` — suite final **240 passed / 0 skipped / 0 failed**.
- **Impacto en contrato**: none (solo tests).
- **Justificación frente a "PR 1 frozen"**: cierre de DoD ("TDD decorativo no aceptable"); criterio del usuario invocado explícitamente — "no avanzar cuando el helper está testeado pero el integration wiring real no lo está".
- **Reflexión meta**: extender DoD a "para cada helper con TDD=Sí, debe existir al menos un test que valide el wiring real con su cliente principal — sea via monkeypatch de side-effects o via integration con app real". Aplicable a PR 2 (T2.7 oauth_resolver classify) y PR 3 (T3.x si los hubiera).

### H-2.2 — Drift test↔envelope canónico oculto por skip de Postgres

- **Síntoma**: al levantar Postgres local para clasificar los 23 skipped, 5 tests integration legacy fallaron con `KeyError: 'detail'` o `assert {'correlation_id':..., 'retry':False} == {'detail': 'not found'}`. Ningún test estaba quebrado en CI porque `skipif(not _has_postgres())` los desactivaba.
- **Causa raíz**: PR 1 implementó AC15 (envelope canónico `{error_code, message, correlation_id, retry}`) sustituyendo el shape FastAPI raw `{detail}`. Los integration tests legacy (test_pdfs_routes, test_pdfs_cleanup, test_analysis_routes) no fueron migrados al nuevo shape porque dependían de Postgres y nunca corrieron en la suite PR 1.
- **Tests afectados** (5):
  - `test_pdfs_routes.py::test_upload_non_pdf_returns_400`
  - `test_pdfs_routes.py::test_upload_pdf_without_magic_bytes_returns_400`
  - `test_pdfs_cleanup.py::test_cleanup_returns_404_with_oauth_resolver`
  - `test_analysis_routes.py::test_run_returns_404_when_pdf_missing`
  - `test_analysis_routes.py::test_get_returns_404_when_no_analysis`
- **Fix verificado**: `response.json()["detail"]` → `response.json()["message"]` en los 4 patrones substring; `{"detail": "not found"}` → asserts campo-a-campo del envelope en `test_cleanup_returns_404_with_oauth_resolver` (con verificación adicional de `error_code`, `correlation_id`, `retry`).
- **Evidencia**: `evidencias/pr2/log_salt_enforcement/pytest_full_suite_with_postgres.txt` (suite final 237 passed / 0 skipped / 0 failed).
- **Impacto en contrato**: none — el envelope canónico ya estaba declarado y testeado en `test_error_handlers.py` (PR 1). Esto solo cierra drift entre tests legacy y contrato.
- **Justificación frente a "PR 1 frozen"**: bug de DoD ("test suite verde" no estaba verde con infra externa levantada). Solo se tocaron tests, no src/. Documentado aquí para auditoría.
- **Reflexión meta**: el criterio "suite verde" debe incluir un check con infra opt-in antes de aprobar DoD. Próximo PR 2 debe revalidar con Postgres up antes de declarar T2.x done.

### H-2.1 — `pii._logger` cacheado a nivel módulo rompía `capture_logs` post-`configure_logging` dinámico

- **Síntoma**: tras introducir T2.4 (lifespan llama `warn_if_salt_missing` en startup), el test pre-existente `test_warn_if_salt_missing_emits_once_per_process` falló en suite completa con `Captured: []` mientras stdout sí mostraba el warning.
- **Causa raíz**: `pii.py` cacheaba `_logger = get_logger(component="pii")` a nivel módulo. Con `cache_logger_on_first_use=True` en `configure_logging`, el BoundLogger se materializa al primer log call con el processor chain de ese momento. Tests de integración que invocan `create_app()` → `lifespan` → `configure_logging("INFO", "local")` materializan ese logger con `make_filtering_bound_logger` (clase generada con chain hardcoded). `structlog.testing.capture_logs()` no puede interceptar porque solo muta la lista global de processors, no la clase generada cacheada.
- **Fix verificado**: dos cambios mínimos —
  1. `framework/utils/pii.py`: eliminado `_logger` module-level; `warn_if_salt_missing` ahora invoca `get_logger(component="pii").warning(...)` lazy in-call. Overhead ~O(1) lookup en structlog cache.
  2. `tests/integration/framework/test_error_handlers_log_levels.py::_configure_stdlib_logging`: añadido teardown que llama `structlog.reset_defaults()` + `configure_logging("INFO", "local")` para restaurar config canónica post-test.
- **Evidencia**: suite full 214 passed / 23 skipped / 0 failed (`evidencias/pr2/log_salt_enforcement/pytest_full_suite_after_t2.4.txt`).
- **Impacto en contrato**: none (cambio interno de instanciación, comportamiento observable idéntico).
- **Justificación frente a "PR 1 frozen"**: bug crítico que rompe CI; mod es no-funcional y desbloquea T2.4. Documentado aquí para auditoría.

## 9. Hallazgos operativos

### H-2 — `BaseProvider.mount` signature inicial considerada (descartada en grilling)

- **Síntoma**: el draft inicial proponía cambiar `mount() -> None` a `mount() -> HealthResult | None` (D3 original).
- **Causa raíz**: el contrato original no permitía reportar fallo a health desde mount; foundry/blob fallaban silente.
- **Fix verificado**: **descartado el cambio de signature** durante grilling. Convención adoptada: providers mutan `state.health[self.name]` inline desde el cuerpo de mount. Cero cambio en `BaseProvider`/`BootRegistry`. Solo 2 providers necesitan la convención.
- **Evidencia**: tests de PR 2 + revisión de los 5 providers existentes.
- **Impacto en contrato**: none (signature preservada). Documentar convención en docstring de `BaseProvider.mount`.

### H-3 — `oauth_resolver.py:147` ocultaba bugs como 401

- **Síntoma**: cualquier excepción de DB se convertía en `HTTP 401 user lookup failed`.
- **Causa raíz**: catch wildcard sin clasificación; comentario "no filtramos detalle" malinterpretado como justificación.
- **Fix verificado**: re-raise tras clasificación; `OperationalError` → 503; `IntegrityError/DataError` → 500 critical; otros re-raise. El handler global de PR 1 los formatea con shape canónico.
- **Evidencia**: `tests/unit/auth/test_oauth_resolver.py` sección T2.7 (PR 2).
- **Impacto en contrato**: minor — clientes que recibían 401 podrían empezar a recibir 503 o 500 según el caso. **Documentar en CHANGELOG**.

> **Nota**: H-1 (coordinación FE para SSE envelope) fue **eliminado** durante grilling. Razón: el frontend usa polling, no SSE; `analysis.service.ts` confirmado. El envelope se rediseñó clean sin backward compat necesaria.

## 10. Resultado de grilling técnico

- **Skills aplicados**: `grill-me` (chat previo, scope ampliado y D1–D4 originales); `grill-with-docs` (chat de aprobación de spec, 11 ramas críticas).
- **Observaciones del grill-with-docs sobre el plan**:
  - PR 1 absorbe más tasks que el draft original (Foundry errors + handlers HTTP + AppCfg.environment).
  - PR 2 ya no incluye cambio de signature de mount (descartado por D3 refinado).
  - PR 3 ya no incluye coordinación FE (H-1 eliminado, T3.7 removida).
  - Rollout de `event_code` es aditivo (no rename); reduce churn y riesgo de regresión.
- **Cambios realizados sobre el draft inicial del plan**:
  - PR 1 expanded scope (+ Foundry errors + handlers globales).
  - PR 2 sin cambio de signature de mount; con D6 reconciliación.
  - PR 3 sin coordinación FE; rollout `event_code` aditivo.
  - Tabla §5 expandida con 6 unit + 6 integration test files.
- **Pendiente**: ninguno bloqueante. Plan listo para `approved`. Tasks ajustadas en consecuencia.
