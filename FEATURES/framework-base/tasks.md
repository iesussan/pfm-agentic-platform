---
feature: framework-base
artifact: tasks
version: 0.1.0
status: draft
depends_on:
  - spec@0.1.0
  - plan@0.1.0
---

# Tasks — `framework-base@0.1.0`

> Lista accionable. Marcar progreso: `[ ]` pendiente, `[~]` en progreso, `[x]` hecho.

## Capa 0 — Skeleton

- [ ] **S1** — Crear `backend/pyproject.toml` con Python 3.13 y todas las deps pinneadas (§3.1 del plan).
- [ ] **S2** — Crear `backend/alembic.ini` y `backend/alembic/env.py`.
- [ ] **S3** — Crear `backend/src/.env.example` con las variables del §3.2 del plan.
- [ ] **S4** — Crear `backend/src/main.py` (entrypoint uvicorn).
- [ ] **S5** — Layout vacío de directorios `framework/`, `workflows/`, `tools/`, `tests/`.
- [ ] **S6** — `backend/.gitignore`, `backend/.dockerignore`, `Dockerfile` multi-stage.
- [ ] **S7** — `framework/config.py`: `Settings` BaseSettings frozen + `get_settings()` lru_cache fail-fast (port adaptado).
- [ ] **S8** — `framework/utils/logging.py`: structlog + OTel correlation (port).
- [ ] **S9** — `framework/loader.py`: `load_callable` + `validate_factory_signature` + `LoadError` (port).
- [ ] **S10** — `framework/contracts.py`: `WorkflowFactory` + `AuthResolver` Protocols runtime_checkable.
- [ ] **S11** — Smoke compatibilidad MAF 1.2.2: script que importa todas las APIs usadas y reporta diferencias contra 1.1.0 (aks-agent).

## Capa 1 — Bootstrap

- [ ] **B1** — `framework/core/bootstrap/base.py`: `BaseProvider` ABC + `HealthResult` dataclass.
- [ ] **B2** — `framework/core/bootstrap/registry.py`: `BootRegistry` + `ProviderStartupError`.
- [ ] **B3** — `framework/core/bootstrap/lifespan.py`: lifespan con `_registry` con `[]` provisional + safe defaults en `app.state`.
- [ ] **B4** — `framework/api/server.py`: `create_app()` factory + CORS + lifespan + `openapi_url`/`docs_url` solo en dev.
- [ ] **B5** — `framework/api/routers/health_router.py`: liveness/readiness/startup.
- [ ] **B6** — Smoke: `uv run python src/main.py` → `curl /health/liveness` retorna 200.

## Capa 2 — Storage abstraction

- [ ] **A1** — `framework/history_provider/adapters/storage_adapter.py`: interface `StorageAdapter[T, Criteria]` + `Page[T]`.
- [ ] **A2** — `framework/history_provider/adapters/file_storage_adapter.py`: JSONL adapter (port).
- [ ] **A3** — `framework/history_provider/models/checkpoint.py`: `Checkpoint` + `CheckpointCriteria` Pydantic.
- [ ] **A4** — `framework/history_provider/checkpoint_provider.py`: `CheckPointProvider(CheckpointStorage)` con encode/decode (port). **Revalidar API MAF 1.2.2**.
- [ ] **A5** — `framework/history_provider/registry.py`: `ProviderRegistry` + `build_providers` con solo `file` backend + `_ENTITY_MAP` solo con `checkpoint` por ahora + generic criteria helpers.
- [ ] **A6** — Tests: `test_checkpoint_provider.py` con FileStorageAdapter (save, load, list, update, delete, get_latest).

## Capa 3 — Postgres adapter + auto-migrate

