# miluca — Contexto del proyecto

> Documento vivo de referencia para todo colaborador (humano o agente). Resumen del producto, lenguaje del dominio, estado actual, stack y dónde se documenta cada decisión.

Referenciado por `.github/copilot-instructions.md §20` (skill `grill-with-docs`). NO es un feature SDD: se actualiza inline cuando una release cambia el panorama.

Última actualización: 2026-05-16.

---

## 1. Visión

**miluca** (`miluca.pe`) es una plataforma de Personal Finance Management (PFM) **agéntica** para usuarios en Perú, con foco inicial en **análisis de estados de cuenta de tarjeta de crédito BCP Visa**.

Propuesta de valor:

- El usuario sube un PDF mensual de su estado de cuenta.
- Un workflow agéntico (Microsoft Agent Framework + Azure AI Foundry) parsea, normaliza, categoriza y detecta patrones de consumo.
- Devuelve un análisis estructurado: distribución por categoría, gasto hormiga, candidatos a suscripción, anomalías y recomendaciones accionables.

Restricciones de diseño:

- **Mobile-first** (target inicial: 375px viewport).
- **Local-first**: todo el stack corre en local (Apple Container Runtime + Foundry remoto) antes de desplegarse a Azure.
- **Federación pura** de auth (Modelo A): el backend NO emite tokens propios; valida `id_token` externo de Google/Microsoft en cada request.
- **Privacidad**: PDFs y data del usuario aislados por RLS Postgres + ownership en Blob.

Fuera de alcance del MVP:

- Multi-banco (solo BCP Visa en Fase 1; Interbank, BBVA, Diners en Fase 3).
- Análisis multi-mes / agregado (Fase 2).
- ChatAgent conversacional (Fase 2).
- OCR de PDFs escaneados.

---

## 2. Lenguaje ubicuo

Términos del dominio que aparecen en specs, plans, código y UI. Definiciones canónicas:

### Negocio (PFM)

| Término | Definición |
|---|---|
| **Statement** | Estado de cuenta mensual de la tarjeta. Equivale a un PDF subido. |
| **Ciclo de facturación** | Período entre fecha de apertura (`period_start`) y fecha de cierre (`period_end`) en que se acumulan los consumos. Para BCP cae a mid-month (ej. 26-dic-2025 al 25-ene-2026). |
| **Mes de cierre** | `period_end.month` — convención BCP para nombrar el statement (ej. "Enero 2026" para ciclo 26-dic → 25-ene). NO confundir con mes de apertura. **D15 gestion-pdfs**. |
| **Fecha límite de pago** | `payment_due_date` — fecha tope para pagar sin recargo (ej. 23-feb-2026). Campo más accionable del statement para el usuario PFM. **D16 gestion-pdfs**. |
| **Línea de crédito / utilizada / disponible** | Límites de la tarjeta extraídos del header. |
| **Hormiga** | Microcompras frecuentes en el mismo merchant que suman al mes. Heurística v0.1.0: ≥3 visitas + ticket promedio < S/30 + total > S/50. |
| **Candidato a suscripción** | Cargo que parece recurrente mensual (Netflix, Apple, Spotify, etc.). Con un solo mes no se puede confirmar — confirmación viene en `analisis-multimes`. |
| **Anomalía del mes** | Transacción cuyo monto se desvía >2σ del baseline mensual. |
| **MonthlyAnalysis** | Pydantic root model que captura el output completo del workflow de análisis (header + transacciones + patterns + recomendaciones + resumen ejecutivo). |
| **Categoría L1** | Enum cerrado de 13 categorías de gasto (gastronomía, salud, transporte, entretenimiento, etc.). Definidas en la spec de `analisis-pdf-bcp-visa`. |
| **Categoría L2** | Sub-categoría libre (string corto) bajo cada L1. No agregada en charts globales pero filtrable. |

### Arquitectura / Plataforma

