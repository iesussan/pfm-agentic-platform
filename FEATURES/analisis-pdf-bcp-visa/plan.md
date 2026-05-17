---
feature: analisis-pdf-bcp-visa
artifact: plan
version: 0.1.4
status: approved
depends_on:
  - spec@0.1.0
  - adr-001
  - adr-002
  - adr-004
supersedes: plan@0.1.4-rc1
---

# Plan de implementación — `analisis-pdf-bcp-visa@0.1.4`

> **Bump MINOR** desde `0.1.3`. Adopta la taxonomía AppError de
> `observability-and-error-handling@0.1.0` (ADR-004) en el Categorizer, activa
> el prompt v2 con parser backward-compatible y deja `categorizer_v1.md` en
> disco como rollback (D-inv-5).
>
> Esta versión combina dos sub-iteraciones:
> - **PR A — AppError migration + sanitización + payload selector** (§7.9).
> - **PR B — prompt v2 adoption + parser backward-compat + F1 gating** (§7.10).
>
> Esta versión RC1 cubre **PR A** únicamente. La activación de `PROMPT_VERSION="v2"`
> y la suite de regresión asociada (`PR B`) quedan fuera de RC1 y serán
> añadidas en `plan@0.1.4` cuando se cierre el F1 measurement.

## 1. Contexto

Implementar el feature **vertical slim** definido en `spec@0.1.0`: pipeline async con 2 nodos (Extractor determinístico + Categorizer LLM), endpoints custom con idempotencia y checkpoints livianos, frontend con polling y NGX Charts. Sin Normalizer/PatternDetector/Advisor/SSE.

Pre-requisitos verificados contra código real (CONTEXT.md §3):

- `auth-oauth@v0.1.2` released con migration 008 → GUC `app.current_user_id` listo.
- `gestion-pdfs@v0.1.0` released → `pdf_id` + `blob_path` disponibles.
- `framework-base` provee `FoundryProvider` (acceso `state.foundry_client` con `deployment_full`/`deployment_mini`), `BlobProvider`, `StorageProvider` (postgres).
- `qa-e2e@v0.1.0` released → patrón de tests integration con TestClient + mock blob ya validado.

## 2. Alcance técnico

### 2.1 Backend

| Pieza | Ubicación | Tipo |
|---|---|---|
| Migration 009 | `backend/alembic/versions/009_monthly_analyses.py` | Alembic |
| Pydantic models | `backend/src/workflows/monthly_analysis/models.py` | data |
| Extractor | `backend/src/workflows/monthly_analysis/extractor.py` | función pura |
| Categorizer | `backend/src/workflows/monthly_analysis/categorizer.py` | async |
| Prompt | `backend/src/workflows/monthly_analysis/prompts/categorizer.md` | Markdown |
| Workflow orquestador | `backend/src/workflows/monthly_analysis/workflow.py` | async con checkpoints |
| Repository | `backend/src/app/analysis/repository.py` | psycopg sync + dataclass |
| Schemas API | `backend/src/app/analysis/schemas.py` | Pydantic |
| Routes | `backend/src/app/analysis/routes.py` | FastAPI router + BackgroundTasks |
| Wire | `backend/src/framework/api/server.py` | include `analysis_router` |
| Tests unit Extractor | `backend/tests/unit/workflows/test_extractor.py` | Golden vs Enero2026.PDF.pdf |
| Tests unit Categorizer | `backend/tests/unit/workflows/test_categorizer.py` | Mock FoundryChatClient |
| Tests integration | `backend/tests/integration/test_analysis_routes.py` | TestClient + Postgres real |
| Tests eval | `backend/tests/eval/test_categorizer_eval.py` | `@pytest.mark.eval_llm` |
| Tests smoke real | `backend/tests/smoke/test_foundry_real.py` | `@pytest.mark.foundry_real` |
| Golden file | `FEATURES/analisis-pdf-bcp-visa/fixtures/extractor_golden.json` | snapshot output |
| Ground truth | `FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_ground_truth.json` | 31 categorías esperadas |

### 2.2 Frontend

