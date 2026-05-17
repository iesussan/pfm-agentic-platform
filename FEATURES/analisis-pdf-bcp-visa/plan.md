---
feature: analisis-pdf-bcp-visa
artifact: plan
version: 0.1.6
status: approved
depends_on:
  - spec@0.1.1
  - adr-001
  - adr-002
  - adr-004
supersedes: plan@0.1.5
---

# Plan de implementación — `analisis-pdf-bcp-visa@0.1.6`

> **Bump PATCH** desde `0.1.5`. Esta versión **NO** cambia comportamiento
> runtime adicional. Añade la sub-fase `PR C — prompt canonicalization
> hardening` (§7.12) que **enriquece el prompt v2** con reglas explícitas
> de canonicalización descubiertas tras `TBH.15` (Enero v1 baseline).
>
> El hallazgo `H4.7` documenta por qué `H4.5` quedó parcialmente invalidado:
> el drift `HOSP LA SOLIDARIDAD` y `Smart Fit Peru` no es exclusivo del
> prompt v2; el prompt v1 también lo produce bajo deployment actual
> `gpt-5.4-mini`. El antiguo gate F1-only enmascaró este gap durante
> `0.1.3`. La curación humana del ground truth Enero representa el ideal
> PFM, no el output histórico de v1.
>
> Esta versión combina cuatro sub-iteraciones:
> - **PR A — AppError migration + sanitización + payload selector** (§7.9, done).
> - **PR B — prompt v2 parser backward-compat + F1 gating** (§7.10, done como candidate).
> - **PR B hardening/eval — downstream quality gate** (§7.11, parcial: TBH.1–TBH.15 done; TBH.16–TBH.20 bloqueados pendiente PR C).
> - **PR C — prompt canonicalization hardening** (§7.12, sub-fase activa).
>
> SHIP de `0.1.4` requiere ahora: cerrar PR C → re-correr TBH.16–TBH.18
> con v2 endurecido → si el gate absoluto de `AC-18` pasa, activar v2 en
> runtime + SHIP. Si no pasa, diferir v2 a `0.1.5+` con razón documentada.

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
- **Hallazgo secundario H4.5** (BLOQUEANTE SHIP 0.1.4 desde `plan@0.1.5`, ver §7.11): v2 produce 19 merchants distintos vs 18 en v1. Diff: v1 normalizó `HOSP LA SOLIDARIDAD` a `"Hospital La Solidaridad"` (Title Case expandido), v2 lo dejó como `"HOSP LA SOLIDARIDAD"` (uppercase abreviado). Ground truth `categorizer_ground_truth.json` no compara `merchant_normalized` exact, por eso F1 macro no lo penaliza, pero el **contrato visual hacia UI cambia y el merchant queda fragmentado entre meses** (`pattern-detector` v0.2.0 detectaría dos suscripciones distintas para el mismo hospital). Bajo `spec@0.1.1 §D13 + AC-18`, este drift **bloquea la activación de `PROMPT_VERSION="v2"` en runtime** hasta que el evaluador extendido (§7.11) lo apruebe o reciba waiver humano explícito.
- **Impacto en contrato:** none directo en 0.1.4 (runtime sigue v1 vía commit `chore` 968c549). El waiver/aprobación se traza en `evidencias/0.1.4/diff_per_tx_v1_vs_v2.json` (sub-fase §7.11).
- **Versionado afectado:** mismo bump que H4.3.

### 7.11 PR B hardening/eval — downstream quality gate (sub-fase 0.1.5)

> Sub-fase activa abierta tras detectar que `F1 macro L1 = 1.000` no
> garantiza calidad downstream PFM (H4.5). Bloquea SHIP de `0.1.4`.
> Formaliza el gate `AC-18` de `spec@0.1.1`. No introduce nuevo runtime:
> solo evaluación, fixtures, evidencia y decisión.
>
> El commit `chore` 968c549 ya revirtió `PROMPT_VERSION` a `"v1"`
> mientras esta sub-fase ejecuta. PR B funcional (parser
> backward-compat, validator `_flatten_location`, log
> `confidence_observed`, prompt v2 en disco, fixtures y evidencias
> básicas) permanece mergeado en `main` como candidate.

#### H4.5 (re-clasificación) — Merchant canonicalization drift no detectado por F1