| Término | Definición |
|---|---|
| **Federación pura (Modelo A)** | El backend valida `id_token` externo de Google/Microsoft contra JWKS en cada request. NO emite tokens propios. Roles dinámicos desde DB. |
| **GUC `app.current_user_id`** | Postgres GUC seteada por el resolver en cada request para activar las policies RLS. Convención estándar (Supabase, Neon, AWS RDS). **ADR-001**. |
| **Test resolver** | Módulo Python paralelo a `oauth_resolver` que decodifica JWT alg=none sin validar firma. Solo activo bajo `config/playwright.toml`. **ADR-003**. |
| **Defense-in-depth (6 capas)** | Estrategia ADR-003: archivo separado · config explícita · runtime guard prod · banner ASCII · CI gate (deuda v0.2.0) · Docker multi-stage (deuda v0.2.0). |
| **WorkflowProvider** | Provider del framework que carga `WORKFLOW_FACTORIES` declarados en TOML y los expone vía `GET /workflows`. |
| **FoundryProvider** | Provider del framework que mantiene el cliente Azure AI Foundry con `DefaultAzureCredential` (CLI/MI). |
| **CheckPointProvider** | Provider del framework para checkpointing de Workflows MAF. Permite reanudar workflows tras falla de nodo sin reparseaar pasos previos. |
| **WidgetRegistry** | Estructura JSON `tool_result → componente Angular` que permite a cada feature mapear sus outputs a widgets UI sin tocar el framework. |
| **SSE streaming** | Server-Sent Events para emitir eventos progresivos del Workflow al frontend (`workflow_node_started`, `workflow_node_completed`, etc.). **No implementado** todavía. |
| **`<widget-outlet>`** | Componente Angular que resuelve el `result_widget` de cada evento SSE al componente registrado. |

### Testing

| Término | Definición |
|---|---|
| **Pirámide TDD + BDD** | Estrategia ADR-002: TDD unit obligatorio para funciones puras · integration para wiring · BDD/Playwright para flujos de usuario. |
| **Golden data** | Input concreto + output esperado con valores exactos (no tipos ni longitudes). Obligatorio para lógica determinística (§6.1 SDD v2). |
| **Test tibio** | Aserción de tipo, longitud o presencia de keys sin valor concreto. Rechazado por ADR-002. |
| **`loginAs(page, userKey)`** | Helper Playwright que construye JWT alg=none y lo persiste en localStorage antes de navegar. **D6 qa-e2e**. |

### Taxonomía HTTP canónica (post observability-and-error-handling@0.1.0)

El mapeo `AppError → HTTP status` se resuelve por MRO en `framework/api/error_handlers._STATUS_MAP`. Cualquier dashboard, alerta o policy externa debe asumir esta semántica:

| Status | Significado | Ejemplos de excepciones |
|---|---|---|
| **401** | Usuario/token inválido | `InvalidCredentialsError`, `InvalidExternalTokenError`, `EmailNotVerifiedError` |
| **403** | Política/regla (no usado aún por taxonomía base; reservado para autorización futura) | — |
| **409** | Corrupción / incompatibilidad de datos | `DataCorruptionError` |
| **422** | Business rule | `BusinessRuleError`, `PdfParseError`, `PdfTooLargeError` |
| **500** | Deployment / config / programmer bug | `ProgrammerError`, `ConfigError`, **`FoundryAuthError`** (la credencial rechazada es la app identity del backend, no del usuario) |
| **503** | Transient infra / provider | `TransientError`, `AuthProviderError`, `FoundryRateLimitError`, `FoundryUnavailableError`, `JWKSFetchError` |

Reglas de invariancia:
- `retry: true` solo para subclases de `TransientError`.
- `exc_info=True` (stack trace en logs) solo para subclases de `ProgrammerError` o `DataCorruptionError`.
- Cualquier excepción no clasificada que llegue al handler global se mapea a 500 y se loguea critical (handler `_unhandled_exception_handler`).

### Errores y observabilidad

Vocabulario transversal definido por **ADR-004** e implementado por `observability-and-error-handling@>=0.1.0`.