- [ ] **P1** — `framework/history_provider/adapters/postgres_storage_adapter.py`: psycopg v3 sync (port) con `_validate_identifier` y `_jsonb_wrap`.
- [ ] **P2** — Agregar `postgres` builder a `_BACKEND_BUILDERS` en `registry.py`.
- [ ] **P3** — `alembic/versions/001_checkpoints.py`: tabla `checkpoints` (id, workflow_name, graph_signature_hash, previous_checkpoint_id, timestamp, iteration_count, version, data JSONB, created_at).
- [ ] **P4** — `framework/database/auto_migrate.py`: `ensure_database_exists` + `run_migrations` (port).
- [ ] **P5** — Hook auto-migrate en `lifespan.py` antes de `_registry.startup(app)`.
- [ ] **P6** — Test integración: con Postgres real local (docker-compose), `STORAGE_BACKEND=postgres` + `POSTGRES_DATABASE_AUTO_MIGRATE=true` → boot crea DB + aplica migration + CheckPointProvider funciona.

## Capa 4 — Providers Azure

- [ ] **AZ1** — `framework/core/bootstrap/providers/credential_provider.py`: DefaultAzureCredential async (port adaptado).
- [ ] **AZ2** — `framework/core/bootstrap/providers/storage_provider.py`: envuelve `build_providers(settings)` (port).
- [ ] **AZ3** — `framework/core/bootstrap/providers/foundry_provider.py`: `FoundryChatClient` con la credential del `CredentialProvider`. Verifica conectividad llamando un "ping" a `gpt-5.4-mini`.
- [ ] **AZ4** — `framework/core/bootstrap/providers/blob_provider.py`: `BlobServiceClient` async con MI; verifica acceso al container `pdfs`.
- [ ] **AZ5** — Registrar los 4 providers en `_registry` de `lifespan.py` en orden: Credential → Storage → Foundry → Blob.
- [ ] **AZ6** — Smoke contra recursos `dev` reales (post `infra-base@0.1.0` deployed): boot conecta a todos sin secrets en código.

## Capa 5 — Workflow scaffolding

- [ ] **W1** — `framework/workflow_factory.py`: `create_foundry_client(credential)` + `build_workflow_from_factory(factory, request, current_user, providers, foundry_client)`.
- [ ] **W2** — `framework/core/bootstrap/providers/workflow_provider.py`: lee `WORKFLOW_FACTORIES` JSON, valida cada factory con `validate_factory_signature`, monta `app.state.workflows: dict[str, Callable]`.
- [ ] **W3** — `workflows/echo/workflow.py`: Workflow trivial con `WorkflowBuilder` 1.2.2 que solo emite el input como output. **Revalidar API**.
- [ ] **W4** — `workflows/echo/prompts/echo.md` (placeholder, no se usa porque echo no tiene LLM).
- [ ] **W5** — Registrar `WorkflowProvider` en `_registry` de `lifespan.py` (último).

## Capa 6 — API extensible y SSE

- [ ] **API1** — `framework/api/auth.py`: `CurrentUser` dataclass + `resolve_dev_user` placeholder (retorna user mock con id estable, gateado a `APP_ENVIRONMENT in {dev, stg}`).
- [ ] **API2** — `framework/api/dependencies.py`: `_require`, `get_providers`, `get_credential`, `get_foundry_client`, `get_blob_client`, `get_workflow(name)`, `resolve_current_user` (carga `AUTH_RESOLVER` con `@lru_cache(1)`), type aliases.
- [ ] **API3** — `framework/api/schemas.py`: Pydantic CreateMessageRequest + `simplify_content` + accumulate_usage + make_stream_end (port + nuevos event types `workflow_*`).
- [ ] **API4** — `framework/widget_registry.py`: `WidgetRegistry.from_file` + `resolve` (port).
- [ ] **API5** — `result_widgets.json` mínimo (vacío salvo schema).
- [ ] **API6** — `framework/api/routers/workflows_router.py`: `GET /workflows` (lista keys), `POST /workflows/{name}` con SSE StreamingResponse (headers `X-Accel-Buffering: no` etc.) y background task pattern (set + done_callback).
- [ ] **API7** — Wire `workflows_router` en `server.py`.
- [ ] **API8** — Smoke: `POST /workflows/echo` con body → SSE válido con `data: {...}` y `data: {"type":"stream_end"}`.