| Pieza | Ubicación |
|---|---|
| Ruta | `frontend/src/app/app.routes.ts` (children `analysis/:pdfId`) |
| Page | `frontend/src/app/components/analysis-page/analysis-page.ts` |
| Service | `frontend/src/app/services/analysis.service.ts` |
| Model | `frontend/src/app/services/model/analysis.model.ts` |
| Widget Spend (container) | `frontend/src/app/widgets/analysis/category-spend-widget/` |
| Widget Spend Chart | `category-spend-chart.component.ts` (NGX Charts) |
| Widget Spend List | `category-spend-list.component.ts` (Tailwind) |
| Widget Transactions | `widgets/analysis/transactions-list-widget/transactions-list-widget.ts` |
| Botón "Analizar" | edit `components/pdfs-list/pdfs-list.ts` |

### 2.3 Dependencias nuevas

**Backend** (`pyproject.toml`):

```toml
"pdfplumber>=0.11",
```

**Frontend** (`package.json`):

```json
"@swimlane/ngx-charts": "^22.0.0",
"d3": "^7.9.0"
```

Encapsulado en `widgets/analysis/` — no importable desde `components/`.

## 3. Capas o componentes impactados

| Capa | Componentes impactados | Cambio |
|---|---|---|
| Backend / Migrations | `alembic/versions/` | + `009_monthly_analyses.py` (tabla nueva) |
| Backend / Workflows | `backend/src/workflows/` | + dir `monthly_analysis/` |
| Backend / App | `backend/src/app/` | + dir `analysis/` |
| Backend / Framework | `framework/api/server.py` | edit: include router |
| Backend / Config | `pyproject.toml` | + `pdfplumber` dep |
| Frontend / Routes | `app.routes.ts` | + children `analysis/:pdfId` |
| Frontend / Widgets | `frontend/src/app/widgets/` | + dir `analysis/` |
| Frontend / Components | `pdfs-list.ts` | edit: botón "Analizar" |
| Frontend / Package | `package.json` | + ngx-charts + d3 |
| Docs | `CONTEXT.md`, feature dir | actualizar mapa |

Capas NO impactadas: `gestion-pdfs` (lógica), `auth-oauth` (lógica), `qa-e2e` (specs), framework base providers (read-only consumer).

## 4. Estrategia de implementación

Orden estricto en 5 capas (ver spec §9). Cada capa debe estar **verde** antes de pasar a la siguiente.

### Capa 1 — Extractor TDD-first

**Filosofía** (ADR-002 capa 1 + D11): tests con golden values escritos ANTES del código.

1. **Generar golden file** manualmente (one-time setup):
   - Abrir `examples/visa/Enero2026.PDF.pdf` con `pdfplumber` en REPL.
   - Extraer valores manualmente y validar con el usuario.
   - Persistir como `fixtures/extractor_golden.json`.
2. **Escribir tests primero**: `test_extractor.py` lee golden y asierta cada campo.
3. **Implementar Extractor** hasta que golden tests pasen.
4. **Edge cases**: PDF inválido, sin tabla, header truncado → output con `None` o raise específico.

### Capa 2 — Categorizer LLM

1. **Pydantic models** + enum `CategoriaL1`.
2. **Prompt v1** en Markdown con ejemplos peruanos.
3. **Categorizer**: construcción del prompt + call `FoundryChatClient` con structured output + parseo defensivo.
4. **Tests capa 1** (mock CI obligatorio):
   - Prompt building snapshot.
   - Parse OK con response válida.
   - Fallback `"Otros"` con response inválida.
   - Manejo Foundry 429 → raise `FoundryQuotaError`.
   - Manejo timeout → raise.
   - Validar `model_version` y `prompt_version` se propagan.
5. **Generar ground truth** manual (31 categorías esperadas).
6. **Test eval** opcional (`pytest -m eval_llm`) con F1 ≥ 0.95.
7. **Test smoke** opcional (`pytest -m foundry_real`).

### Capa 3 — Workflow + DB + Endpoints

1. **Migration 009** con tabla + RLS policy.
2. **Repository**:
   - `find_by_pdf_id(user_id, pdf_id)`.
   - `insert(...)` con `ON CONFLICT DO NOTHING + RETURNING`.
   - `update_status`, `update_step` (jsonb_set), `update_payload`.
   - GUC `app.current_user_id` antes de cada query.
3. **Orquestador** `workflow.py`:
   - Calcular `input_hash` por nodo.
   - Lógica de retry condicional.
   - Persistir `steps.<nodo>` tras cada nodo.
   - Calcular `AnalysisSummary` (totales por L1) y persistir `payload`.
4. **Routes**:
   - `POST /analysis/{pdf_id}/run` con lógica D2.
   - `GET /analysis/{pdf_id}` retorna `AnalysisStatusResponse`.
   - Validar `pdf_id` pertenece al user con `pdfs_repo.find_by_id`.
   - Lanzar workflow con `BackgroundTasks`.
