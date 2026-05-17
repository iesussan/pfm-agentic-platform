# Changelog — `observability-and-error-handling`

Convención: [Keep a Changelog](https://keepachangelog.com/) + versionado SDD `release: X.Y.Z`.

Cada release del feature representa el snapshot inmutable de `spec` + `plan` + `tasks` aprobados, evidenciado en `versions/vX.Y.Z/`.

---

## [0.1.0] — 2026-05-16

**Status**: released
**Artifacts snapshot**: `spec@0.1.3`, `plan@0.1.7`, `tasks@0.1.7`
**ADR raíz**: ADR-004 (proposed → accepted post-feature SHIP)

Feature transversal nuevo: implementa la capability cross-feature de observabilidad y manejo tipado de excepciones para todo `backend/src/framework/`. Reemplaza el patrón previo de `except Exception` decorativos y mensajes de error con leaks. Entregado en 3 PRs incrementales (PR 1 foundations, PR 2 hardening `analisis-pdf-bcp-visa` + framework auth, PR 3 framework hardening + cero allowlist).

### Added

- **Taxonomía de errores tipados** (`framework/errors.py`): `AppError` raíz + 6 subclases (`BusinessRuleError`, `TransientError`, `AuthProviderError`, `InvalidCredentialsError`, `DataCorruptionError`, `ProgrammerError`). MRO determinístico, `error_code` estable, `retry` semantics canónicos. Cada subclase mapeada a HTTP status en `framework/api/error_handlers._STATUS_MAP`.
- **Global error handler** (`framework/api/error_handlers.py`): registra `_app_error_handler` para `AppError`; envelope canónico `{"error_code", "message", "retry", "correlation_id"}`; log-level routing por categoría; añade `X-Request-Id` al response.
- **Request-id middleware** (`framework/api/request_id.py`): valida header `X-Request-Id` con regex `^[A-Za-z0-9_-]{8,64}$`; genera `uuid4().hex` si ausente o inválido; inyecta en `request.state.correlation_id`, `structlog.contextvars` y header de respuesta. (AC9)
- **Helpers PII** (`framework/utils/pii.py`): `hash_user_id(user_id, salt)` HMAC-SHA-256 truncado 16 chars + `redact_blob_path(path)` que reemplaza prefijo de container y user_id por hash. (AC12)
- **`event_code` namespace** en logs structlog: `bootstrap.*` (9), `auth.*` (5), `workflow.*` (2), `storage.*` (1), `file_storage.*` (1), `credential.*` (3), `http.app_error`. Aditivo: campo `event` original preservado para `ConsoleRenderer`.
- **Ruff BLE001 habilitado** en `[tool.ruff.lint.select]`. Cada `except Exception` en `framework/` lleva inline `# noqa: BLE001 - <razón>` con justificación real.
- **`mark_mount_failed` helper** (`framework/core/bootstrap/base.py`): centraliza los 4 criterios (boundary, exc_info, typed classification, anti-PII) para providers que marcan `state.health` degraded en mount failure. Usado por `foundry_provider`, `blob_provider`. (AC7)
- **Auto-migrate fail-loud** en `framework/core/bootstrap/lifespan.py`: si `auto_migrate=True` falla, log critical + abort startup. Readiness NO queda verde con schema drift. (AC10)
- **`oauth_resolver.py` classify** (AC13): 3 ramas spec-compliant + `except AppError: raise` como PRIMER except del segundo try (T2.16) — impide reclasificar `DataCorruptionError` como `ProgrammerError`.
- **`external_jwks.py` structured logging** (T2.10): warning con `event_code="auth.jwks_fetch_failed"` en paths stale-served y no-cache. NO emite `str(exc)` (anti-leak httpx).
- **`credential_provider.py` classify** (T2.3): 3 ramas narrowest-first (`CredentialUnavailableError` → `ClientAuthenticationError` → catch-all). Orden crítico documentado.
- **SSE error envelope canónico** (`framework/api/routers/workflows_router.py`, T3.1+T3.2+T3.9): `_classify_for_envelope(exc, correlation_id) -> dict` puro per spec §5.6. Envelope `{"type":"error","content":{"error_code","message","retry","correlation_id"}}`. Sin campo `code` legacy. (AC5/AC6/AC8)
- **Internal envelope sanitizado** (AC6): `ZeroDivisionError`, `ProgrammerError`, `DataCorruptionError`, `AppError` base y excepciones desconocidas rutean a `internal` con message `"Internal error. Reference: {correlation_id}"`. NO leak `str(exc)` ni `type(exc).__name__`. Log critical SIEMPRE antes del envelope.
- **AuthProvider/InvalidCreds canonical messages** (AC8): `"Authentication provider unavailable."` / `"Invalid credentials."`. NO leak `str(exc)` (provider messages pueden contener tenant_ids, JWKS URIs, tokens).
- **`file_storage_adapter` typed classification** (T3.7): `except (json.JSONDecodeError, ValidationError, ValueError)` narrow + structured warning con `event_code="file_storage.corrupted_line_skipped"`, `line_number`, `error_type`. Anti-PII: NO raw line content.
- **PII enforcement test** (`tests/integration/framework/test_pii_enforcement.py`): regex programático sobre `src/framework/*.py` que falla si encuentra `logger.<level>(..., user_id=<raw>|blob_path=<raw>|email=<raw>)`. AC12 CI-guarded.
- **4-criteria audit script** (rubber-duck final PR 3): camina `framework/`, examina cada `except Exception` con ventana 30 líneas, verifica boundary noqa + exc_info policy + typed classification + anti-PII. Reusable para futuras revisiones. 13/13 OK.

### Changed

- **`MilucaError` → `AppError`** (D7, H-2.14): rename PATCH semántico-puro de raíz de taxonomía. HTTP status, error_code, retry, handlers, MRO IDÉNTICOS. Sin alias backward-compat. Preservados por contrato externo: default `AppError.error_code = "miluca.unknown"` (valor de error_code, no del símbolo), roles Postgres `miluca_app`/`miluca_test_app`, fixture `miluca_secret`.
- **BLE allowlist `per-file-ignores`** en `backend/pyproject.toml`: **11 → 0 entries** (framework). Solo queda `"__init__.py" = ["F401"]` (no relacionado). Comentario explícito: "regla cero-deuda prohíbe añadir nuevas entradas sin ADR".
- **`framework/api/routers/workflows_router.py`**: refactor completo del envelope SSE — eliminado `f"error: {exc}"` leak; reemplazado por classifier puro + log critical/warning per categoría.
- **`framework/history_provider/adapters/file_storage_adapter.py`**: bare `except Exception:` swallow → typed catch + structured warning.
- **`framework/core/bootstrap/registry.py:97` shutdown**: `error=str(exc)` → `error_type=type(exc).__name__` + `event_code="bootstrap.shutdown_error"` + inline noqa.
- **`framework/core/bootstrap/providers/blob_provider.py:51,90`**: bare `return HealthResult(ok=False)` perdía stacktrace silenciosamente → fix: `logger.error(..., exc_info=True, event_code=...)` ANTES del return.
- **`framework/history_provider/registry.py:135`**: log con `event_code="storage.provider_probe_failed"` + `error_type` (no `str(exc)`).
- **Providers leak fixes**: `storage_provider`, `credential_provider`, `workflow_provider` — `detail = str(exc)` → `type(exc).__name__` (GAP-PP/QQ/RR/MM).

### Decisions

- **D1** — Taxonomía de errores `AppError + 6 subclases` con `error_code`/`retry`/MRO determinístico. Fuente: spec §5.1, ADR-004 §3.
- **D2** — Helpers PII obligatorios para `user_id` y `blob_path` antes de pasar a logger. Fuente: spec §5.3, ADR-004 §4.
- **D3** — `correlation_id` aceptado vía header `X-Request-Id` (regex `^[A-Za-z0-9_-]{8,64}$`) o generado server-side. Fuente: spec §5.4, ADR-004 §5.
- **D4** — SSE error envelope canónico `{"type":"error","content":{"error_code","message","retry","correlation_id"}}` sin campo `code` legacy. Fuente: spec §5.6, ADR-004 §7.
- **D5** — `auto_migrate` failure marca readiness degraded fail-loud (no se entierra). Fuente: spec §5.5, ADR-004 §8.
- **D6** — `external_validators`/`external_jwks` heredan `InvalidCredentialsError`/`AuthProviderError` vía MRO; `test_resolver` clasifica raise paths con tipos taxonómicos (no `RuntimeError`). Fuente: spec §5.2, plan H-2.13.
- **D7** — `AppError` reemplaza `MilucaError` como raíz de taxonomía. Cambio semántico-puro PATCH. Fuente: ADR-004 §D7, spec §901, plan H-2.14.

### Findings (hallazgos resueltos durante implementación)

**PR 1 — foundations**:
- BUG-1, BUG-2 (request_id middleware MRO con `Header()` defaults), GAP-A→V (cobertura defensive paths, fallback header, dead helpers eliminados).
- H-1.x: eliminado tras grilling — confluencia con D2.

**PR 2 — analisis-pdf-bcp-visa + framework auth hardening**:
- H-2.1 — drift envelope canónico ↔ 5 tests legacy → corregidos.
- H-2.2 — fixture `stub_lifespan_dependencies` promovida a integration conftest (GAP-U).
- H-2.3 — leak de DSN en detail=`str(exc)` (GAP-P) → solo `type(exc).__name__`.
- H-2.7 — 13 lints pre-existentes en `framework/auth/*` + `history_provider` documentados y consolidados.
- H-2.8 — mount AC7 con helper `mark_mount_failed` (T2.1+T2.2+T2.12).
- H-2.9 — rubber-duck #7: GAP-MM (foundry mini cliente parcial post-fail) + GAP-PP/QQ/RR (provider leaks str(exc) extension).
- H-2.10 — cero-deuda audit adicional: MountConfigurationError + GAPs AA/BB/GG/SS/TT.
- H-2.11 — regla "cero código feature sin test": 17 tests añadidos, cobertura 12 módulos core = 100%.
- H-2.12 — T2.7 oauth_resolver classify post rubber-duck #9/#10 (3 ramas spec-compliant + 6 mutation tests).
- H-2.13 — T2.8+T2.9 D6 reconciliation (external_validators MRO + test_resolver RuntimeError elimination → ConfigError/DataCorruptionError).
- H-2.14 — D7 rename `MilucaError` → `AppError` (semántico-puro, sin alias).
- H-2.15 — T2.10+T2.3+T2.11 (external_jwks structured + credential_provider classify narrowest-first + BLE allowlist 11→5).

**PR 3 — framework hardening + cero allowlist**:
- H-2.16 — Cierre PR 3 completo: SSE envelope canónico (AC5/AC6/AC8), file_storage typed classification (AC1 ext), PII enforcement programático (AC4/AC12), BLE allowlist 5→0, 4-criteria audit 13/13 OK. Bugs encontrados durante audit: blob_provider:51/90 stacktrace silencioso → fixed con `logger.error(exc_info=True)` antes del return. Lección async generators: factories sin `yield` son coroutines NO async iterators.
- RD13-1 — `CONTEXT.md:114` residuo "errores Miluca" del rename D7 detectado por rubber-duck final → corregido a `errores AppError`. Lección meta: el grep guard del rename debe incluir EXPLÍCITAMENTE todos los paths declarados en alcance antes de cerrar la task.
- RD13-2/3/4 — imprecisiones de doc en `tasks.md` (counts de catches + event_codes) reconciliadas con conteos reales (13 catches reales / 14 grep matches; 9 bootstrap; 2 workflow).

### Validations

- **Suite full**: 391 passed / 0 failed / 3 deselected.
- **Coverage**: 100% en módulos tocados PR 3 (`workflows_router` 56/56, `file_storage_adapter` 83/83). 100% en módulos core foundations (12 módulos, 574/574 stmts).
- **Lint**: `uv run ruff check src/framework` + tests PR 3 = All checks passed.
- **4-criteria audit**: 13/13 `except Exception` en framework OK.
- **PII grep**: 0 raw matches.
- **`grep MilucaError`** en código + docs vivos (excluye snapshots/hallazgos históricos/constantes contractuales preservadas): 0 matches.

### Acceptance Criteria coverage

| AC | Estado | PR |
|---|---|---|
| AC1 — sin allowlist + boundary justification | ✅ FULL | PR 1 (parcial), PR 2 (jwks+credential), PR 3 (5→0 framework) |
| AC2 — error_code estable + HTTP envelope | ✅ FULL | PR 1 (full) |
| AC3 — DataCorruptionError exportado en taxonomía | ✅ FRAMEWORK | PR 1 (export), PR 2 (uso en oauth_resolver) |
| AC4 — correlation_id en todo log de error | ✅ FULL | PR 1 (middleware + contextvars), PR 3 (PII guard programático) |
| AC5 — SSE envelope canónico | ✅ FULL | PR 3 |
| AC6 — internal envelope NO leak + log critical | ✅ FULL | PR 3 |
| AC7 — Provider mount failure marca health degraded | ✅ FULL | PR 2 (mark_mount_failed + extensión providers no críticos) |
| AC8 — AuthProvider/InvalidCreds canonical | ✅ FULL | PR 3 |
| AC9 — Request-id middleware | ✅ FULL | PR 1 |
| AC10 — Auto-migrate failure fail-loud | ✅ FULL | PR 2 |
| AC11 — TelemetryCfg documentado reservado Fase 2 | ✅ FULL | PR 1 |
| AC12 — PII helpers + enforcement | ✅ FULL | PR 1 (helpers), PR 3 (test programático) |
| AC13 — oauth_resolver classify auth/DB/bug | ✅ FULL | PR 2 |
| AC14 — log_salt obligatorio en prod | ✅ FULL | PR 2 |
| AC15 — providers leak str(exc) fix universal | ✅ FULL | PR 2 |

### Snapshot

`versions/v0.1.0/` — inmutable. Contiene copia textual de `spec.md@0.1.3`, `plan.md@0.1.7`, `tasks.md@0.1.7`, `feature.yaml`, `CHANGELOG.md`, todas las `evidencias/` (pr1/pr2/pr3), y `manifest.yaml` declarativo.