| Término | Definición |
|---|---|
| **`AppError`** | Clase base de todas las excepciones de dominio/runtime del proyecto. Permite `except AppError` sin capturar `KeyboardInterrupt`/`SystemExit`. Vive en `framework/errors.py`. |
| **`BusinessRuleError`** | Error esperado de dominio o user input (PDF corrupto, payload no soportado). HTTP 400/409/422. Hereda `AppError`. |
| **`TransientError`** | Error recuperable; el cliente puede reintentar. HTTP 503 o retry interno. Hereda `AppError`. |
| **`AuthProviderError`** | Proveedor externo de auth (Google/MS JWKS) no disponible o inconsistente. HTTP 503. **Hereda `TransientError`**. |
| **`InvalidCredentialsError`** | Token externo inválido, expirado, mal firmado, audiencia incorrecta o usuario no federado. HTTP 401. Hereda `AppError`. |
| **`DataCorruptionError`** | Dato persistido incompatible con la lógica actual. HTTP 409/500 según endpoint. Distinto de `psycopg.IntegrityError` (que es violación de constraint a nivel DB). |
| **`ProgrammerError`** | Bug de código (invariante violado, branch imposible alcanzado). HTTP 500 + log critical. |
| **`ConfigError`** | Configuración inválida en startup (`AppCfg` incompleto/incoherente). HTTP 500 + log critical. **Hereda `ProgrammerError`** porque un AppCfg inválido es bug de despliegue, no falla transitoria. Anticipado para `lifespan.py` AC14 en PR 2. |
| **`error_code`** | String estable `<domain>.<id>` (ej. `transient.foundry_unavailable`, `business.pdf_unsupported_bank`, `auth.invalid_token`, `internal`). Cliente lo cita en soporte; agrupa por categoría. Aparece en SSE envelope y body de errores HTTP. |
| **`correlation_id`** | Identificador por request inyectado por middleware. Aceptado vía header `X-Request-Id` si pasa validación `^[A-Za-z0-9_-]{8,64}$`; en otro caso generado server-side (uuid4 hex). Disponible en `request.state.correlation_id`, en `contextvars` (structlog), en header de respuesta `X-Request-Id`, y en body de errores `AppError`. |
| **`event_code`** | Campo estructurado en logs con identificador estable `<dominio>.<snake_case>` (ej. `bootstrap.startup_begin`, `auth.invalid_token`, `provider.mount_failed`). **Aditivo**: el campo `event` original (structlog) queda como mensaje humano para `ConsoleRenderer`. |
| **`log_salt`** | Pepper configurado en `[app].log_salt` para `hash_user_id`. Obligatorio en `app.environment == "prod"` (fail-fast en startup si vacío). Opcional con warning `pii.salt_missing` una vez por proceso en `local`/`dev`. Rotación rompe correlación histórica → manual e intencional. |
| **`AppCfg.environment`** | `Literal["local", "dev", "prod"]`, default `"local"`. Existente en `framework/config.py`. Gate para validaciones que solo deben enforce-arse en prod (ej. `log_salt` obligatorio). |
| **SSE error envelope** | Sub-tipo del shape SSE: `{"type":"error","content":{"error_code","message","retry","correlation_id"}}`. Sin campo `code` legacy. |
| **HTTP error envelope** | Para `AppError`: `{"error_code","message","retry","correlation_id"}` + header `X-Request-Id`. Para `HTTPException`/`RequestValidationError`: shape default FastAPI + `correlation_id` añadido. |
| **Provider mount** | Fase posterior a `startup()` que cablea el recurso del provider al `app.state`. Si falla, el provider debe mutar `state.health[self.name]={"ok":False,"detail":...}` y emitir `bootstrap.provider_mount_failed` (error). **Firma de `BaseProvider.mount` no cambia**: la convención vive en el cuerpo del propio mount. |
| **`classify_foundry_exception`** | Helper puro en `framework/foundry/errors.py` que traduce excepciones del SDK Azure Foundry (429/5xx/auth/timeout) a subclases tipadas: `FoundryRateLimitError(TransientError)` → 503, `FoundryUnavailableError(TransientError)` → 503, `FoundryAuthError(ConfigError)` → **500** (no 401: la credencial rechazada es la app identity del backend, no del usuario). Consumidores lo invocan explícitamente en sus boundaries. |

---

## 3. Mapa de features

### Estado actual (verificado contra `feature.yaml` / `spec.md` 2026-05-16)