5. **Wire** en `server.py`.
6. **Tests integration** (mock Foundry, Postgres real).

### Capa 4 — Frontend

1. **Instalar deps** ngx-charts + d3.
2. **Model** `analysis.model.ts`.
3. **Service** `analysis.service.ts` con polling.
4. **AnalysisPageComponent** con signals + estados UI.
5. **CategorySpendWidget** (Chart + List subcomponentes).
6. **TransactionsListWidget** con filtro por L1.
7. **Botón "Analizar"** en cada card de `pdfs-list`.
8. **Tests Karma** para utilidades.

### Capa 5 — Cierre

1. Ejecutar full pytest backend → todos pass.
2. Karma frontend.
3. Smoke manual: subir Enero2026 con cuenta Google → click "Analizar" → ver análisis completo.
4. Capturar evidencias.
5. `feature.yaml` → `status: released`.
6. Snapshot `versions/v0.1.0/`.
7. CHANGELOG `[0.1.0]`.
8. Actualizar CONTEXT.md mapa features.

## 5. Estrategia de pruebas

| Test type | Cuándo corre | Costo Foundry |
|---|---|---|
| Unit Extractor (golden) | Siempre CI | $0 |
| Unit Categorizer (mock) | Siempre CI | $0 |
| Unit AnalysisSummary | Siempre CI | $0 |
| Integration routes (DB real + mock Foundry) | Siempre CI | $0 |
| Integration orquestador | Siempre CI | $0 |
| Smoke real `pytest -m foundry_real` | Manual / pre-release | ~$0.001 |
| Eval LLM `pytest -m eval_llm` | Pre-release | ~$0.01 |
| Frontend Karma | Siempre CI | $0 |
| E2E Playwright | Diferido a `qa-e2e@v0.2.0` | — |
| Smoke manual browser | Pre-release | ~$0.01 |

### Test markers nuevos

Registrar en `pyproject.toml`:

```toml
[tool.pytest.ini_options]
markers = [
    "foundry_real: requires az login + Foundry endpoint configured",
    "eval_llm: runs LLM eval against ground truth (costs ~$0.01 per run)",
]
```

### Cobertura mínima

`pytest --cov=app.analysis --cov=workflows.monthly_analysis --cov-fail-under=80`.

## 6. Riesgos y mitigaciones

Heredados de spec §7. Ampliación operacional:

| Riesgo | Mitigación operacional |
|---|---|
| pdfplumber falla con BCP | Capa 1 TDD-first; golden file revisado por humano antes del código |
| Foundry 429 / timeout | Try/except específicos → `FoundryQuotaError`/`FoundryTimeoutError`; retry inteligente (D2) salva Extractor |
| Categorización inconsistente | `temperature=0` + structured output + eval F1 detecta drift |
| Foundry no alcanzable | `pytest -m foundry_real` skip elegante; smoke manual con `az login` |
| Migration 009 rompe gestion-pdfs | `pytest tests/` 92/92 debe seguir pasando post-migration |
| Polling DB excesivo | Cadencia 2s + cancel on navigate; logs request count en dev |
| NGX Charts ↔ zoneless | Smoke component al final de Capa 4 |
| Workflow muere mid-run | Estado en DB; siguiente POST retoma |
| Race: 2 POST simultáneos | `UNIQUE (pdf_id)` + `ON CONFLICT DO NOTHING` |

## 7. Hallazgos operativos

Registrados durante implementación y post-release (siguen plantilla SDD v2 §9).

### 7.1 Capa 1 (Extractor)

Sin hallazgos.

### 7.2 Capa 2 (Categorizer)

Sin hallazgos.

### 7.3 Capa 3 (Workflow + DB)

Sin hallazgos.

### 7.4 Capa 4 (Frontend)

Sin hallazgos.

### 7.5 Capa 5 (Cierre)

Sin hallazgos.

### 7.6 Post-release (v0.1.1)

#### H1.1 Log de `feature mounted` disparado fuera del lifespan