## Capa 7 — Providers desactivados pero portados

- [ ] **D1** — `framework/history_provider/models/session.py` + `conversation_message.py` + `user_preferences.py`.
- [ ] **D2** — `framework/history_provider/session_provider.py` (port literal).
- [ ] **D3** — `framework/history_provider/conversation_provider.py` (port literal). **Revalidar API MAF 1.2.2 `HistoryProvider`**.
- [ ] **D4** — `framework/history_provider/context_provider.py` (port literal). **Revalidar API MAF 1.2.2 `ContextProvider`**.
- [ ] **D5** — `framework/history_provider/compaction_provider.py` (port literal con orphan sanitization). **Revalidar API MAF 1.2.2 `CompactionProvider`**.
- [ ] **D6** — Agregar las entidades a `_ENTITY_MAP` en `registry.py` y a `build_providers` con `if "X" in enabled`.
- [ ] **D7** — `alembic/versions/002_phase2_tables.py`: tablas `sessions`, `messages`, `preferences` (DESACTIVADAS pero schema listo).
- [ ] **D8** — Tests unitarios de los 4 providers con FileStorageAdapter (status: skip-if-disabled hasta Fase 2).

## Capa 8 — Documentación y CI

- [ ] **DOC1** — `backend/README.md`: descripción + quickstart (`uv sync`, `.env`, `uv run python src/main.py`).
- [ ] **DOC2** — `backend/GETTING_STARTED.md`: port adaptado de aks-agent, "Cómo agregar un workflow nuevo en 6 pasos".
- [ ] **DOC3** — `backend/ARCHITECTURE.md`: diagrama Mermaid del lifespan + provider tree + dependencias.
- [ ] **CI1** — `.github/workflows/backend-ci.yml`: setup-python 3.13 + uv sync + ruff + pytest --cov.
- [ ] **CI2** — `.github/workflows/backend-deploy.yml`: build Docker + push ACR + deploy Container App revision (manual approve para prod).
- [ ] **CI3** — `Dockerfile` multi-stage (builder uv + runner python:3.13-slim).
- [ ] **CI4** — `.dockerignore` + `.gitignore` específicos del backend.

## Validación final

- [ ] **V1** — Boot limpio dev: logs sin errores; `app.state.health` con todos providers `ok=true`.
- [ ] **V2** — `GET /health/liveness` 200.
- [ ] **V3** — `GET /health/readiness` 200 con `providers.ok=true`.
- [ ] **V4** — `GET /health/startup` JSON detallado con `latency_ms` por provider.
- [ ] **V5** — `GET /workflows` retorna `["echo"]`.
- [ ] **V6** — `POST /workflows/echo` retorna SSE válido + termina con `stream_end`.
- [ ] **V7** — Auto-migrate en DB limpia: tablas creadas.
- [ ] **V8** — `pytest --cov=framework --cov-fail-under=80` pasa.
- [ ] **V9** — `ruff check .` 0 errores.
- [ ] **V10** — Deploy a Container App `dev` corre y los smoke V2-V6 pasan contra la URL pública.
- [ ] **V11** — App Insights: una request a `POST /workflows/echo` aparece como trace con OTel attributes y los logs están correlacionados por `trace_id`.

## Cierre de versión

- [ ] **C1** — Marcar `spec.md`, `plan.md`, `tasks.md` como `status: implemented`.
- [ ] **C2** — Snapshot a `FEATURES/framework-base/versions/v0.1.0/`.
- [ ] **C3** — Entrada `[0.1.0]` en `CHANGELOG.md` con: providers activados, providers diferidos, dependencias pinneadas, breaking-from-aks-agent (si las hubo en port).
- [ ] **C4** — Tag git `framework-base/v0.1.0`.

## Definition of Done