| Feature | Versión | Status | Snapshot | Notas |
|---|---|---|---|---|
| `infra-base` | 0.1.0 | approved | — | Terraform escrito y validado pero NO desplegado. Diferido hasta cerrar Fase 1 completa. |
| `framework-base` | 0.1.0 | draft | — | En uso pero no formalmente cerrado. Provee `WorkflowProvider`, `FoundryProvider`, `CheckPointProvider`, `WidgetRegistry`. Pre-SDD-v2. Hardening cross-cutting absorbido por `observability-and-error-handling@0.1.0`. |
| `auth-oauth` | **0.1.2** | **released** | v0.1.0 + v0.1.2 | Modelo A federación pura. Migration 008 (D13) extiende `users.provider` con valor `test`. |
| `gestion-pdfs` | 0.1.0 | implemented | v0.1.0 | Upload + list + download + delete PDFs. 19 decisiones cerradas (D1-D19). Pre-SDD-v2 mid-flight; falta `feature.yaml`. |
| `qa-e2e` | **0.1.0** | **released** | v0.1.0 | 22 tests Playwright para gestion-pdfs. Test resolver pluggable + ADR-003. |
| `analisis-pdf-bcp-visa` | **0.1.3** | **released** | v0.1.0, v0.1.1, v0.1.2, v0.1.3 | Vertical slim: Extractor TDD (pdfplumber) + Categorizer LLM (gpt-5.4-mini, F1 ≥ 0.95) + endpoints async idempotentes con checkpoints livianos + frontend NGX Charts en `widgets/analysis/`. Patches: v0.1.1 fix log timing (H1.1/H1.2), v0.1.2 refactor frontend a `widgets/analysis/` (H2.1/H2.2/H2.3), v0.1.3 observabilidad runtime workflow con logs estructurados (H3.1). |
| `observability-and-error-handling` | **0.1.0** | **released** | v0.1.0 | Capability transversal cross-feature. Implementa ADR-004: taxonomía `AppError` + 6 subclases, helpers PII, request-id middleware, `event_code` namespace, SSE envelope canónico, mount/migrate health degradation, BLE allowlist=0 + 4-criteria audit (boundary/exc_info/typed/anti-PII), PII enforcement programático. 15 ACs full, 7 decisiones (D1-D7 incl. rename `MilucaError`→`AppError`), 28 hallazgos cerrados. Suite 391 passed. |

### Grafo de dependencias

```
infra-base ─────────────────┐
                            ▼
framework-base ─────────────┤◀── observability-and-error-handling (cross-cutting)
                            ▼
auth-oauth ─────────────────┤
                            ▼
                 gestion-pdfs ──────┐
                            │       │
                            ▼       ▼
              qa-e2e (target)  analisis-pdf-bcp-visa
```

Reglas:

- `auth-oauth@>=0.1.2` requerido por `qa-e2e` (migration 008 — `provider='test'`).
- `gestion-pdfs@>=0.1.0` requerido por `qa-e2e` (target del suite) y por `analisis-pdf-bcp-visa` (provee `pdf_id` + Blob).
- `framework-base` actúa como dep transversal: todos los demás dependen de sus providers.
- `observability-and-error-handling@>=0.1.0` actúa como capability cross-cutting sobre `framework-base`: provee `AppError` taxonomía, request-id middleware, helpers PII, SSE envelope canónico, `event_code` namespace. Todo feature backend que emita errores HTTP/SSE o logs estructurados consume esta capability.

---

## 4. Stack tecnológico

### Backend

- **Python 3.13** + `uv` para deps.
- **FastAPI** + **uvicorn** (async ASGI).
- **Microsoft Agent Framework 1.2.2** (`agent-framework`) para workflows agénticos.
- **Azure AI Foundry** (`gpt-5.4` + `gpt-5.4-mini`) accedido vía `DefaultAzureCredential` (CLI local / Managed Identity prod). **Sin API keys**.
- **PostgreSQL** vía `psycopg v3` sync + dataclasses (NO SQLAlchemy ORM en queries de negocio; SQLAlchemy solo lo usa Alembic).
- **Alembic** para migrations. Head actual: **008**.
- **pypdf** para extracción text-only de PDFs. `pdfplumber` planeado para `analisis-pdf-bcp-visa` (tablas estructuradas).
- **Azure Blob Storage** (Azurite local · User Delegation SAS en prod).
- **pytest** + `pytest-cov` + `pytest-asyncio`. Coverage actual `app.pdfs`: 92%.

### Frontend