- **Síntoma:** al ejecutar `uv run python main.py`, las 3 líneas `feature mounted feature='app.* (...)' prefix=...` aparecían **antes** del `INFO: Started server process [PID]` y antes de los logs del `bootstrap:`. Orden cronológico invertido en stdout.
- **Causa raíz:** el helper `_log_mounted_features(app)` se invocaba dentro de `create_app()`. Como `framework/api/server.py` instancia `app = create_app()` a nivel módulo (necesario para `uvicorn framework.api.server:app`), el helper se ejecutaba en el momento del **import**, antes de que uvicorn iniciara el lifespan ASGI.
- **Fix verificado:**
  - Renombrado el helper a `log_mounted_features` (público) en `framework/api/server.py`.
  - **Removida** la llamada a `_log_mounted_features(app)` desde `create_app()`.
  - **Movida** la invocación a `framework/core/bootstrap/lifespan.py` justo después del `logger.info("bootstrap: startup complete")`. El helper se llama con `_app` ya con providers montados.
  - Verificación en runtime: el output ahora muestra el orden cronológico correcto (`Started server process → Waiting for application startup → bootstrap: starting → … → bootstrap: startup complete → feature mounted`).
- **Evidencia:** `evidencias/v0.1.1-fix-feature-mounted-log.md`.
- **Impacto en contrato:** none. El cambio es exclusivamente de **orden de logs internos**. No modifica rutas HTTP, schemas, payloads ni RLS. La firma pública del helper se hizo `log_mounted_features` (sin underscore) — antes era privada, ahora exportable, sin breaking changes.
- **Versionado afectado:** `plan` PATCH bump 0.1.0 → 0.1.1. `spec` y `tasks` permanecen en 0.1.0 (no cambian intención ni acciones). `feature.release` PATCH bump 0.1.0 → 0.1.1.

#### H1.2 Port-collision durante validación post-deploy

- **Síntoma:** segunda ejecución de `uv run python main.py` mostraba `bootstrap: provider stopped` inmediatamente después de `bootstrap: startup complete`, con el server cerrándose sin servir requests.
- **Causa raíz:** un proceso uvicorn previo dejado en detached (background del flujo de smoke E2E) seguía ocupando `:8000`. Cuando uvicorn intentaba bind y fallaba, el ASGI lifespan ya había completado el startup pero salía limpiando providers.
- **Fix verificado:** `kill <PID>` del proceso huérfano. No hay cambio de código — es operativo.
- **Evidencia:** `evidencias/v0.1.1-fix-feature-mounted-log.md` §Port collision.
- **Impacto en contrato:** none.
- **Mitigación para futuro:** los scripts de smoke deben matar su propio server al final (usar context manager con `try/finally` o registrar handler `atexit`). Considerar en `qa-e2e@v0.2.0`.

### 7.7 Post-release (v0.1.2)

#### H2.1 Widgets frontend ubicados en `components/analysis-page/` en lugar de `widgets/analysis/`

- **Síntoma:** después del release v0.1.0, una doble verificación rubber-duck contra el plan §2.2 detectó que los componentes `category-spend-chart`, `category-spend-list`, `category-spend-widget` y `transactions-list-widget` se habían creado dentro de `frontend/src/app/components/analysis-page/` en lugar de la ubicación canónica `frontend/src/app/widgets/analysis/<widget-name>/` exigida por el plan.
- **Causa raíz:** durante la Capa 4 prioricé velocidad de implementación y agrupé todo el feature dentro de `components/analysis-page/` para reducir saltos de directorio. El plan §2.2 era explícito sobre la separación `widgets/` (encapsulado, NO importable desde `components/`) vs `components/` (pages + interacción) — ignoré la regla.
- **Fix verificado:**
  - Creados los directorios `frontend/src/app/widgets/analysis/category-spend-widget/` y `frontend/src/app/widgets/analysis/transactions-list-widget/`.
  - Movidos 4 archivos: `category-spend-chart.component.ts`, `category-spend-list.component.ts`, `category-spend-widget.component.ts` (al primer dir) y `transactions-list-widget.component.ts` renombrado desde `transactions-list.component.ts` (al segundo).
  - Renombrada clase exportada `TransactionsListComponent` → `TransactionsListWidgetComponent`.
  - Ajustados imports relativos (`../../services` → `../../../services` desde widgets).
  - Imports en `components/analysis-page/analysis-page.ts` apuntan ahora a `../../widgets/analysis/...`.
  - `ng build --configuration=development` verde: lazy chunk `analysis-page` 1.28 MB sin errores TS.
