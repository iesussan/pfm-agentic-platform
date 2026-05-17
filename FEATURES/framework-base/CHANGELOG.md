# Changelog — `framework-base`

Todos los cambios notables siguen [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Semantic Versioning](https://semver.org/lang/es/).

## [Unreleased]

## [0.1.1] — DRAFT (PATCH)

### Added
- `backend/scripts/generate_openapi.py` — script standalone que serializa `app.openapi()` a `backend/openapi.{yaml,json}` versionables.
- Dependencias dev: `pyyaml>=6.0`, `openapi-spec-validator>=0.8.5` (incluye `OpenAPIV32SpecValidator`).
- Baseline `backend/openapi.yaml` + `backend/openapi.json` con 5 paths (`/health/{liveness,readiness,startup}`, `/workflows`, `/workflows/{name}`).

### Changed
- `framework/api/server.py`: override de `app.openapi` con función `custom_openapi()` que llama `get_openapi(openapi_version="3.2.0", …)` siguiendo el patrón oficial FastAPI. Antes el spec emitía `3.1.0` por default; ahora emite `3.2.0` (release 2025-09-19).
- Schema enriquecido: `info.summary`, `info.contact`, `info.license`.

### Validated
- `uv run openapi-spec-validator backend/openapi.yaml` → OK con `OpenAPIV32SpecValidator`.
- 26/26 unit tests siguen pasando.
- `/health/readiness` HTTP 200 con 5/5 providers green tras el cambio.

## [0.1.0] — DRAFT

### Added — Esqueleto FastAPI extensible portado de `examples/aks-agent`
- Application Factory + Lifespan + BootRegistry orchestrator (BaseProvider ABC).
- Providers Azure activos: Credential (Managed Identity), Storage (history_provider registry), Foundry (gpt-5.4 + gpt-5.4-mini), Blob privado.
- Storage abstraction: `StorageAdapter[T, Criteria]` con implementaciones FileStorageAdapter (CI) y PostgresStorageAdapter (psycopg v3 sync envuelto en `asyncio.to_thread`).
- ProviderRegistry con `_ENTITY_MAP` declarativo y `_BACKEND_BUILDERS` switchable; generic criteria helpers vía reflexión.
- CheckPointProvider activo (extiende `agent_framework.CheckpointStorage` 1.2.2) — clave para resumir Workflows tras fallo.
- Auth scaffold: `CurrentUser` dataclass + resolver pattern con `AUTH_RESOLVER` env var; placeholder `resolve_dev_user` para entornos no-prod.
- Loader dinámico de callables (`module:function` strings) + `validate_factory_signature`.
- Settings con pydantic-settings frozen + lru_cache + fail-fast.
- Health Check k8s-style: `/health/{liveness,readiness,startup}`.
- WidgetRegistry desde JSON externo (`result_widgets.json`).
- Auto-migrate Alembic en lifespan (con flag `POSTGRES_DATABASE_AUTO_MIGRATE`).
- Structured logging con OTel `trace_id`/`span_id` correlation auto.
- SSE helpers: `simplify_content`, `make_stream_end`, headers anti-buffer (`X-Accel-Buffering: no`), background task pattern.
- `WorkflowProvider` carga workflows dinámicamente desde `WORKFLOW_FACTORIES` map.
- Workflow dummy `echo` para validar plumbing E2E.
- Endpoint `POST /workflows/{name}` con SSE.
- `Annotated[T, Depends(...)]` type aliases para signatures limpias.
- `_require()` helper retorna 503 con detail vs `NoneType` cryptic.

### Added — Diferido (incluido pero desactivado por flag, listo para Fase 2)
- `ConversationProvider`, `ContextProvider`, `SessionProvider`, `CompactionProvider` (con orphan sanitization).
- Tablas Postgres `sessions`, `messages`, `preferences` (migración 002 lista, no usada).

### Decisions
- Python 3.13 con GIL (no free-threaded).
- `agent-framework==1.2.2` pinneado.
- `psycopg[binary] v3 sync` + `asyncio.to_thread` (consistente con aks-agent).
- `sqlalchemy 2.0` solo para Alembic, NO ORM en runtime.
- `WORKFLOW_FACTORIES` (map) desde día 1, no `WORKFLOW_FACTORY` singular.
- `user_id` UUID como identificador estable, NO `user_email`.
- `workflows/` y `tools/` vs `assistants/` y `agent_tools/` de aks-agent.

### Decisions — Local-first (post-pivot)
- **Estrategia local-first**: stack completo se valida en Apple Container Runtime + servicios remotos existentes ANTES de `terraform apply`.
- **Postgres local**: contenedor `postgres:latest` o similar en Apple Container Runtime; script `infra/scripts/local-up.sh` crea user `miluca` + db `miluca` + extensiones (`pg_trgm`, `citext`, `pgcrypto`) sin tocar otras DBs.
- **Blob**: emulador **Azurite** en Apple Container Runtime, conexión via `connection_string` conocido del emulador. `auth_mode = "connection_string"` en local; `"managed_identity"` en prod.
- **Foundry/OpenAI**: recurso remoto existente (sin TF), acceso via `DefaultAzureCredential` → `AzureCliCredential` con `az login` activo.
- **Configuración**: `config/sample.toml` en repo, `config/local.toml` gitignored. Override granular vía `MILUCA_<SECCION>__<KEY>` env vars.
- **Sin API keys** Foundry en código ni config (siempre passwordless).
- **Apple Container Runtime nativo** (NO Docker): scripts `local-up.sh` / `local-down.sh` orquestan los servicios.

### Implementation status (v0.1.0 — partial validation)
- ✅ Capa 0 (skeleton): `pyproject.toml` Python 3.13, `main.py` uvicorn, `framework/{config,contracts,loader,utils/logging}.py`.
- ✅ Capa 1 (bootstrap): `BaseProvider` ABC + `BootRegistry` + `lifespan` + `health_router`.
- ✅ Capa 2 (storage abstraction): `StorageAdapter` interface + `FileStorageAdapter` + `Page[T]` + `Checkpoint` model + `CheckPointProvider` (extiende `agent_framework.CheckpointStorage`).
- ✅ Capa 3 (postgres + auto-migrate): `PostgresStorageAdapter` (psycopg v3 sync) + alembic migrations `001_checkpoints.py` y `002_phase2_tables.py` + `auto_migrate.py` + `StorageProvider`. Validado contra Postgres real con `alembic_version=002`.
- ✅ Capa 4 (Azure providers): `CredentialProvider` (DefaultAzureCredential), `FoundryProvider` (FoundryChatClient con MI), `BlobProvider` (auth_mode connection_string + managed_identity con timeout 3s).
- ✅ Capa 5 (workflow scaffolding): `WorkflowProvider` carga factories desde `[workflows.factories]`, valida signatures, monta `app.state.workflows`. `workflows/echo` factory funcional.
- ✅ Capa 6 (API + SSE): `dependencies.py` (`_require`, `CurrentUserDep`, `WidgetRegistryDep`), `auth.py` (`resolve_dev_user` placeholder), `widget_registry.py`, `workflows_router.py` con SSE `StreamingResponse` + headers anti-buffer.
- ✅ Tests unitarios: 26 tests passed (config, loader, file_storage_adapter, widget_registry).
- ⏸️ Capa 7 (deferred providers Fase 2): `ConversationProvider`, `ContextProvider`, `SessionProvider`, `CompactionProvider` — schema-ready (migration 002), portado pendiente para `chat-financiero`.
- ⏸️ Capa 8 (CI/Docker prod): GitHub Actions `backend-ci.yml` + `backend-deploy.yml` + `Dockerfile` multi-stage — pendiente, llega cuando se cierre el local validation completo.

### Smoke E2E validado
- `GET /health/{liveness, readiness, startup}` ✅
- `GET /workflows` ✅ retorna `["echo"]`
- `POST /workflows/echo` ✅ SSE con 5 eventos: `workflow_started`, `workflow_node_started`, `workflow_node_completed`, `workflow_completed`, `stream_end`
- `CheckPointProvider` round-trip contra Postgres real (save / find_by_id / find_all / delete) ✅
- 26/26 unit tests passed
- **5/5 providers green** (`/health/readiness` HTTP 200, status `"ready"`) con Foundry endpoint real configurado.
- **Foundry ping pong real** ✅: `gpt-5.4-mini` respondió `"pong"` vía `DefaultAzureCredential` → `AzureCliCredential` con `az login` activo. Sin API keys. Endpoint `aif-iqyjr6lqgxpea.services.ai.azure.com/api/projects/proj-iqyjr6lqgxpea`.

### Out of scope (Fase 2 o más)
- `MCPProvider` (no hay servers MCP en Fase 1).
- ChatAgent autónomo / streaming bidireccional.
- `SkillsProvider` por usuario.
- **`cosmos` y `redis` adapters**: NO incluidos en v0.1.0. Quedan como extensión futura en `_BACKEND_BUILDERS` cuando algún feature los necesite.

### Added — Frontend Angular 21 (Parte B, portado de `examples/web-ui/`)
- App bootstrap: `bootstrapApplication(App, appConfig)` con `provideZonelessChangeDetection`, `provideRouter` con `withInMemoryScrolling`, `provideMarkdown`, `provideWidgets`, `provideHttpClient(withInterceptors([authInterceptor]))`, MSAL providers + factories, `provideAppInitializer(() => authService.initialize())`.
- Loading gate en App component hasta `auth.isInitialized()`.
- Auth scaffold unificado: `AuthService` con signals (`userState`, `msalInitialized`, `isAuthenticated` computed), `UserAccount` interface con `provider: 'google' | 'microsoft'`, `loginGoogle()` (PKCE manual con `crypto.subtle`), `loginMicrosoft()` MSAL, `getToken$()`, `fetchUserPhoto()`, `registerCache(cache)`, `logout()`.
- Auth funcional: `authGuard: CanActivateFn`, `authInterceptor: HttpInterceptorFn` (filtra por URL prefix).
- Widget System (Generative UI): `WidgetRegistry` Map<string, Type<BaseWidget>>, `BaseWidget<T>` abstract con `config`/`expanded`/`widgetAction`, `WidgetFactory.create()`, `WidgetOutletComponent` con `effect()` + `viewChild('anchor')`, `WidgetExpandModalComponent` full-screen.
- `provideWidgets()` con `provideAppInitializer` para registro al boot.
- Widget Showcase page `/widgets` para QA visual.
- SSE consumer manual en `SseStreamService`: `fetch()` + `ReadableStream` + `TextDecoder` + `AbortController` teardown.
- `SseEvent` discriminated union tipada.
- `SessionCacheService<T>` localStorage backed con `maxEntries` y `clear()` (registrado en AuthService para limpiar en logout).
- `ApplicationEventRegistry` pub/sub con `Subject<ApplicationEvent>`.
- `OnboardingService` con signals + `OnboardingOverlay` + `data-onboarding="X"` selectors declarativos.
- Layout responsivo con sidebar colapsable: `drawerOpen = signal(matchMedia.matches)` + `MediaQueryList.addEventListener('change')` + cleanup en `destroyRef.onDestroy`.
- Componentes comunes: `<app-loading>`, `<app-error-card>`, `<app-info-card>`, `<app-footer>`, `<nav-toolbar>` con slot `[toolbarStart]`, `<platform-logo>`, `<user-profile>`, `<onboarding-overlay>`.
- `<login-component>` con botones "Continuar con Google" y "Continuar con Outlook".
- `staticwebapp.config.json` con SPA fallback + `cache-control: no-cache` + `responseOverrides 404→200`.
- Bundle budgets: 500kB warning / 1MB error initial; 4kB/8kB anyComponentStyle.

### Decisions (frontend)
- Angular 21 standalone (sin NgModules) en zoneless mode.
- Tailwind CSS v4 (CSS-first config, sin `tailwind.config.js`).
- `@azure/msal-angular@^4` para Outlook.
- Google OAuth web flow sin SDK (redirect manual + PKCE).
- `inject()` function, `input()`/`output()` functions, `OnPush` en TODOS los componentes.
- `@if`/`@for`/`@switch` (no structural directives legacy), `class`/`style` bindings (no `ngClass`/`ngStyle`).
- Strict TypeScript (`any` prohibido, usar `unknown`).
- `ngx-markdown@21` (zoneless-compatible) + `marked@16` + `prismjs@1.30` para narrativa.

### Out of scope frontend (Fase 2 o más)
- i18n con `@angular/localize` (placeholder en `angular.json`, no activo).
- `assistantMessage` action handling para chat conversacional.
- `accounts.service.ts` token-based fallback (descartado, vamos solo OAuth).
- E2E tests (Playwright/Cypress) — Fase 2.
- Service Worker / `@angular/pwa` activo (PWA-ready estructura, activación opcional posterior).

### References (frontend)
- Proyecto referencia: `examples/web-ui/` (Angular 20.3.16 standalone zoneless).
- web-ui `.github/copilot-instructions.md` (TypeScript/Angular best practices — adoptado textual).
- Plan maestro de sesión §11 (lista exhaustiva de 60 patrones frontend).

[Unreleased]: ../../compare/framework-base/v0.1.1...HEAD
[0.1.1]: ../../tree/framework-base/v0.1.1
[0.1.0]: ../../tree/framework-base/v0.1.0