- **Síntoma:** `merchant_normalized` cambia entre `prompt_versions` sin que ningún gate lo detecte. Ejemplo concreto: `"HOSP LA SOLIDARIDAD"` (v2) vs `"Hospital La Solidaridad"` (v1). El usuario lo ve como dos merchants distintos. `pattern-detector` v0.2.0+ lo trataría como dos suscripciones independientes. Recurring expense detection se rompe.
- **Causa raíz:** el ground truth `categorizer_ground_truth.json` solo testea `categoria_l1` y `categoria_l2`. El campo `merchant_normalized` no tiene expected. F1 macro L1 es ciego a este campo.
- **Estado:** BLOQUEANTE SHIP 0.1.4. Re-clasificado en `plan@0.1.5` (antes era "no bloqueante" en `plan@0.1.4`).
- **Fix esperado (sub-fase §7.11):** ground truth extendido humano + gate `AC-18` + tests anti-silent-degradation + waiver explícito por critical merchant si aplica.

#### H4.6 F1 macro L1 insuficiente como gate único para LLM prompts en PFM

- **Síntoma:** `plan@0.1.4 §7.10 H4.4` declaró que `F1_v2 ≥ 0.95 AND F1_v2 ≥ F1_v1 − 0.02` era suficiente para activar `PROMPT_VERSION="v2"`. La medición pasó (F1=1.000) pero H4.5 demuestra que ese gate es ciego a drift de canonicalización.
- **Causa raíz:** un gate que solo mide accuracy de categorías no detecta degradación en otros campos del contrato (merchant_normalized, city, district, confidence). El contrato funcional PFM es **más amplio** que solo L1.
- **Fix verificado (§7.11):** introducir gate multi-métrica `AC-18` (`spec@0.1.1`) que mide L1 accuracy, F1 macro L1, L2 exact, merchant_normalized exact, city exact, critical regressions, stability multi-run y stability multi-mes.
- **Impacto en contrato:** none externo. Solo formaliza el contrato implícito de canonicalización y endurece el proceso de adopción de nuevos prompts.

#### Decisiones de sub-fase (D-hard-1..5)

| D-id | Decisión | Justificación | Versión |
|---|---|---|---|
| D-hard-1 | **Fuente Febrero = `BcpVisaExtractor` determinístico sobre `examples/visa/Febrero2026.pdf`** → `fixtures/extractor_febrero_golden.json` (raw) → `fixtures/categorizer_benchmark_febrero.json` (curado). No usar narrativa previa ni inventar datos. | Extractor tiene 100% cov, output reproducible. Cumple "no inventar datos". | plan@0.1.5 |
| D-hard-2 | **Foundry budget mínimo = 5 calls**: Enero v1 baseline (reusar evidencia), Enero v2 (1), Stability Enero v2 (3), Febrero v2 (1). Stability Febrero solo si el 1er run muestra drift en critical/recurring, low confidence general, o clasificación sospechosa en RIMAC/VIA MIX. | Stability intra-mes (Enero 3-run) ya cubre la mayor parte del riesgo. Multi-mes 1-run + recurring cross-check detecta drift cross-mes. Escalation contingente reduce costo Foundry. | plan@0.1.5 |
| D-hard-3 | **Runtime durante hardening = `PROMPT_VERSION="v1"`** vía commit `chore` dedicado (968c549). Re-activación de v2 condicionada a aprobación del gate. | "PR B candidate" no debe estar runtime-activo. Si el gate falla, opción (b) del mandato — cerrar 0.1.4 solo con PR A — es trivial (no requiere revert quirúrgico). | plan@0.1.5 |
| D-hard-4 | **Curación merchant_normalized = híbrido**: auto-curar obvios (Apple, Netflix, Smart Fit, Metro, Plaza Vea, Airbnb, KFC, BCP Banca Móvil, SISOL, Laboratorios Roe, Inkafarma/Mifarma/Boticas y Salud) según reglas explícitas de `merchant_canonicalization_rules.md`. Marcar `needs_human_review` para ambiguos (VIA MIX, FARMA SOLUTIONS, gateways IZI/IKF, merchants truncados o desconocidos, drifts v1↔v2). Batch único `ask_user` consolidado al final del fixture, no tx-by-tx. | Cumple "no introducir nuevo prompt como default sin evidencia" y "revisar manualmente critical merchants". Costo humano acotado. Reglas auditables. | plan@0.1.5 |
| D-hard-5 | **Bump `spec.md` 0.1.0 → 0.1.1** (PATCH aclaratorio) con `D13` (contrato merchant canonicalization) + `AC-18` (gate extendido) + §3.3.1 (downstream impact). | "F1 L1 no es gate único" debe estar formalizado en spec, no solo en plan. Sharpen fuzzy language (`grill-with-docs`). | plan@0.1.5 |