- **Evidencia:** `evidencias/v0.1.2-fix-widgets-layout.md`.
- **Impacto en contrato:** none. El selector HTML (`<app-category-spend-widget>`, `<app-transactions-list>`, etc.) permanece inalterado — solo cambió el path de los archivos `.ts`. El comportamiento runtime, el HTML rendered y la API HTTP NO cambian.
- **Versionado afectado:** `plan` PATCH bump 0.1.1 → 0.1.2. `spec` y `tasks` siguen en 0.1.0. `feature.release` PATCH bump 0.1.1 → 0.1.2.

#### H2.2 Repositorio sin git inicializado

- **Síntoma:** `git status --short` muestra TODOS los archivos como untracked (`??`). `git diff HEAD` falla con `fatal: bad revision 'HEAD'`. El usuario reportó "en el frontend no hay ningún cambio" porque no podía verlos con herramientas git.
- **Causa raíz:** el repositorio nunca tuvo `git init` o el primer commit. Todo el trabajo SDD (todos los features, snapshots, código) está untracked.
- **Fix verificado:** ninguno en este release — es decisión organizacional fuera del scope de `analisis-pdf-bcp-visa`. Documentado para que `framework-base@v0.2.0` o un nuevo feature de gobernanza lo aborde.
- **Impacto en contrato:** none.
- **Mitigación:** `git init && git add . && git commit -m "initial"` en sesión separada, o estrategia de mono-repo con commits por feature.

#### H2.3 Tests Karma frontend faltantes

- **Síntoma:** el plan §4 Capa 4 paso 8 listaba "Tests Karma para utilidades", pero no se implementó ningún test frontend automatizado.
- **Causa raíz:** la suite Karma del proyecto no estaba en estado base validado. Implementar tests requería investigar el setup de Karma + Jasmine + Angular 20 → trade-off rechazado en favor de cerrar el release con backend tests + eval real F1=1.0 + smoke E2E real.
- **Fix verificado:** ninguno en v0.1.2. **Deuda explícita** documentada para `qa-e2e@v0.2.0`.
- **Impacto en contrato:** none.
- **Mitigación pendiente:** `qa-e2e@v0.2.0` debe incluir specs Playwright que cubran flujos de `/app/analysis/:pdfId` (estados loading / running / completed / failed), reemplazando lo que serían tests Karma unitarios por tests de comportamiento end-to-end.

### 7.8 Post-release (v0.1.3)

#### H3.1 Cero observabilidad runtime durante ejecución del workflow

- **Síntoma:** el usuario ejecutó dos análisis consecutivos (Enero2026 + Febrero2026) sobre el server corriendo en local y NO vio ningún log durante el procesamiento. El stdout solo mostraba los logs de bootstrap y las 3 líneas de `feature mounted`. El workflow ejecutaba 8 segundos de Foundry LLM call + extracción pdfplumber + persistencia Postgres sin emitir señal observable. UX de desarrollo invisible.
- **Causa raíz:** `app/analysis/workflow.py` y `app/analysis/routes.py` declaraban `logger = logging.getLogger(__name__)` usando **stdlib logging**. Pero el framework configura `structlog` con `PrintLoggerFactory` (sin enganchar el root logger stdlib). Resultado: los loggers stdlib **no tienen handler** y se silencian. El método `run()` del orquestador emitía un solo `logger.info("analysis completed", ...)` que era invisible.
  - Adicionalmente, los logs solo cubrían `start` y `completed` — sin pasos intermedios (download blob, extractor, foundry LLM call, persist) ni timing.
- **Fix verificado:**
  - `workflow.py`: cambiado `import logging` → `from framework.utils.logging import get_logger`. Cambiado `logger = logging.getLogger(__name__)` → `logger = get_logger()`.
  - `routes.py`: mismo cambio.
  - **Logs estructurados con timing añadidos** en 8 hitos del workflow:
    1. `analysis: POST /run dispatched new workflow` (route, con `workflow_run_id` + `response_status=202`).
    2. `analysis: workflow started` (orquestador, bind context completo).
    3. `analysis: status=running persisted`.
    4. `analysis: downloading pdf` + `analysis: pdf downloaded` (con `elapsed_ms` + `size_bytes`).
    5. `analysis: extractor starting` + `analysis: extractor completed` (con `n_transactions`, `card_last4`, `period_*`, `elapsed_ms`).
    6. `analysis: categorizer starting (Foundry LLM call)` + `analysis: categorizer completed` (con `categories={...}` por L1, `elapsed_ms`).
    7. `analysis: persisted completed` (con `persist_ms`).
    8. `analysis: workflow completed` (con `total_elapsed_ms`, `total_consumo_pen`, `total_consumo_usd`, `n_categories`).
  - Logs para cache HIT (`extractor reusing checkpoint`, `categorizer reusing checkpoint`), error (`extractor FAILED`, `categorizer FAILED`, `workflow failed` con `error_type` + `error` + stack), y `POST /run` cache HIT + idempotent + smart retry paths.