- **Angular 20.3 zoneless** (`provideZonelessChangeDetection`). Sin Zone.js.
- **TypeScript** estricto.
- **MSAL Angular v4** (Microsoft) + **Google Identity Services SDK** (Google).
- **RxJS** (mínimo) + Angular Signals.
- **Tailwind v4** (via `.postcssrc.json` — NO `postcss.config.js`).
- **FontAwesome** icons.
- **Karma + Jasmine** para unit tests. Test suite actual: 10 tests sobre `date-format`.
- **Playwright** (`@playwright/test`) para E2E. Solo Chromium en v0.1.0.

### Infra

- **Apple Container Runtime** (NO Docker) para Postgres + Azurite local.
- **Terraform** en `infra-base` (escrito, no aplicado).
- **Azure Container Apps** target prod (diferido).
- **CI**: no implementado en v0.1.0 (deuda).

### Configuración

- TOML con secciones (`[app]`, `[api]`, `[storage]`, `[blob]`, `[foundry]`, `[auth]`, etc.).
- Path overridable con `MILUCA_CONFIG_PATH`. Default: `config/local.toml`.
- `[auth].resolver` apunta al módulo Python que valida bearers. Plug-and-play (productivo vs test).

---

## 5. Decisiones cross-feature

Vivas en `/docs/adrs/`. Referenciadas vía `depends_on: [adr-NNN]` en specs.

| ADR | Título | Status | Impacto |
|---|---|---|---|
| **ADR-001** | RLS GUC namespace (`app.current_user_id`) | accepted | Toda tabla con RLS usa `current_setting('app.current_user_id', true)::uuid` en policies. Los repos setean la GUC vía `SET LOCAL` antes de cualquier query. |
| **ADR-002** | Testing strategy (TDD pyramid + BDD) | accepted | Funciones puras → TDD obligatorio con golden values. Integration → pytest + TestClient + Postgres real. E2E → Playwright (Chromium v0.1.0). Tests tibios rechazados. |
| **ADR-003** | Test resolver pluggable (security pattern) | proposed | Bypass de auth para Playwright vivido en archivo separado + 6 capas defense-in-depth. L1-L4 activas; L5-L6 deuda. |
| **ADR-004** | Observability and error handling | accepted | Taxonomía de errores (`AppError` + 6 subclases), política `except`, `event_code` canónico, helpers PII (`hash_user_id`/`redact_blob_path`), middleware `correlation_id`, severities, OTel reservado, SSE/HTTP error envelopes, health degradation rules. Implementado y released por `observability-and-error-handling@0.1.0` (2026-05-16). |

---

## 6. Backlog priorizado

### En curso o próximo

| Prioridad | Item | Notas |
|---|---|---|
| 1 | **Próximo feature TBD** | `analisis-pdf-bcp-visa@v0.1.0` released. Candidatos próximos: `analisis-pdf-bcp-visa@v0.2.0` (Normalizer/Pattern/Advisor/SSE) o nuevo banco (Interbank/BBVA Visa). |

### Diferido

| Item | Bloqueante / motivo |
|---|---|
| `framework-base` formal release | Pre-SDD-v2; cerrar tras `analisis-pdf-bcp-visa` cuando se valide que la API del framework no necesita más cambios. |
| `gestion-pdfs` migración a SDD v2 | Pre-SDD-v2 mid-flight. Crear `feature.yaml`, agregar columna `Versión` en tabla de decisiones. Bump `0.1.0 → 0.1.1`. |
| `infra-base` deploy real | Bloqueado por decisión local-first: no desplegar hasta cerrar Fase 1 completa. |
| `qa-e2e@v0.2.0` | CI gate (L5) · Docker multi-stage (L6) · cross-browser · mobile viewports · visual regression · specs para `analisis-pdf-bcp-visa`. |
| `auth-oauth@v0.2.0` | Server-side logout revoke (D11 — local-only en v0.1.x). Role no-owner Postgres + `FORCE ROW LEVEL SECURITY`. |
| `analisis-multimes` | Fase 2. Agregación, tendencias, confirmación de suscripciones. |
| `chat-financiero` | Fase 2. ChatAgent conversacional sobre análisis ya generados. |
| Multi-banco (Interbank, BBVA, Diners) | Fase 3. |

---

## 7. Pre-requisitos para colaborar

### Lectura obligatoria antes de empezar

