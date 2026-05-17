# Changelog — `analisis-pdf-bcp-visa`

Sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Semantic Versioning](https://semver.org/lang/es/).

## [Unreleased]

## [0.1.4] — unreleased — Categorizer AppError migration + prompt v2 (parser only, runtime kept on v1 pending hardening + canonicalization gate)

> **Status:** PR A shipped to `main`. PR B funcionalmente shipped pero
> **runtime revertido a `PROMPT_VERSION="v1"`** (commit `chore` 968c549)
> mientras la sub-fase `PR B hardening/eval` (`plan@0.1.5 §7.11`) valida
> el gate extendido `AC-18` de `spec@0.1.1`. **SHIP de `0.1.4` bloqueado**
> hasta que todos los gates pasen o se decida explícitamente (revertir
> PR B / mover PR B a `0.1.5+` / mantener v2 experimental).
>
> ### Sub-phase opened — PR C prompt canonicalization hardening (H4.7)
>
> Durante `TBH.15` (Enero v1 baseline extendido, gpt-5.4-mini) se midió
> `merchant_normalized exact accuracy = 0.8065` y **4 critical merchant
> regressions** ya presentes en **v1**:
>
> - Tx #4: `Smart Fit Peru MIRAFLORES PE` → v1 produce `"Smart Fit Peru"`
>   vs expected `"Smart Fit"` (anti-fragmentación).
> - Tx #14, #15, #19: `HOSP LA SOLIDARIDAD CH LIMA PE` (×3) → v1 produce
>   `"HOSP LA SOLIDARIDAD"` vs expected `"Hospital La Solidaridad"`
>   (expansión + Title Case).
>
> **Hallazgo `H4.7`** (`plan@0.1.6 §7.12`): el drift de canonicalización
> ya existía en v1; el gate F1-only de `0.1.3` lo enmascaraba porque nunca
> midió `merchant_normalized` exact-match. `H4.5` queda parcialmente
> invalidado (no es exclusivo de v2). Decisión: abrir sub-fase **PR C**
> que enriquece `categorizer_v2.md` con reglas explícitas de
> canonicalización (HOSP→Hospital, anti-fragmentación Smart Fit, gateways
> IZI/EBN, marcas Title Case, Rímac Seguros, Víamix La Campiña, etc.)
> derivadas del contrato `D13` y `merchant_canonicalization_rules.md`,
> antes de re-correr `TBH.16-18` con v2 endurecido.
>
> `TBH.16-20` (Foundry calls v2 + diff + recurring) quedan **blocked**
> hasta cierre de PR C (`tasks@0.1.4 Capa PR-C-Canonicalization`
> TPC.1/2/3). SHIP `0.1.4` solo si v2 endurecido pasa AC-18 absoluto.
>
> Bump operativo: `plan@0.1.5 → 0.1.6`, `tasks@0.1.3 → 0.1.4`,
> `feature.yaml notes` actualizado a `blocked_for_ship — PR C canonicalization
> hardening pending`. No requiere spec bump (D13 ya define el contrato).
>
> **Bump MINOR** (consolidado para `0.1.4`). Cierra `plan@0.1.4` con dos sub-iteraciones (PR A + PR B)
> y abre la sub-fase `PR B hardening/eval` documentada en `plan@0.1.5 §7.11`.
> PR A adopta la taxonomía `AppError` de `observability-and-error-handling@0.1.0`
> (ADR-004) en el Categorizer, sanitiza 4 leaks identificados y alinea el
> contrato de entrada al LLM. PR B activa **funcionalmente** el parser
> backward-compatible (acepta v1 `city` plano y v2
> `location: {city, district}`, `confidence`), conserva `categorizer_v2.md`
> en disco como candidate, y deja `categorizer_v1.md` como default runtime
> hasta que el gate `AC-18` apruebe.
>
> F1 macro contra ground truth básico (31 tx Enero 2026) permanece 1.000
> tanto en v1 como en v2. **Pero el gate F1 macro L1 demostró ser ciego al
> drift de `merchant_normalized`** (H4.5: `"Hospital La Solidaridad"` v1 →
> `"HOSP LA SOLIDARIDAD"` v2 sin penalización F1). Esto motivó el bump
> `spec@0.1.0 → 0.1.1` con `D13` + `AC-18` y la sub-fase de hardening.
>
> Sin cambios de contrato HTTP externo, sin cambios de schema DB, sin
> cambios de UI. `Transaction` no expone `district` ni `confidence`
> (D-inv-1: defer a v0.2.0). Único cambio observable en JSONB de
> `monthly_analyses` **mientras el gate no pase**: ninguno — runtime sigue
> `prompt_versions.categorizer = "v1"`. Si el gate pasa y se autoriza
> SHIP, el campo pasará a `"v2"` en análisis nuevos.

### Changed — PR A (H4.1, H4.2)

- **H4.1** — `CategorizerError(RuntimeError)` eliminado. 8 sitios remapeados a la taxonomía canónica `AppError`:
  - `_load_system_prompt` ausente → `ConfigError(error_code="categorizer.prompt_missing")`.
  - `_extract_json` JSON inválido → `BusinessRuleError(error_code="categorizer.invalid_response_shape")`.
  - `_resolve_categoria_l1` runtime fallback Otros (warning structured `event_code="categorizer.unknown_l1_fallback"`); strict-mode opt-in via env `CATEGORIZER_STRICT_ENUM=true` → `BusinessRuleError(error_code="categorizer.unknown_categoria_l1")`.
  - `_parse_response` `ValidationError` Pydantic → `BusinessRuleError(error_code="categorizer.invalid_response_shape")`.
  - `_parse_response` indices faltantes → `BusinessRuleError(error_code="categorizer.response_missing_indices")`.
  - `categorize_transactions` boundary Foundry (`except Exception`) → delega a `classify_foundry_exception(exc)` (mapea HTTP 429 → `FoundryRateLimitError`; HTTP 401/403 → `FoundryAuthError`; HTTP 5xx + network → `FoundryUnavailableError`); fallback `ProgrammerError(error_code="categorizer.foundry_call_unexpected")`. Log critical con `event_code="categorizer.foundry_call_failed"` y `exc_info=True`. `# noqa: BLE001` justificado.
  - `categorize_transactions` response sin `.text` → `BusinessRuleError(error_code="categorizer.response_no_text")`.
- **H4.2 (H-inv-1)** — `_build_user_payload(transactions, prompt_version=PROMPT_VERSION)` ahora acepta `prompt_version` y elige el contrato apropiado:
  - `v1`: `{index, descripcion, tipo_operacion, monto: str, currency}` — preservado para rollback.
  - `v2` (activo desde PR B): `{index, descripcion, monto: float, fecha: ISO-8601, tipo_operacion}` — alineado con `prompts/categorizer_v2.md §Entrada`.

### Changed — PR B (H4.3, H4.4)

- **H4.3** — `PROMPT_VERSION = "v2"` y `PROMPT_PATH = prompts/categorizer_v2.md` activados como defaults del módulo.
- **H4.3** — Parser `_CategorizerItem` extendido con:
  - Campo opcional `confidence: float | None` validado en `[0.0, 1.0]`.
  - `model_validator(mode="before") _flatten_location` que detecta `location: {city, district}` y copia `location.city → city` cuando `city` plano no viene. `district` se descarta sin error (D-inv-1: no se persiste hasta v0.2.0). Si el LLM envía ambos `city` y `location.city`, el plano tiene precedencia (idempotencia).
  - Backward-compat: responses v1 (`{city: "Lima"}`) parsean sin cambio.
- **H4.3** — `_parse_response` emite log INFO `event_code="categorizer.confidence_observed"` con buckets `{total, low (<0.7), medium ([0.7, 0.9)), high (≥0.9)}` cuando `confidence` viene en al menos un item. Buckets en vez de valores crudos para baja cardinalidad y privacidad.
- **H4.3** — `prompts/categorizer_v2.md` línea 3: `Versión: v0.2.0` → `Versión: v2` para alinear con `PROMPT_VERSION` constant.

### Security / Privacy (ADR-004 §6)

- **H4.1** — sanitizadas 4 fugas de información en mensajes de envelope:
  - El path de filesystem del prompt no se incluye en `ConfigError.message`.
  - El snippet de respuesta del LLM (primeros 200 chars) no se incluye en `BusinessRuleError.message` (potencial PII en descripciones del usuario).
  - `str(exc)` de Foundry no se incluye en `ProgrammerError.message` (potencial `tenant_id`/`sub_id`/tokens).
  - `type(response).__name__` no se incluye en `BusinessRuleError.message`.
- Toda la información diagnóstica se preserva en logs estructurados (`exc_info=True`, `error_type`, `body_length`, `validation_errors_count`, `missing_count`, `response_type`, `raw_l1` truncado a 32 chars).
- **PR B** — `confidence` se reduce a buckets antes de loggear (sin valor exacto por item → privacidad).

### Tests

- **PR A**: 25 tests preservados + extendidos en `tests/unit/workflows/test_categorizer.py`. Cobertura módulo `workflows.monthly_analysis.categorizer`: 96% → 100%.
- **PR B**: 6 tests nuevos (5 parser backward-compat + 1 defensivo). Total módulo: **32 tests**. Cobertura módulo: **100% (134/134 stmts)**. Suite completa: **411 pass / 0 fail / 3 deselected**.
- Fixture autouse `_structlog_no_cache` para garantizar interceptación de `capture_logs()` sin contaminar otros tests.

### F1 evaluation (PR B gating)

- **F1 v1 baseline** (`evidencias/0.1.4/f1_v1_baseline.txt`): F1 macro=1.000, Accuracy=1.000, L2 exact=1.000, 0 mismatches contra `categorizer_ground_truth.json` (31 tx). 18 distinct merchants.
- **F1 v2 candidate** (`evidencias/0.1.4/f1_v2_candidate.txt`): F1 macro=1.000, Accuracy=1.000, L2 exact=1.000, 0 mismatches. 19 distinct merchants. Confidence distribution buckets: `{high: 30, medium: 1, low: 0}`.
- **Gate**: `F1_v2 ≥ 0.95` ✓ y `F1_v2 ≥ F1_v1 − 0.02` ✓. Merge autorizado.

### Operational findings

- **H4.1** — `plan.md §7.9` documenta la deuda ADR-004 cerrada en PR A.
- **H4.2 (H-inv-1)** — `plan.md §7.9` documenta el alineamiento del payload v2.
- **H4.3** — `plan.md §7.10` documenta la activación del prompt v2 + parser backward-compat.
- **H4.4** — `plan.md §7.10` documenta el gating F1.
- **H4.5** (BLOQUEANTE SHIP en `plan@0.1.5 §7.11`, re-clasificado desde `plan@0.1.4 §7.10 H4.5`) — `plan.md §7.11`: v2 produce diff de casing en `merchant_normalized` (e.g. v1 → `"Hospital La Solidaridad"`, v2 → `"HOSP LA SOLIDARIDAD"`). Ground truth `categorizer_ground_truth.json` no testea merchants exact, F1 macro L1 no se afecta, pero el **contrato visual hacia UI cambia y el merchant queda fragmentado entre meses** (`pattern-detector` v0.2.0+ detectaría dos suscripciones distintas). Bajo `spec@0.1.1 D13 + AC-18`, este drift bloquea la activación de `PROMPT_VERSION="v2"` en runtime. La sub-fase `PR B hardening/eval` (`plan@0.1.5 §7.11`, `tasks@0.1.3 Capa PR-B-Hardening`) valida el gate extendido antes de re-activar v2.
- **H4.6** (nuevo, `plan@0.1.5 §7.11`) — F1 macro L1 demostró ser ciego al drift downstream PFM. Se introduce gate multi-métrica `AC-18` (L1, F1, L2 exact, merchant_normalized exact, city exact, critical regressions, stability multi-run, stability multi-mes).

### Sub-phase opened — PR B hardening/eval (`plan@0.1.5 §7.11`)

- **Runtime revert** — commit `chore` `968c549`: `PROMPT_VERSION="v1"`, `PROMPT_PATH=categorizer_v1.md`. Mantiene PR B funcional (parser, validator, log buckets, prompt v2 en disco, tests, fixtures, evidencias) sin actividad runtime. Suite 411 pass post-revert.
- **SDD bumps**:
  - `spec.md` 0.1.0 → 0.1.1 (`D13` + `AC-18` + §3.3.1 downstream impact + riesgo merchant drift).
  - `plan.md` 0.1.4 → 0.1.5 (§7.11 con H4.5/H4.6 + D-hard-1..5 + DoD).
  - `tasks.md` 0.1.2 → 0.1.3 (Capa PR-B-Hardening, TBH.1..TBH.23).
  - `feature.yaml` artifacts re-sync + nota `blocked_for_ship`.
- **Decisiones cerradas (D-hard-1..5 + D-inv-6)** — documentadas en `plan@0.1.5 §7.11`.
- **Gate de re-activación** — todas las métricas de `AC-18 §18` (`spec@0.1.1 §6.3`) deben aprobar antes de commit `feat(activate categorizer v2 after extended quality gates)`. Alternativas si falla: revertir PR B, mover PR B a `0.1.5+`, mantener v2 experimental.

### Evidence

- `evidencias/0.1.4/pr_a_app_error_migration.txt` — pytest, cov, ruff, greps (PR A).
- `evidencias/0.1.4/f1_v1_baseline.txt` — F1 v1 contra Foundry real.
- `evidencias/0.1.4/f1_v2_candidate.txt` — F1 v2 contra Foundry real.
- `evidencias/0.1.4/pr_b_v2_activation.txt` — pytest, cov, ruff, greps, gating summary (PR B).

### Migration notes

- `CategorizerError` deja de exportarse desde `workflows.monthly_analysis.categorizer`. Ningún caller externo lo importaba (verificado con `grep -RIn "CategorizerError"`). Si fuese necesario en código futuro, se usan las excepciones canónicas de `framework.errors` o `framework.foundry.errors`.
- Para activar el modo estricto en CI/eval: `CATEGORIZER_STRICT_ENUM=true uv run pytest -m eval_llm`.
- **Rollback PR B**: revertir `PROMPT_VERSION` y `PROMPT_PATH` a `"v1"` y `categorizer_v1.md` (ambos siguen en disco — D-inv-5). El parser backward-compat continúa aceptando ambos shapes, por lo que rollback no requiere despliegue de código nuevo.
- Análisis previamente persistidos con `prompt_versions.categorizer="v1"` se mantienen válidos. El orquestador (`app/analysis/workflow.py`) detecta el cambio y re-ejecuta categorizer en el siguiente request al mismo PDF.

## [0.1.3] — 2026-05-11 (fix observabilidad runtime del workflow)

> PATCH bump. Sin cambios de contrato. Solo logs internos.

### Fixed

- **H3.1** — el workflow no emitía logs visibles durante ejecución porque `workflow.py` y `routes.py` usaban `logging.getLogger()` stdlib mientras el framework configura `structlog` con `PrintLoggerFactory` sin hooks al stdlib root logger. Migrado a `framework.utils.logging.get_logger()`. Agregados **12 hitos de log estructurado con timing** cubriendo POST dispatch, status transitions, blob download, extractor start/complete, categorizer LLM call start/complete (con resumen `categories={L1: count}`), persistencia y total elapsed. También logs para cache HIT, idempotent return, smart retry, y errores con stack trace.

### Operational findings

- **H3.1** — documentado en `plan.md §7.8` con plantilla SDD v2 §9.

### Evidence

- `evidencias/v0.1.3-fix-runtime-observability.md` — output real de un workflow Enero 2026: 12 logs con timing breakdown (extractor=111ms, categorizer LLM=8016ms ⚡bottleneck, persist=13ms, total=8186ms).
- 115 backend tests passing.

### Versionado

| Artefacto | Antes | Ahora | Razón |
|---|---|---|---|
| `feature.release` | 0.1.2 | **0.1.3** | PATCH (logging interno) |
| `spec` | 0.1.0 | 0.1.0 | sin cambios |
| `plan` | 0.1.2 | **0.1.3** | nueva sección `§7.8 Post-release v0.1.3` con H3.1 |
| `tasks` | 0.1.0 | 0.1.0 | sin cambios |

## [0.1.2] — 2026-05-11 (fix layout frontend según plan §2.2)

> PATCH bump. Sin cambios de contrato. Refactor de ubicación de los widgets frontend para alinear con la regla arquitectónica del plan: `widgets/analysis/` (encapsulado, no importable desde `components/`).

### Fixed

- **H2.1** — los componentes `CategorySpendChart`, `CategorySpendList`, `CategorySpendWidget` y `TransactionsListWidget` estaban en `frontend/src/app/components/analysis-page/`. Movidos a `frontend/src/app/widgets/analysis/<widget-name>/` según plan §2.2. Selectores HTML (`<app-category-spend-widget>`, `<app-transactions-list>`) no cambian — sin impacto runtime. La clase `TransactionsListComponent` se renombró a `TransactionsListWidgetComponent` por consistencia.

### Operational findings (documentados, sin fix de código en este release)

- **H2.2** — Repositorio sin `git init`. `git diff HEAD` falla. Impacto: imposibilidad de auditar cambios con herramientas git. Mitigación pendiente: decisión organizacional fuera del scope del feature.
- **H2.3** — Tests Karma frontend listados en plan §4 Capa 4 paso 8 no fueron implementados. Deuda explícita diferida a `qa-e2e@v0.2.0` (Playwright reemplaza Karma).

### Evidence

- `evidencias/v0.1.2-fix-widgets-layout.md` — diff de movimientos, ng build OK, ng serve OK.
- Build chunks idénticos en tamaño: `analysis-page | 1.28 MB`.

### Versionado

| Artefacto | Antes | Ahora | Razón |
|---|---|---|---|
| `feature.release` | 0.1.1 | **0.1.2** | PATCH (refactor sin cambio de contrato) |
| `spec` | 0.1.0 | 0.1.0 | sin cambios |
| `plan` | 0.1.1 | **0.1.2** | nueva sección `§7.7 Post-release v0.1.2` con H2.1/H2.2/H2.3 |
| `tasks` | 0.1.0 | 0.1.0 | sin cambios |

## [0.1.1] — 2026-05-11 (fix observabilidad bootstrap)

> PATCH bump. Sin cambios de contrato. Sin nuevo comportamiento funcional. Solo fix de orden cronológico del log `feature mounted` registrado como hallazgo operativo H1.1.

### Fixed

- **H1.1** — el log `feature mounted feature='app.* (...)' prefix=...` aparecía antes de `INFO: Started server process` y antes del bootstrap del lifespan. Causa: el helper se invocaba dentro de `create_app()`, que se ejecuta al **import** del módulo (FastAPI/uvicorn pattern). Fix: el helper se renombró a `log_mounted_features` (público) y se llama desde `framework/core/bootstrap/lifespan.py` **después** de `bootstrap: startup complete`.
- **H1.2** — port collision documentada en plan.md durante validación post-deploy. Sin cambio de código; cleanup operativo. Mitigación pendiente para `qa-e2e@v0.2.0`.

### Operational findings

- H1.1: documentado en `plan.md §7.6` con plantilla SDD v2 §9.
- H1.2: documentado en `plan.md §7.6` con plantilla SDD v2 §9.

### Evidence

- `evidencias/v0.1.1-fix-feature-mounted-log.md` — diff aplicado, output antes/después y healthchecks post-fix.
- 136 backend tests passing (zero regression).

### Versionado

| Artefacto | Antes | Ahora | Razón |
|---|---|---|---|
| `feature.release` | 0.1.0 | **0.1.1** | PATCH (no contrato) |
| `spec` | 0.1.0 | 0.1.0 | sin cambios |
| `plan` | 0.1.0 | **0.1.1** | nuevo `§7.6 Hallazgos operativos` |
| `tasks` | 0.1.0 | 0.1.0 | sin cambios |

## [0.1.0] — 2026-05-11 (vertical slim)

> Vertical slim: Extractor TDD (pdfplumber) + Categorizer LLM (gpt-5.4-mini) + endpoints async idempotentes con checkpoints livianos + frontend polling con NGX Charts encapsulado. Sin Normalizer/Pattern/Advisor/SSE. Verificado contra fixture Enero2026 (31 transacciones, F1 ≥ 0.95).

### Added — vertical slim

- **Tabla `monthly_analyses`** (migration 009) con `status enum`, `payload JSONB`, **`steps JSONB`** (checkpoints livianos por nodo D2), `model_versions`, `prompt_versions`, RLS policy `monthly_analyses_owner` usando `app.current_user_id` (ADR-001).
- **Workflow async durable** con 2 nodos:
  - `Extractor` (pdfplumber, determinístico, sin LLM) parsea header + 31 transacciones del fixture BCP.
  - `Categorizer` (gpt-5.4-mini, deployment configurable) asigna L1 enum cerrado + L2 string libre.
- **Enum CategoriaL1** de 13 valores: Alimentación, Restaurantes, Salud, Bienestar, Transporte, Suscripciones, Viajes, Hogar y servicios, Compras, Entretenimiento, Educación, Cargos bancarios, Otros.
- **Endpoints**:
  - `POST /analysis/{pdf_id}/run` idempotente por `(user_id, pdf_id)` con retry condicional.
  - `GET /analysis/{pdf_id}` fuente de verdad para polling.
- **Frontend**:
  - Ruta `/app/analysis/:pdfId` con `AnalysisPageComponent` (signal states: loading/running/completed/failed/not_found).
  - `CategorySpendWidget` (Chart NGX Charts + List Tailwind, ambos siempre presentes para a11y).
  - `TransactionsListWidget` con filtro por L1.
  - Botón "Analizar" en cada card de `<pdfs-list>` (cero cambios funcionales en gestion-pdfs).
- **Tests**:
  - Triple capa para Categorizer LLM: unit con mock (CI obligatorio) + smoke real `pytest -m foundry_real` + eval golden `pytest -m eval_llm` con F1≥0.95.
  - Golden test del Extractor con valores exactos del fixture (31 transacciones + 13 campos header).
  - Tests integration con TestClient + Postgres real + mock FoundryChatClient.

### Decisions cerradas (D1-D12)

| ID | Decisión | Resumen |
|---|---|---|
| D1 | Vertical slim | Solo 2 nodos en v0.1.0 |
| D2 | Async + caché + retry condicional con `steps` JSONB | Retry reusa nodos compatibles (`model_version`/`prompt_version`/`input_hash`) |
| D3 | NGX Charts encapsulado | Lista textual obligatoria para a11y mobile |
| D4 | Test triple capa LLM | mock CI + smoke real opt + eval F1≥0.95 |
| D5 | gpt-5.4-mini configurable | TOML `[foundry].deployment_mini` |
| D6 | 13 categorías L1 enum + L2 libre | enum cerrado + chip filtrable |
| D7 | Tabla `monthly_analyses` + RLS | ADR-001 GUC |
| D8 | Endpoints custom `/analysis/*` | NO endpoint genérico `/workflows/{name}` |
| D9 | pdfplumber para tablas | pypdf no expone celdas estructuradas |
| D10 | Orquestador async propio | NO `WorkflowBuilder` MAF en v0.1.0 |
| D11 | TDD-first Extractor con golden | Capa 1 ADR-002 |
| D12 | Diferido v0.2.0+ | Normalizer/Pattern/Advisor/SSE/throttle/MAF/Continuous Eval/Redis |

### Out of scope (movido a v0.2.0+)

- Normalizer como nodo separado (en v0.1.0 el Categorizer normaliza + categoriza en un paso).
- PatternDetector (hormigas, anomalías, candidatos a suscripción).
- Advisor (recomendaciones Markdown + resumen ejecutivo).
- SSE streaming `workflow_node_started`/`workflow_node_completed` (en v0.1.0 polling).
- Throttle por user (`max_per_user_per_day`).
- MAF `WorkflowBuilder` formal + `CheckPointProvider` full.
- Foundry Continuous Evaluation.
- Multi-mes y ChatAgent (features distintos).
- Análisis automático en background (siempre on-demand via POST).
- Redis como cache layer (Postgres es fuente de verdad).
- Playwright E2E exhaustivo (pasará a `qa-e2e@v0.2.0`).

### Pre-requisitos

- `framework-base@>=0.1.0` (FoundryProvider, BlobProvider, StorageProvider, WorkflowProvider).
- `auth-oauth@>=0.1.2` (CurrentUser + GUC `app.current_user_id` via ADR-001).
- `gestion-pdfs@>=0.1.0` (`pdf_id` válido + Blob path).
- `docs/adrs/ADR-001-rls-guc-namespace.md`.
- `docs/adrs/ADR-002-testing-strategy.md`.

### Status (sigue SDD v2)

- spec: **approved v0.1.0** — verificado contra implementación.
- plan: **approved v0.1.0** — derivado de spec aprobada.
- tasks: **approved v0.1.0** — todas las tasks T1.x–T4.x cerradas.
- impl: **released v0.1.0** — backend (44 tests verde) + frontend (build OK) + eval real (F1 ≥ 0.95).

### Evidence

- `evidencias/v0.1.0-verification.md` — output completo de tests y build.
- Snapshot inmutable: `versions/v0.1.0/`.

[Unreleased]: ../../compare/analisis-pdf-bcp-visa/v0.1.0...HEAD
[0.1.0]: ../../tree/analisis-pdf-bcp-visa/v0.1.0