- **Evidencia:** `evidencias/v0.1.3-fix-runtime-observability.md` con output completo de un workflow real Enero 2026 (12 logs estructurados, 8186 ms total: extractor=111ms, categorizer=8016ms LLM, persist=13ms).
- **Impacto en contrato:** none. Sin cambios de routes, payloads, schemas, RLS, comportamiento HTTP. Solo logging interno.
- **Versionado afectado:** `plan` PATCH bump 0.1.2 → 0.1.3. `spec` y `tasks` siguen en 0.1.0. `feature.release` PATCH bump 0.1.2 → 0.1.3.

### 7.9 Post-release (v0.1.4-rc1) — adopción ADR-004 en Categorizer

#### H4.1 `CategorizerError(RuntimeError)` no alineado con taxonomía AppError

- **Síntoma:** el Categorizer LLM exponía 8 sitios donde se levantaba `CategorizerError(RuntimeError)` sin diferenciar `BusinessRuleError` (regla de dominio violada por output del LLM), `ConfigError` (prompt file ausente en disco) ni `FoundryRateLimit/Unavailable/AuthError` (taxonomía Foundry definida en `framework/foundry/errors.py`). Todos derivaban a `RuntimeError`, lo que volvía indistinguible un bug de plataforma de una falla de input del LLM.
- **Causa raíz:** el feature `analisis-pdf-bcp-visa@0.1.3` precede a `observability-and-error-handling@0.1.0` (ADR-004). Cuando ADR-004 cerró la taxonomía `AppError` y los handlers HTTP/SSE canónicos, el Categorizer quedó como deuda: `CategorizerError` no se mapeaba a ningún envelope canónico, y en al menos un sitio (L246) se filtraba `str(exc)` de Foundry (potencial leak de `tenant_id`/`sub_id` según ADR-004 §6).
- **Fix verificado (PR A):**
  - Eliminada la clase `CategorizerError`. 8 sitios remapeados:
    - `_load_system_prompt` ausente → `ConfigError("categorizer prompt missing")` con `error_code=categorizer.prompt_missing`, log critical con `event_code` (sin path).
    - `_extract_json` JSON no parseable → `BusinessRuleError(error_code=categorizer.invalid_response_shape)`, log warning con `body_length` (sin snippet).
    - `_normalize_to_enum`: helper retorna `None` para categorías desconocidas. El caller (`_resolve_categoria_l1`) emite warning `event_code=categorizer.unknown_l1_fallback` con `raw_l1` truncado a 32 chars y devuelve `Otros`. Modo estricto opt-in vía env `CATEGORIZER_STRICT_ENUM=true` levanta `BusinessRuleError(error_code=categorizer.unknown_categoria_l1)` (uso CI/eval).
    - `_parse_response` `ValidationError` Pydantic → `BusinessRuleError(error_code=categorizer.invalid_response_shape)`, log warning con `validation_errors_count`.
    - `_parse_response` indices faltantes → `BusinessRuleError(error_code=categorizer.response_missing_indices)`, log warning con `missing_count` + `total_count` (sin lista).
    - `categorize_transactions` boundary Foundry (`except Exception`) → `# noqa: BLE001` justificado, log critical `event_code=categorizer.foundry_call_failed` con `exc_info=True`, delega a `classify_foundry_exception(exc)`; bug genuino se envuelve como `ProgrammerError(error_code=categorizer.foundry_call_unexpected)`. **NUNCA** se incluye `str(exc)` en el `message` del envelope.
    - `categorize_transactions` response sin `.text` → `BusinessRuleError(error_code=categorizer.response_no_text)`, log warning con `response_type` (type-name solo).
- **Sanitización (ADR-004 §6):** ningún `message` de envelope incluye paths de filesystem, snippets de LLM response (potencial PII), `str(exc)` de Foundry (potencial tenant/sub/tokens) ni `repr(response)` (potencial internal class leak). Cubierto por 3 tests anti-leak con descripciones controladas (DNI ficticio, tenant_id ficticio, path ficticio).
- **Impacto en contrato:** none externo (handlers HTTP siguen produciendo envelopes ADR-004 canónicos). Sí cambio en jerarquía de excepciones del módulo: `CategorizerError` desaparece. Tests propios actualizados. Verificado por grep que ningún caller externo importaba `CategorizerError`.
- **Versionado afectado:** `feature.release` MINOR 0.1.3 → 0.1.4 (in_progress). `plan` MINOR 0.1.3 → 0.1.4-rc1. `tasks` MINOR 0.1.0 → 0.1.1. `spec` sin cambio (mismo contrato externo).

