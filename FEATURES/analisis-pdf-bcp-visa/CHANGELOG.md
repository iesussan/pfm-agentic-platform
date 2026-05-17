# Changelog — `analisis-pdf-bcp-visa`

Sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Semantic Versioning](https://semver.org/lang/es/).

## [Unreleased]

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