#### Decisiones de dominio cerradas durante sub-fase

- **D-inv-6 (cerrada)**: `RIMAC REC VH USD` → `categoria_l1=Hogar y servicios`, `categoria_l2=Seguro`. Razón: Rímac es proveedor externo (aseguradora), no cargo propio del banco. La L2 `Seguro` bajo `Cargos bancarios` queda reservada para seguros emitidos por BCP (desgravamen, seguro de tarjeta, comisión, interés). En `0.1.4` se mantiene L2 = `Seguro` (no `Seguro vehicular`) para evitar fragmentación. `Seguro vehicular` como L2 específica se difiere a `v0.2.0` si se decide ampliar taxonomía. Trazabilidad: investigation `categorizer_v2_impact.md` Q5 + plan@0.1.5 §7.11.

#### Definition of Done de la sub-fase (gates `AC-18`)

Para autorizar SHIP de `0.1.4` con `PROMPT_VERSION="v2"` activo:

1. **Enero v1 baseline reusado/re-medido** con métricas extendidas → `evidencias/0.1.4/{f1_v1_baseline.txt, merchant_normalization_enero_v1.txt}`.
2. **Enero v2 evaluado** → `evidencias/0.1.4/{f1_v2_run.txt, merchant_normalization_enero_v2.txt}`. Gates: L1=1.000, F1≥0.99, L2≥0.98, merchants≥0.95, 0 critical regressions.
3. **Enero v2 stability 3-run** → `evidencias/0.1.4/v2_stability_3_runs_enero.{txt,json}`. L1/L2/merchant/city idénticos en los 3 runs.
4. **Febrero v2 evaluado** (1-run, escalar a 3 si sospechoso) → `evidencias/0.1.4/categorizer_benchmark_febrero_results.txt`. Approved cases pass = 100%. RIMAC sigue `D-inv-6`. Pagos BCP siguen `Cargos bancarios/Pago tarjeta`.
5. **Diff v1 vs v2 Enero** → `evidencias/0.1.4/diff_per_tx_v1_vs_v2.json`. Cada tx con `drift_type` + `decision` + `decision_reason`. Drift en critical merchants requiere waiver humano.
6. **Recurring merchants Enero vs Febrero v2** → `evidencias/0.1.4/recurrent_merchants_enero_febrero_v2.json`. Apple/Netflix/Smart Fit/Metro/Plaza Vea/BCP Banca Móvil canonicalizan idénticos entre meses.
7. **Tests anti-silent-degradation** en `tests/unit/workflows/test_categorizer.py`: city Lima preserved, district no rompe, sin city → None, HOSP LA SOLIDARIDAD canonicaliza al canon esperado o queda `needs_human_review`.
8. **Prompt v2 alineado**: `prompts/categorizer_v2.md` no menciona `GPT-5.5-mini`. Es model-agnostic o explícitamente `gpt-5.4-mini`. §Entrada coincide con `_build_user_payload v2`.
9. **Reglas canonicalización documentadas** en `evidencias/0.1.4/merchant_canonicalization_rules.md`.
10. **Gate summary** consolidado en `evidencias/0.1.4/prompt_v2_gate_summary.md`.
11. **Suite verde** + **cov categorizer.py = 100%** + **ruff verde** (scope categorizer).
12. **Decisión final** explícita: SHIP con v2 activo, o revertir PR B, o diferir v2 a 0.1.5/0.1.6, o mantener experimental.

#### Trazabilidad de la sub-fase

- Sub-fase activa: `plan@0.1.5 §7.11`.
- `tasks@0.1.3 Capa PR-B-Hardening` (TBH.1–TBH.23).
- `spec@0.1.1 AC-18` + `D13` + §3.3.1.
- Hallazgos: H4.5 (re-clasificado a bloqueante), H4.6 (gate único insuficiente).
- Decisiones: D-hard-1..5 + D-inv-6.
- Commit `chore` reversión runtime: 968c549.