#### H4.2 (H-inv-1) Contrato de entrada al LLM desalineado con `categorizer_v2.md`

- **Síntoma:** durante la investigación del prompt v2 (ver `investigations/categorizer_v2_impact.md`) se detectó que `_build_user_payload` envía `{index, descripcion, tipo_operacion, monto: str, currency}` mientras que `prompts/categorizer_v2.md §Entrada` declara `{index, descripcion, monto: number, fecha: ISO-8601, tipo_operacion}`. Sin alinear el payload, la futura activación de `PROMPT_VERSION="v2"` degradaría F1 silenciosamente (el LLM v2 no recibiría `fecha`, recibiría `currency` no documentado y `monto` como string en lugar de numérico).
- **Causa raíz:** el prompt v1 no exigía `fecha` y aceptaba strings, lo que toleró la implementación inicial. El v2 endurece el contrato.
- **Fix verificado (PR A):** `_build_user_payload(transactions, prompt_version=PROMPT_VERSION)` ahora acepta `prompt_version`. La rama `v1` preserva el formato histórico (`currency`, `monto: str`, sin `fecha`). La rama `v2` envía `{index, descripcion, monto: float(Decimal), fecha: fecha_consumo.isoformat(), tipo_operacion}` sin `currency`. El default sigue siendo `PROMPT_VERSION="v1"`. La rama v2 queda lista pero **NO activada**.
- **Impacto en contrato:** none externo. Función pública sigue siendo `categorize_transactions` con la misma firma. El selector interno solo se ejerce cuando `PROMPT_VERSION` se mueva a `"v2"` en una sub-iteración futura (`plan@0.1.4`, PR B).
- **Versionado afectado:** mismo bump que H4.1.

### 7.10 PR B — Adopción del prompt v2 + parser backward-compatible

> Sub-iteración que cierra `analisis-pdf-bcp-visa@0.1.4` activando `categorizer_v2.md` como prompt por defecto, validando que F1 macro contra `categorizer_ground_truth.json` no regrese, y agregando observabilidad de `confidence`. Mantiene `categorizer_v1.md` en disco para rollback (D-inv-5).

#### H4.3 Activación de `PROMPT_VERSION="v2"` con parser backward-compatible

- **Síntoma:** PR A dejó la rama `v2` del payload preparada pero `PROMPT_VERSION="v1"` y `PROMPT_PATH=categorizer_v1.md`. El prompt v2 (`prompts/categorizer_v2.md`) ya existía en disco pero no se ejercía. El parser `_CategorizerItem` solo aceptaba la shape v1 (`city` plano, sin `location` ni `confidence`); si activáramos v2 sin parser nuevo, los campos extra serían ignorados silenciosamente por pydantic (`extra='ignore'` default), perdiendo `district` y `confidence` sin auditoría y dejando `city=None` para todos los registros que solo envían `location.city`.
- **Causa raíz:** divergencia de output shape v1 (`{city: str}`) vs v2 (`{location: {city, district}, confidence: float}`) documentada en investigation Q1.
- **Fix verificado (PR B):**
  - Bump `PROMPT_VERSION="v2"`, `PROMPT_PATH=prompts/categorizer_v2.md`.
  - `_CategorizerItem`:
    - Campo opcional `confidence: float | None = Field(default=None, ge=0.0, le=1.0)`.
    - `@model_validator(mode="before")` `_flatten_location` que detecta `location` dict y copia `location.city → city` cuando `city` plano no viene (D-inv-1: aplanar; `district` se descarta sin error). Si el LLM envía ambos `city` y `location.city`, el plano tiene precedencia (idempotencia, evita sobreescritura).
    - Comportamiento backward-compat: respuestas v1 (`{city: "Lima"}`) parsean sin cambio.
  - `_parse_response` emite log INFO `event_code=categorizer.confidence_observed` con `total + low (<0.7) + medium ([0.7, 0.9)) + high (≥0.9)` cuando `confidence` viene en al menos un item. Buckets, no valor crudo (privacidad + bajo cardinalidad de log).
  - `confidence` y `district` **NO se persisten** en `Transaction` (D-inv-1: defer a v0.2.0 cuando Normalizer/PatternDetector los consuman). Tests verifican `hasattr` + `model_dump` para asegurar que el shape externo de `Transaction` no cambió.
  - Corrección de metadata del prompt v2: línea 3 `Versión: v0.2.0` → `Versión: v2` para alinear con `PROMPT_VERSION` constant.