1. `.github/copilot-instructions.md` — metodología SDD v2 completa.
2. ADRs activas en `/docs/adrs/`.
3. Última release relevante al feature en que vas a trabajar (mirar `feature.yaml` y CHANGELOG correspondiente).
4. Este CONTEXT.md.

### Setup local

```bash
# Containers (Apple Container Runtime, NO Docker)
container start postgres-18
container start miluca-azurite

# Azure CLI (DefaultAzureCredential usa AzureCliCredential en local)
az login

# Backend
cd backend
cp ../config/sample.toml ../config/local.toml   # primera vez
MILUCA_CONFIG_PATH=$PWD/../config/local.toml uv run alembic upgrade head
MILUCA_CONFIG_PATH=$PWD/../config/local.toml uv run uvicorn framework.api.server:app --host 127.0.0.1 --port 8000

# Frontend
cd frontend
npm install
npx ng serve --port 4200 --host 127.0.0.1

# Playwright (cuando aplique)
cd frontend
npx playwright install chromium
# Backend debe arrancar con MILUCA_CONFIG_PATH=config/playwright.toml
npm run e2e
```

### Skills del proyecto

Invocar cuando aplique (declarados en `.github/copilot-instructions.md §20`):

- **`grill-me`** — stress-test idea/diseño antes de spec.
- **`grill-with-docs`** — presionar spec antes de aprobar; usa este CONTEXT.md + ADRs como fuente.
- **`tdd`** — lógica determinística con golden values antes del código.

### Convenciones operativas

- **Idioma**: Español por default en docs, código y comentarios. Inglés OK para términos técnicos sin traducción estable.
- **Markdown**: extensión `.md` siempre. Frontmatter YAML obligatorio en spec/plan/tasks.
- **Naming**: features en `kebab-case`. ADRs en `ADR-NNN-titulo-kebab.md`. Migrations Alembic con prefijo numérico (`008_...`).
- **Branches**: una feature por branch. No mezclar features en un mismo PR.
- **Commits**: trailer `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>` cuando aplique.
- **Evidencias**: `FEATURES/<feature>/evidencias/` con logs, screenshots, sesiones grabadas o reportes.

### Patrones aprendidos (hallazgos clave)

- Angular `viewChild` signal nunca coincide en nombre con template ref local (`#fileInput` + `viewChild('fileInput')` rompe strict templates). Usar `fileInputRef` + método helper. **gestion-pdfs §2.6.1**.
- Tailwind v4 + Angular zoneless requiere `.postcssrc.json`, NO `postcss.config.js`. **gestion-pdfs §2.6.5 A**.
- `MsalBroadcastService` debe estar provisto en `app.config.ts` aunque no se inyecte directamente (lo usa `handleRedirectObservable` internamente). **gestion-pdfs §2.6.5 B**.
- Avatar Google: `referrerpolicy="no-referrer"` + handler `(error)` que oculta el broken image. NO agregar `crossorigin`. **gestion-pdfs §2.6.5 C**.
- `new Date("YYYY-MM-DD")` parsea como UTC y aplica TZ local al formatear; usar split de string + array `MONTHS_ES`. **gestion-pdfs §2.6.6 B**.
- `azure-storage-blob.aio` tiene wrappers SYNC (`get_container_client`, `get_blob_client`) y solo `upload_blob`/`delete_blob` son async. Mockear con `MagicMock` los wrappers + `AsyncMock` los métodos de I/O. **gestion-pdfs §2.6.3**.
- Cambios en `Routes.children` requieren full restart de `ng serve` + `rm -rf .angular dist`. HMR no actualiza routing. **gestion-pdfs §2.6.5 E**.

---

## 8. Cómo actualizar este documento

- **No requiere ceremonia SDD** (sin spec/plan/tasks).
- Editarlo cuando:
  - Una release cambia el panorama (nueva versión, nueva ADR, deprecación).
  - Aparece un término nuevo del dominio que se usa en >1 feature.
  - Un patrón aprendido en hallazgos operativos es relevante para futuros colaboradores.
- Mantener consistencia con `feature.yaml` de cada feature `released` y ADRs `accepted`/`proposed`.
- Si crece >500 líneas, evaluar split a `/docs/glossary.md` + `/docs/feature-map.md`.