### 7.12 PR C — prompt canonicalization hardening (sub-fase 0.1.6)

#### Contexto y justificación (H4.7)

`TBH.15` (Enero v1 baseline extendido) reveló que el prompt v1 **también
produce drift de canonicalización** bajo deployment `gpt-5.4-mini`:

| Tx | Descripción raw | v1 output | Ground truth ideal |
|---|---|---|---|
| #4 | `Smart Fit Peru MIRAFLORES PE` | `Smart Fit Peru` | `Smart Fit` |
| #14,15,19 | `HOSP LA SOLIDARIDAD CH LIMA PE` | `HOSP LA SOLIDARIDAD` | `Hospital La Solidaridad` |

Resultado v1 medido contra ground truth Enero extended (curado humano):

- `L1 accuracy = 1.0000` ✅
- `L1 macro F1 = 1.0000` ✅
- `L2 exact match = 1.0000` ✅
- `merchant_normalized exact = 0.8065` ❌ (target ≥ 0.95)
- `critical merchant regressions = 4` ❌ (target = 0)
- `city exact match = 0.9355`

Esto invalida parcialmente `H4.5`:

> H4.5 atribuía el drift `HOSP LA SOLIDARIDAD` exclusivamente al prompt v2.
> En realidad, el prompt v1 produce el mismo drift bajo deployment actual.
> El gate F1-only del antiguo `0.1.3` enmascaró este gap porque no medía
> `merchant_normalized` exact-match contra ground truth curado.

#### H4.7 — Merchant canonicalization gap existed in v1

- **Síntoma:** Ground truth Enero curado humanamente con convenciones
  (Title Case, expansión `HOSP→Hospital`, anti-fragmentación Smart Fit)
  que ningún prompt actual aprende automáticamente. v1 preserva UPPER del
  raw del POS y no expande abreviaturas. v2 mejora algunos casos pero
  hereda el mismo gap conceptual.
- **Causa raíz:** Ni `categorizer_v1.md` ni `categorizer_v2.md` enseñan
  reglas explícitas de canonicalización al LLM. Asumen que el modelo
  infiere convenciones PFM por sentido común, lo cual no es estable a
  través de deployments ni en transacciones edge.
- **Fix propuesto:** Enriquecer `categorizer_v2.md` con un bloque de
  reglas explícitas de canonicalización derivadas del contrato `D13`
  (`spec@0.1.1 §4`) y de `merchant_canonicalization_rules.md`.
- **Impacto en contrato:** `none`. El contrato `D13` no cambia; PR C
  solo mejora la implementación del prompt para cumplirlo en runtime.
- **Bloqueante SHIP:** sí, hasta cerrar PR C + re-correr TBH.16-18 con
  v2 endurecido.

#### Alcance funcional de PR C

Enriquecer `prompts/categorizer_v2.md` con reglas explícitas en una
sección nueva `§ Canonicalización de merchants`:

1. **Expansión de abreviaturas del banco/POS:**
   - `HOSP <X>` → `Hospital <X>`
   - `POLICLINICO <X>` → `Policlínico <X>`
   - `LAB <X>` / `LABORATORIO <X>` / `LABORATORIOS <X>` → `Laboratorio <X>`
     o `Laboratorios <X>` (singular vs plural según la marca real).
2. **Anti-fragmentación de marcas con multi-sucursal:**
   - `Smart Fit Peru <ciudad>`, `SMARTFIT <sucursal>` → todos `Smart Fit`.
3. **Stripping de gateways:**
   - `IZI*<MERCHANT>` → `<MERCHANT>` (procesador de pagos).
   - `EBN*<MERCHANT>` → `<MERCHANT>` (procesador).
   - `IKF <merchant>` → mapear a marca real (ej `IKF 978 → KFC`).
4. **Stripping de prefijos numéricos de sucursal:**
   - `133 PVEA GUARDIA CIVIL` → `Plaza Vea Guardia Civil`.
   - `MFAA07 HUAYLAS METRO` → `Metro Huaylas`.