- **Impacto en contrato:** none externo. Schema `Transaction` sin cambio. JSONB persistido en `monthly_analyses` solo cambia el valor de `prompt_versions.categorizer` de `"v1"` a `"v2"`. Análisis previos con `"v1"` siguen siendo válidos. El orquestador (D2 retry inteligente, `workflow.py`) re-ejecuta categorizer cuando detecta `prompt_versions.categorizer` distinto del actual.
- **Versionado afectado:** `plan` 0.1.4-rc1 → 0.1.4 (final). `tasks` 0.1.1 → 0.1.2 (Capa 5 PR B). `feature.release` sigue 0.1.4 (in_progress hasta SHIP).
- **Tests:** 5 nuevos (parser v1 `city` plano, parser v2 `location` flatten, `district` descartado, `confidence` loggeado no persistido, `city` plano gana sobre `location.city`) + 1 defensivo (validator no-dict). Cobertura módulo: 100% (134/134 stmts). Suite completa: 411 passed, 3 deselected.

#### H4.4 F1 v2 gating — evidencia bloqueante de no-regresión

- **Síntoma:** la investigación exigió validar `F1_v2 ≥ 0.95` AND `F1_v2 ≥ F1_v1 − 0.02` antes de mergear PR B. Sin medición real contra Foundry, activar v2 era un cambio ciego.
- **Causa raíz:** el prompt v2 introduce más reglas, política anti-Otros más estricta, canonicalización formal de merchants. Riesgo R1 (F1_v2 < F1_v1).
- **Fix verificado (PR B):**
  - `scripts/measure_categorizer_f1.py` (nuevo, NO en producción): standalone que invoca `categorize_transactions` real contra Foundry, compara contra `categorizer_ground_truth.json` (31 tx Enero 2026) y emite F1 macro + accuracy + per-class breakdown + per-row mismatches + distinct merchants.
  - **F1 v1 baseline** (evidencias/0.1.4/f1_v1_baseline.txt): F1=1.0000, Accuracy=1.0000, L2 exact=1.0000, 0 mismatches, 18 distinct merchants.
  - **F1 v2 candidate** (evidencias/0.1.4/f1_v2_candidate.txt): F1=1.0000, Accuracy=1.0000, L2 exact=1.0000, 0 mismatches, 19 distinct merchants. Confidence distribution: high=30, medium=1, low=0 (LLM calibrado alto).
  - **Gate pasa**: F1_v2 (1.000) ≥ 0.95 ✓ AND F1_v2 (1.000) ≥ F1_v1 − 0.02 (0.980) ✓.
- **Hallazgo secundario H4.5** (no bloqueante): v2 produce 19 merchants distintos vs 18 en v1. Diff: v1 normalizó `HOSP LA SOLIDARIDAD` a `"Hospital La Solidaridad"` (Title Case expandido), v2 lo dejó como `"HOSP LA SOLIDARIDAD"` (uppercase abreviado). Ground truth no compara `merchant_normalized` exact, por eso F1 no lo penaliza, pero el contrato visual hacia UI cambia. **Mitigación**: documentar en investigation rerun como input para `prompts/categorizer_v3.md` (v0.2.0) y/o como motivación para extraer canonicalización a `merchant_aliases_peru_v1.yaml` (D-inv-2). No requiere fix en 0.1.4.
- **Impacto en contrato:** none. Solo metadata histórica de merchants puede mostrar formato distinto entre análisis pre/post 0.1.4.
- **Versionado afectado:** mismo bump que H4.3.

## 8. Referencias

- `spec@0.1.0` — contrato funcional.
- `docs/adrs/ADR-001-rls-guc-namespace.md` — GUC.
- `docs/adrs/ADR-002-testing-strategy.md` — pirámide.
- `CONTEXT.md`.
- `FEATURES/gestion-pdfs@0.1.0` — patrón `app/<feature>/`.
- `FEATURES/qa-e2e@0.1.0` — patrón tests integration.
- `examples/visa/Enero2026.PDF.pdf` — fixture canónico.