`framework-base@0.1.0` se cierra cuando:
1. Todos los items S*, B*, A*, P*, AZ*, W*, API*, D*, DOC*, CI*, V*, C* del backend en `[x]`.
2. Todos los items F*, FAUTH*, FWG*, FSSE*, FCOM*, FLAY*, FCI*, FV*, FC* del frontend en `[x]`.
3. Los 10 criterios del spec §6 (backend) + 15 criterios §B.6 (frontend) verificados.
4. PR mergeado y desplegado a `dev` (Container App + Static Web App).
5. Coverage ≥80% en `backend/framework/` y `frontend/src/app/{services,components/widget-core}/`.

---

# Tasks Frontend

## Capa 9 — Skeleton Angular

- [ ] **F1** — Crear `frontend/package.json` con Angular 21 y todas las deps pinneadas (§B.3.1 plan).
- [ ] **F2** — `frontend/angular.json` con builds dev/prod + budgets (500kB/1MB) + `inlineStyleLanguage: 'css'` + i18n config placeholder + `@angular/localize/init` polyfill.
- [ ] **F3** — `frontend/staticwebapp.config.json` con SPA fallback + `cache-control: no-cache` + 404→200 + mimeTypes.
- [ ] **F4** — `frontend/tsconfig.json`, `tsconfig.app.json`, `tsconfig.spec.json`, `.postcssrc.json`, `.gitignore`, `.editorconfig`.
- [ ] **F5** — `src/main.ts` con `bootstrapApplication(App, appConfig)`.
- [ ] **F6** — `src/index.html` con favicon, meta viewport mobile-first, `app-root`.
- [ ] **F7** — `src/styles.css` con Tailwind imports + typography plugin + custom utility classes.
- [ ] **F8** — `src/environments/environment.ts` y `environment.prod.ts` (apiUrl, google.{clientId,redirectUri,scopes}, msal.{clientId,authority,redirectUri,postLogoutRedirectUri}).
- [ ] **F9** — Smoke: `npm install && npm start` arranca app vacía en `:4200`.

## Capa 10 — App bootstrap + auth scaffold (frontend)

- [ ] **FAUTH1** — `app/app.config.ts` con MSAL factories (`MSALInstanceFactory`, `MSALGuardConfigFactory`, `MSALInterceptorConfigFactory`) + `provideZonelessChangeDetection` + `provideRouter(routes, withInMemoryScrolling)` + `provideMarkdown` + `provideHttpClient(withInterceptors([authInterceptor]), withInterceptorsFromDi())` + MSAL providers + `provideAppInitializer(() => authService.initialize())`.
- [ ] **FAUTH2** — `app/app.ts` con loading gate `@if (!authService.isInitialized()) <app-loading> @else <router-outlet>`.
- [ ] **FAUTH3** — `app/app.routes.ts` con `/login`, `/app` (canActivate authGuard, lazy children), `/widgets`, fallback a `/app`.
- [ ] **FAUTH4** — `app/services/auth.service.ts`: `UserAccount` con `provider: 'google' | 'microsoft'`; signals + computed; `initialize()` maneja redirects de ambos providers; `loginGoogle()` con PKCE manual (`crypto.subtle.digest`); `loginMicrosoft()` MSAL; `getToken$()` intercambia con backend; `fetchUserPhoto()` para ambos; `registerCache(cache)`; `logout()`.
- [ ] **FAUTH5** — `app/services/auth.interceptor.ts` `HttpInterceptorFn` con check `req.url.startsWith(environment.apiUrl)`.
- [ ] **FAUTH6** — `app/guards/auth.guard.ts` `CanActivateFn` con check `authService.isAuthenticated()`.
- [ ] **FAUTH7** — `app/components/login-component/`: botones "Continuar con Google" y "Continuar con Outlook"; estados loading + error con signals; logo plataforma.
- [ ] **FAUTH8** — `app/services/session-cache.service.ts`: SessionCacheService<T> genérica con localStorage + maxEntries.
- [ ] **FAUTH9** — `app/services/application-event-registry.service.ts`: pub/sub con Subject + on(type) filter+map.
- [ ] **FAUTH10** — Smoke: configurar app registration Outlook en dev → click login → redirect → app home accessible. (Google: similar con cliente Google.)