5. **Canonicalizaciones específicas confirmadas en TBH.12:**
   - `RIMAC REC VH` → `Rímac Seguros` (con acento, sufijo Seguros).
   - `VIA MIX CHORRILLOS` → `Víamix La Campiña` (centro comercial).
   - `FERREINKA` → `Ferreinka` (ferretería local, Hogar y servicios).
   - `IZI*MERCADO SANTA MARI` → `Mercado Santa María`.
   - `PROMART` → `Promart` (preservar Title Case; no UPPER).
6. **Title Case por defecto** (regla §1.1 de canonicalization rules):
   - Excepciones preservar marcas oficiales en ALL CAPS (`KFC`, `BCP`,
     `SISOL`) o sigla institucional.
7. **Strip de sufijos geográficos genéricos del POS:**
   - ` LIMA PE`, ` PE`, ` CA`, ` GB` no son parte del merchant.

#### Estrategia de implementación

- Editar `backend/src/workflows/monthly_analysis/prompts/categorizer_v2.md`:
  añadir sección `§ Canonicalización de merchants` después de `§ Reglas
  estrictas` y antes de la sección de ejemplos (si existe), con tabla de
  reglas + ejemplos canónicos derivados de
  `evidencias/0.1.4/merchant_canonicalization_rules.md`.
- NO cambiar código de producción. NO bumpear `PROMPT_VERSION`. El
  prompt sigue siendo `v2`; el contenido se enriquece.
- NO cambiar parsers ni modelos. El shape sigue siendo el mismo
  (`location.city`, `confidence`, etc).

#### Estrategia de pruebas

- `pytest -q` debe seguir verde sin cambios (prompt es text, no afecta
  parsers).
- `ruff check` sigue verde.
- No se requieren tests nuevos hasta `TBH.21` (anti-silent-degradation
  Pydantic).
- Re-ejecutar `TBH.16-18` después de PR C con el prompt endurecido para
  verificar mejora real vs v1 baseline.

#### Definition of Done (PR C)

1. **Prompt v2 endurecido**: `categorizer_v2.md` con sección
   `§ Canonicalización de merchants` con las 7 reglas anteriores.
2. **Suite verde** (`pytest -q` 411+ pass).
3. **Ruff verde** (`ruff check src tests scripts`).
4. **TBH.16 ejecutado** con v2 endurecido vs ground truth Enero extended.
5. **TBH.17 ejecutado** (stability 3-run con v2 endurecido).
6. **TBH.18 ejecutado** (Febrero v2 endurecido).
7. **Comparación v2-hardened vs v1-baseline** documentada en
   `evidencias/0.1.4/diff_v2_hardened_vs_v1_baseline.json`.
8. **Decisión final** explícita: si el gate absoluto `AC-18` pasa con v2
   endurecido → activar v2 en runtime + SHIP. Si no pasa, diferir v2 a
   `0.1.5+` con justificación + PR D para iteración adicional.

#### Trazabilidad de PR C

- Sub-fase activa: `plan@0.1.6 §7.12`.
- `tasks@0.1.4 Capa PR-C-Canonicalization` (TPC.1–TPC.3).
- `spec@0.1.1 D13` (contrato auditable, no cambia).
- Hallazgo: H4.7 (gap existió en v1, gate F1-only lo enmascaró).
- Evidencia base: `evidencias/0.1.4/tbh15_enero_v1_extended.{json,txt}`.
- Decisión humana (sesión 2026-05-16): pausar TBH.16-18; enriquecer
  prompt v2; mantener gate absoluto; solo SHIP si gate pasa.

## 8. Referencias

- `spec@0.1.1` — contrato funcional con `D13` + `AC-18` (merchant canonicalization).
- `docs/adrs/ADR-001-rls-guc-namespace.md` — GUC.
- `docs/adrs/ADR-002-testing-strategy.md` — pirámide.
- `docs/adrs/ADR-004-observability-and-error-handling.md` — taxonomía AppError.
- `CONTEXT.md`.
- `FEATURES/gestion-pdfs@0.1.0` — patrón `app/<feature>/`.
- `FEATURES/qa-e2e@0.1.0` — patrón tests integration.
- `FEATURES/analisis-pdf-bcp-visa/investigations/categorizer_v2_impact.md` — investigation D-inv-1..7.
- `examples/visa/Enero2026.PDF.pdf` — fixture canónico Enero.
- `examples/visa/Febrero2026.pdf` — fuente determinística para `categorizer_benchmark_febrero.json` (D-hard-1).