## Capa 11 — Widget System (frontend)

- [ ] **FWG1** — `app/components/widget-core/widget.model.ts` (`WidgetData` interface vacía, `WidgetConfig<T>`, `WidgetAction`).
- [ ] **FWG2** — `app/components/widget-core/widget-registry.ts` `@Injectable({providedIn:'root'})` con Map + register/resolve/has/keys.
- [ ] **FWG3** — `app/components/widget-core/base-widget.ts` abstract con `config = input.required<WidgetConfig<T>>()`, `expanded = input(false)`, `widgetAction = output<WidgetAction>()`, helper `onWidgetAction`.
- [ ] **FWG4** — `app/components/widget-core/widget-factory.ts` con `create(toolType, resultJson, container)`.
- [ ] **FWG5** — `app/components/widget-core/widget-outlet.ts` con `effect()` + `viewChild('anchor')` + cleanup en `destroyRef.onDestroy`.
- [ ] **FWG6** — `app/components/widget-core/widget-expand-modal.ts` con backdrop blur Tailwind + close on backdrop/ESC.
- [ ] **FWG7** — `app/components/widget-core/index.ts` re-exports.
- [ ] **FWG8** — `app/widgets/provide-widgets.ts` con `provideAppInitializer` array vacío (placeholder).
- [ ] **FWG9** — `app/widgets/widget-showcase/widget-showcase.ts` page que itera `widgetRegistry.keys()` y renderea con datos mock (mock vacío en framework-base).
- [ ] **FWG10** — Smoke: registrar un widget mock simple (e.g. `<test-card>`) en `provide-widgets.ts`, navegar a `/widgets`, verificar render.

## Capa 12 — SSE consumer + componentes comunes

- [ ] **FSSE1** — `app/services/sse-stream.service.ts`: helper `streamPost<T>(url, body, token?)`. Retorna `Observable<T>`. fetch + ReadableStream + TextDecoder + buffer line parsing + AbortController teardown.
- [ ] **FSSE2** — `app/services/model/api.model.ts`: discriminated union `SseEvent` con eventos miluca (`text`, `reasoning`, `tool_call`, `tool_result`, `error`, `stream_end`, `workflow_started`, `workflow_node_started`, `workflow_node_completed`, `workflow_completed`).
- [ ] **FCOM1** — `app/components/common/app-loading-component/`: spinner Tailwind centrado con animación.
- [ ] **FCOM2** — `app/components/common/app-error-card-component/`: card con icono FA + título + mensaje + acción opcional.
- [ ] **FCOM3** — `app/components/common/app-info-card-component/`: card neutral con `<ng-content>`.
- [ ] **FCOM4** — `app/components/common/app-footer-component/`: footer con copy + links opcionales.
- [ ] **FCOM5** — `app/components/common/platform-logo/`: SVG configurable con `sizeClass` input.
- [ ] **FCOM6** — `app/components/common/user-profile-component/`: avatar con foto/iniciales + dropdown con logout.
- [ ] **FCOM7** — `app/components/common/nav-toolbar-component/`: toolbar superior con `<ng-content selector="[toolbarStart]">` + UserProfile + PlatformLogo.
- [ ] **FCOM8** — `app/components/common/onboarding-overlay/onboarding-overlay.ts`: render del tour activo (modal o highlight con tooltip).
- [ ] **FCOM9** — `app/services/onboarding.service.ts`: signals `currentTour`, `currentStepIndex`, computed `active`/`step`/`stepIndex`/`totalSteps`; `startTour`, `forceStartTour`, `next`, `skip`, `isTourCompleted`, `resetTour`. Persistencia localStorage por tourId.
- [ ] **FCOM10** — Smoke: `<app-loading>`, `<app-error-card>`, `<nav-toolbar>` se ven correctos a 375px y 1280px.

## Capa 13 — Layout responsivo + home + showcase

- [ ] **FLAY1** — `app/components/home-component/`: landing post-login con CTA hacia features (placeholders en framework-base).
- [ ] **FLAY2** — Layout responsivo en `app/app.ts` o componente `<app-shell>`: sidebar colapsable con `drawerOpen = signal(matchMedia('(min-width: 768px)').matches)`; `MediaQueryList.addEventListener('change')` + cleanup en `destroyRef.onDestroy`. Drawer absoluto en mobile, fixed en `md:relative`.
- [ ] **FLAY3** — Wire `OnboardingOverlayComponent` en layout shell.

## Capa 14 — CI/Deploy frontend

- [ ] **FCI1** — `.github/workflows/frontend-ci.yml`: setup-node 20 + npm ci + lint (opcional) + npm run build + npm test --code-coverage.
- [ ] **FCI2** — `.github/workflows/frontend-deploy.yml`: trigger en push main paths frontend/** → build prod → Azure Static Web Apps action deploy con secret `AZURE_STATIC_WEB_APPS_API_TOKEN`.
- [ ] **FCI3** — Configurar custom domain `miluca.pe` y `www.miluca.pe` apuntando a la SWA dev (validación pendiente hasta DNS configurado).
- [ ] **FCI4** — `frontend/Dockerfile` opcional (no necesario si SWA, dejamos sin).

## Validación final frontend

- [ ] **FV1** — `npm install` sin errores.
- [ ] **FV2** — `npm start` arranca dev server.
- [ ] **FV3** — `npm run build` produce `dist/` con bundle <500KB warning.
- [ ] **FV4** — `npm run swa` levanta preview en `:4280`.
- [ ] **FV5** — Login Outlook E2E: click → redirect → callback → `/app`.
- [ ] **FV6** — Login Google E2E (manual con dev account).
- [ ] **FV7** — Logout limpia SessionCache entries.
- [ ] **FV8** — `<widget-outlet>` con widget mock renderea.
- [ ] **FV9** — `<widget-expand-modal>` open/close sin leaks.
- [ ] **FV10** — `SseStreamService.streamPost` consume `POST /workflows/echo` del backend dev.
- [ ] **FV11** — Sidebar colapsa/expande en mobile (375px).
- [ ] **FV12** — `OnboardingService.forceStartTour` muestra overlay y completa.
- [ ] **FV13** — `npm run build` no excede budgets.
- [ ] **FV14** — `npm test -- --code-coverage` ≥80%.
- [ ] **FV15** — Deploy a SWA `dev` accesible públicamente.

## Cierre de versión (combinado)

- [ ] **FC1** — Marcar spec/plan/tasks como `status: implemented`.
- [ ] **FC2** — Snapshot a `FEATURES/framework-base/versions/v0.1.0/` con ambos artefactos (backend + frontend).
- [ ] **FC3** — Entrada `[0.1.0]` en `CHANGELOG.md` cubriendo backend + frontend.
- [ ] **FC4** — Tag git `framework-base/v0.1.0`.

## Definition of Done (combinado)

`framework-base@0.1.0` se cierra cuando:
1. Todos los items backend (S*, B*, A*, P*, AZ*, W*, API*, D*, DOC*, CI*, V*, C*) en `[x]`.
2. Todos los items frontend (F*, FAUTH*, FWG*, FSSE*, FCOM*, FLAY*, FCI*, FV*, FC*) en `[x]`.
3. Los 10 criterios del spec §6 (backend) + 15 criterios §B.6 (frontend) verificados.
4. PR mergeado y deploy a `dev` (Container App + Static Web App) accesibles.
5. Coverage ≥80% en backend `framework/` y frontend `services/`+`components/widget-core/`.
