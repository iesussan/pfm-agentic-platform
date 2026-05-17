---
feature: framework-base
artifact: spec
version: 0.1.0
status: draft
depends_on:
  - infra-base@>=0.1.0
---

# Spec — `framework-base@0.1.0`

## 1. Objetivo

Construir el **esqueleto compartido del backend miluca** (Python 3.13 + FastAPI + Microsoft Agent Framework 1.2.2) sobre el que todos los demás features de negocio agregarán routers, workflows y endpoints.

Es **infraestructura de código**, no Terraform. Mientras `infra-base` provisiona los recursos Azure, `framework-base` provee el código backend que corre en Container Apps.

## 1.bis Estrategia de desarrollo: **local-first**

`framework-base` se desarrolla y valida **end-to-end localmente** ANTES de cualquier deploy a Azure. La infraestructura `infra-base` queda escrita y validada (`terraform validate ✓`) pero **NO se ejecuta** hasta que el stack completo (todos los features de Fase 1) corre estable en local.

**Stack local**:
- **Postgres**: contenedor en **Apple Container Runtime** (no Docker) — usa tu instancia `postgres-18` o similar; el script `infra/scripts/local-up.sh` crea user `miluca` + db `miluca` con extensiones `pg_trgm`, `citext`, `pgcrypto` (sin tocar otras DBs existentes como `openley`).
- **Azure Blob Storage**: emulador **Azurite** vía Apple Container Runtime (`mcr.microsoft.com/azure-storage/azurite`) en `localhost:10000`, container `pdfs` privado, conexión via `connection_string` con la clave conocida del emulador.
- **Azure AI Foundry / Azure OpenAI**: **recurso remoto existente del usuario**, accedido via `DefaultAzureCredential` que en local resuelve a `AzureCliCredential` (sesión `az login` activa). En Container Apps prod resolverá a `ManagedIdentityCredential`. **Sin API keys** en código ni config.

**Costo en local**: solo el uso del LLM en evaluaciones manuales (~USD 1-5 al mes en desarrollo), todo lo demás gratis (contenedores locales).

**Servicios manejados por**: `infra/scripts/local-up.sh` (start) y `infra/scripts/local-down.sh` (stop). NO se usa `docker compose` — el proyecto adopta Apple Container Runtime nativo.

**Archivo de configuración**: `config/local.toml` (copiado de `config/sample.toml`), gitignored. Path overridable con `MILUCA_CONFIG_PATH`.

## 2. Capacidad de negocio que entrega

> *"miluca tiene un backend Python 3.13 desplegado en Azure Container Apps con un esqueleto FastAPI extensible: lifespan con bootstrap registry, provider abstractions para credenciales/storage/Foundry/Blob, storage adapters intercambiables (file para tests, postgres para prod), checkpoint storage para Workflows MAF, WidgetRegistry para mapear resultados a componentes UI, health checks k8s-style, structured logging con OTel, settings fail-fast, y un loader dinámico que permite a cada feature de negocio registrar sus workflows y resolvers de auth sin tocar el framework."*

Es habilitante. Su éxito se mide porque los features 3-5 pueden construirse sin reinventar la fundación.

## 3. Inspiración y reuso

Los patrones provienen de un análisis exhaustivo de `examples/aks-agent` (proyecto de referencia con `agent-framework==1.1.0`). Ver §10 del plan maestro de la sesión y §13 de este spec para la lista de 25 patrones identificados.

**Cambio de versión clave**: aks-agent usa `agent-framework==1.1.0`; miluca usa `1.2.2`. Las APIs de `CheckpointStorage`, `HistoryProvider`, `ContextProvider`, `WorkflowBuilder`, `FoundryChatClient` deben revalidarse al portar.

## 4. Alcance

### 4.1 Estructura de directorios

```
backend/
├── pyproject.toml              # Python 3.13, deps pinneadas
├── alembic.ini
├── alembic/
│   └── versions/               # Migrations (cada feature aporta las suyas)
├── src/
│   ├── main.py                 # uvicorn entry: from framework.api.server import app
│   ├── .env.example
│   ├── result_widgets.json     # mapping JSON tool/node-result → widget Angular
│   ├── framework/              # ← Todo el código de framework-base
│   │   ├── api/
│   │   │   ├── server.py       # create_app() factory
│   │   │   ├── auth.py         # CurrentUser dataclass + resolver pattern
│   │   │   ├── dependencies.py # _require, get_*, type aliases
│   │   │   ├── schemas.py      # Pydantic + SSE event simplification
│   │   │   └── routers/
│   │   │       └── health_router.py
│   │   ├── core/
│   │   │   └── bootstrap/
│   │   │       ├── lifespan.py
│   │   │       ├── registry.py # BootRegistry + ProviderStartupError
│   │   │       ├── base.py     # BaseProvider ABC + HealthResult
│   │   │       └── providers/
│   │   │           ├── credential_provider.py
│   │   │           ├── storage_provider.py
│   │   │           ├── workflow_provider.py
│   │   │           ├── foundry_provider.py
│   │   │           └── blob_provider.py
│   │   ├── history_provider/
│   │   │   ├── adapters/
│   │   │   │   ├── storage_adapter.py
│   │   │   │   ├── file_storage_adapter.py
│   │   │   │   └── postgres_storage_adapter.py
│   │   │   ├── checkpoint_provider.py     # ACTIVO Fase 1
│   │   │   ├── conversation_provider.py   # incluido pero DESACTIVADO
│   │   │   ├── context_provider.py        # incluido pero DESACTIVADO
│   │   │   ├── compaction_provider.py     # incluido pero DESACTIVADO
│   │   │   ├── session_provider.py        # incluido pero DESACTIVADO
│   │   │   ├── registry.py
│   │   │   └── models/
│   │   │       ├── checkpoint.py
│   │   │       ├── session.py
│   │   │       ├── conversation_message.py
│   │   │       └── user_preferences.py
│   │   ├── database/
│   │   │   └── auto_migrate.py
│   │   ├── widget_registry.py
│   │   ├── workflow_factory.py # análogo a agent_factory de aks-agent
│   │   ├── loader.py           # load_callable + validate_factory_signature
│   │   ├── contracts.py        # WorkflowFactory + AuthResolver Protocols
│   │   ├── config.py           # Settings (pydantic-settings frozen)
│   │   └── utils/
│   │       └── logging.py      # structlog + OTel correlation
│   └── workflows/
│       └── echo/               # workflow dummy de validación
│           ├── workflow.py     # Workflow trivial: input → output
│           └── prompts/
│               └── echo.md
└── tests/
    ├── unit/
    └── integration/
```

### 4.2 Componentes del framework

#### 4.2.1 Application Factory + Lifespan
- `framework/api/server.py::create_app()` — factory que retorna `FastAPI`.
- Lifespan delega a `BootRegistry` con providers en orden.
- `openapi_url` y `docs_url` solo expuestos en `dev`.
- CORS configurado desde `Settings.cors_origins_list`.

#### 4.2.2 Bootstrap Registry
- `BaseProvider` ABC: `startup() -> HealthResult`, `shutdown()`, `mount(state)`.
- `BootRegistry(providers, fail_fast=True)`: ejecuta startup en orden, shutdown en reverso.
- `ProviderStartupError` con `provider_name` y `detail`.
- Resultado por provider en `app.state.health[provider.name]`.

#### 4.2.3 Providers a incluir en v0.1.0

| Provider | Activado por defecto | Por qué |
|---|---|---|
| `CredentialProvider` | Sí | DefaultAzureCredential vía Managed Identity (passwordless) |
| `StorageProvider` (envuelve `ProviderRegistry`) | Sí, con `enabled_providers=checkpoint` | CheckPointProvider listo para Workflows |
| `FoundryProvider` | Sí | `FoundryChatClient` listo para llamar `gpt-5.4` y `gpt-5.4-mini` |
| `BlobProvider` | Sí | `BlobServiceClient` autenticado con MI para container privado |
| `WorkflowProvider` | Sí | Análogo a `AgentProvider`: carga workflows dinámicamente desde `WORKFLOW_FACTORIES` map |
| `MCPProvider` | No (deferido a Fase 2) | No tenemos servers MCP en Fase 1 |

#### 4.2.4 Storage abstraction (history_provider/)
- Interface `StorageAdapter[T, Criteria]` con `find_all`, `find_by_id`, `save`, `save_all`, `update_by_id`, `delete_by_id`.
- Implementaciones: `FileStorageAdapter` (JSONL, para tests CI) y `PostgresStorageAdapter` (psycopg v3 sync).
- Operaciones sync envueltas con `asyncio.to_thread` en los providers.
- `ProviderRegistry` con `_ENTITY_MAP` declarativo y `_BACKEND_BUILDERS` para `file|postgres`.
- Generic criteria helpers vía `dataclass.fields`.
- Identifier validation con regex anti-SQL-injection.
- `Page[T]` para paginación.

#### 4.2.5 CheckPointProvider (ACTIVO)
- Extiende `agent_framework.CheckpointStorage`.
- Persiste/carga `WorkflowCheckpoint` (con `encode_checkpoint_value` / `decode_checkpoint_value`).
- Permite a feature 5 (`analisis-pdf-bcp-visa`) reanudar Workflows tras fallo.

#### 4.2.6 Providers DESACTIVADOS pero incluidos
- `ConversationProvider`, `ContextProvider`, `SessionProvider`, `CompactionProvider`.
- Código portado, modelos, migrations en alembic, pero `enabled_providers` no los lista por default.
- Se activan en Fase 2 cambiando una env var; cero refactor.

#### 4.2.7 Loader dinámico
- `load_callable("module.path:name")` con `LoadError` específica.
- `validate_factory_signature(fn, min_params=2)` fail-fast.
- Usado por `WorkflowProvider` y `dependencies.resolve_current_user`.

#### 4.2.8 Contracts (Protocols)
- `WorkflowFactory(request, current_user, providers, foundry_client) -> Workflow`.
- `AuthResolver(request) -> CurrentUser`.
- `runtime_checkable` ambos.

#### 4.2.9 Settings (TOML con secciones + env vars override)

- **Backend de configuración**: `pydantic-settings` 2.x con `TomlConfigSettingsSource` (built-in).
- **Archivo principal**: `config/local.toml` (gitignored, copiado de `config/sample.toml` versionado). Path overridable via `MILUCA_CONFIG_PATH` env var.
- **Override por variables de entorno**: prefijo `MILUCA_` + doble underscore como separador de secciones. Ejemplo: `MILUCA_API__PORT=8001` sobreescribe `[api].port`.
- **Modelo `Settings`**:
  - `frozen=True`, `extra="ignore"`.
  - Anidación con sub-modelos por sección: `class Settings(BaseSettings): app: AppCfg; api: ApiCfg; storage: StorageCfg; blob: BlobCfg; foundry: FoundryCfg; auth: AuthCfg; workflows: WorkflowsCfg; widgets: WidgetsCfg; telemetry: TelemetryCfg; features: FeaturesCfg`.
  - `auth.google`, `auth.microsoft` como sub-modelos anidados.
- **`@lru_cache(maxsize=1)`** en `get_settings()`.
- **Fail-fast con mensaje accionable**: lista de claves TOML faltantes vs valores inválidos cuando arranca.

Ejemplo TOML completo: ver `config/sample.toml` en la raíz del repo.

Categorías de configuración cubiertas:

| Sección | Propósito |
|---|---|
| `[app]` | title, version, environment, log_level |
| `[api]` | host, port, cors_allowed_origins |
| `[storage]` | backend (file/postgres), postgres_dsn, auto_migrate, enabled_providers |
| `[blob]` | auth_mode (connection_string/managed_identity), account_url, container_pdfs, connection_string |
| `[foundry]` | project_endpoint, api_version, deployment_full, deployment_mini, auth_mode (managed_identity) |
| `[auth]` | resolver, jwt_issuer, jwt_audience, jwt_signing_key, jwt_ttl_seconds |
| `[auth.google]` | client_id, client_secret, redirect_uri, scopes |
| `[auth.microsoft]` | tenant_id, app_client_id, app_client_secret, scopes |
| `[workflows.factories]` | map nombre→`module:func` |
| `[widgets]` | result_widgets_path |
| `[telemetry]` | otel_enabled, otel_exporter_endpoint, otel_service_name, otel_sample_rate |
| `[features]` | feature flags (auth_oauth, gestion_pdfs, analisis_pdf_bcp_visa) |

#### 4.2.10 Auth scaffold
- `CurrentUser` dataclass con `user_id`, `email`, `name`, `last_name`, `auth_scheme` (`"google" | "microsoft" | "internal"`), `default_context()`.
- Resolver dinámico vía `AUTH_RESOLVER=framework.api.auth:resolve_default` (placeholder en `framework-base`; el feature 3 `auth-oauth` aporta el resolver real).
- En `framework-base@v0.1.0` un resolver `dev_resolver` para tests retorna un `CurrentUser` mock — gateado por entornos no-prod.

#### 4.2.11 SSE helpers
- `framework/api/schemas.py::simplify_content` (port desde aks-agent).
- Event types: `text`, `reasoning`, `tool_call`, `tool_result`, `error`, `stream_end`, `workflow_started`, `workflow_node_started`, `workflow_node_completed`, `workflow_completed` (las nuevas son específicas de miluca).
- Headers: `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`.
- Background task pattern: `_background_tasks: set[asyncio.Task]` + `add_done_callback`.

#### 4.2.12 WidgetRegistry
- `WidgetRegistry.from_file(result_widgets_path)` carga JSON al boot.
- `resolve(content_type, tool_name)` retorna nombre de widget Angular o `None`.
- Mapping ejemplo (a llenar por feature 5; el feature `analisis-pdf-bcp-visa` define el mapping real):
  ```json
  {
    "function_result": {
      "<tool_name>": "<widget-name>"
    }
  }
  ```

  En `framework-base@0.1.0` el archivo `result_widgets.json` se entrega **vacío** (`{ "function_result": {} }`). Las entradas reales las aporta cada feature de negocio en su versión.

#### 4.2.13 Health Checks (k8s-style)
- `GET /health/liveness` — 200 siempre que el event loop responde.
- `GET /health/readiness` — 200 solo si providers críticos están ok.
- `GET /health/startup` — JSON detallado con `app.state.health`.

#### 4.2.14 Auto-migrate en lifespan
- Si `storage_backend == "postgres"` y `postgres_database_auto_migrate == True`:
  - `ensure_database_exists()` crea DB si falta (conecta a `postgres` maintenance).
  - `run_migrations()` ejecuta `alembic upgrade head` programáticamente.
- En `prod` el flag default es `False` → migrations corren via job/pipeline separado.

#### 4.2.15 Structured logging
- `configure_logging(log_level, environment)` — dev console renderer, prod JSON renderer.
- OTel `trace_id`/`span_id` injected automáticamente.
- `bind_correlation_id` para contexto de request.

#### 4.2.16 Workflow dummy `echo`
- Workflow trivial registrado en `WORKFLOW_FACTORIES`.
- Endpoint `POST /workflows/echo` devuelve SSE con un mensaje "echo".
- Sirve como **smoke test E2E del framework**: si el echo workflow corre, el framework está sano. NO es feature de negocio — desaparece o queda gated en dev cuando llegue feature 5.

### 4.3 Routers expuestos por `framework-base` v0.1.0

- `GET /health/liveness`
- `GET /health/readiness`
- `GET /health/startup`
- `GET /workflows` — lista workflows registrados (introspección)
- `POST /workflows/echo` — smoke test workflow

NO expone routers de auth, pdfs ni análisis (esos son features 3, 4, 5).

## 5. Fuera de alcance (explícito)

- Routers de auth real, pdfs, análisis (features 3, 4, 5).
- Workflow `monthly_analysis` real (feature 5).
- Activación de providers `conversation`/`context`/`compaction` (Fase 2).
- `MCPProvider` (Fase 2+).
- ChatAgent autónomo (Fase 2 `chat-financiero`).

## 6. Criterios de éxito

`framework-base@0.1.0` se considera **`status: implemented`** cuando:

1. Backend Container App levanta limpio en `dev` con `uvicorn`.
2. `GET /health/liveness` retorna 200.
3. `GET /health/readiness` retorna 200 con todos los providers críticos `ok=true`.
4. `GET /health/startup` retorna JSON con `latency_ms` por provider.
5. `POST /workflows/echo` devuelve SSE válido con `data: {...echo...}` y termina con `data: {"type":"stream_end"}`.
6. `app.state.providers.checkpoint.save(WorkflowCheckpoint(...))` persiste correctamente en Postgres y `load(checkpoint_id)` lo recupera idéntico.
7. Auto-migrate funciona: en una DB Postgres limpia, el primer boot crea las tablas (`checkpoints`, `sessions`, `messages`, `preferences`).
8. Logs en `dev` salen formateados y coloreados; en `prod` salen JSON con `trace_id` correlacionado.
9. `WORKFLOW_FACTORIES` map vacío → server arranca con warning, no crash; `WORKFLOW_FACTORIES='{"echo":"workflows.echo.workflow:create_echo"}'` → factory cargada y validada.
10. Test suite: ≥80% coverage en `framework/`, todos los providers tienen test unitario con `FileStorageAdapter`.
11. Snapshot copiado a `versions/v0.1.0/` y entrada en `CHANGELOG.md`.

## 7. Riesgos

| Riesgo | Mitigación |
|---|---|
| `agent-framework==1.2.2` cambió `CheckpointStorage`/`HistoryProvider`/`WorkflowBuilder` API respecto a `1.1.0` (aks-agent) | Smoke tests en plan: validar `WorkflowCheckpoint.from_dict`, `as_agent`, `WorkflowBuilder.add_edge`, `CompactionProvider`. Documentar diferencias en CHANGELOG. |
| `agent-framework-azure-ai>=1.0.0rc6` es prerelease | Ya aceptado en aks-agent. Pinning estricto + `pyproject.toml` con `prerelease = "allow"` en uv. Riesgo aceptable. |
| Python 3.13 free-threaded mode rompe psycopg sync | Usar Python 3.13 *con GIL* (default), no free-threaded build. |
| Portar 25 patrones de aks-agent introduce bugs latentes | Tests unitarios desde día 1; ruff strict; review module-by-module al portar. |
| `WORKFLOW_FACTORIES` mal documentado fricciona a quien agrega un workflow | `GETTING_STARTED.md` (port adaptado de aks-agent) explica paso a paso. |
| La adaptación `WORKFLOW_FACTORIES` (map) vs `AGENT_FACTORY` (singular de aks-agent) puede tener edge cases | Implementar como roadmap punto 4.1 del BACKLOG.md de aks-agent: `resolved_factories` property en Settings. Backward-compatible. |

## 8. Decisiones de diseño explícitas

| Decisión | Por qué |
|---|---|
| `WORKFLOW_FACTORIES` (map) desde día 1, NO `WORKFLOW_FACTORY` singular | miluca tiene N workflows desde Fase 1+2 (monthly, aggregate, chat). El singular solo resta. |
| `user_id` UUID como identificador estable, NO `user_email` | Email puede cambiar; UUID nunca |
| `workflows/` en vez de `assistants/` | Fase 1 son Workflows determinísticos, no chat agents |
| `tools/` en vez de `agent_tools/` | Mismo concepto, naming alineado |
| Workflow dummy `echo` en `framework-base` | Validar el plumbing E2E sin esperar feature 5 |
| Providers DESACTIVADOS portados igual | Evita refactor cuando llegue Fase 2; cambio = 1 env var |
| `psycopg` v3 *sync* + `asyncio.to_thread` | Igual que aks-agent. psycopg async tiene gotchas con cursors. |
| `sqlalchemy` 2.0 SOLO para alembic, NO ORM en runtime | Queries SQL explícitas, controlables. ORM agrega magic indeseado |
| Settings frozen + lru_cache | Comportamiento de aks-agent; 0 sorpresas runtime |

## 9. Glosario

- **MAF**: Microsoft Agent Framework (`agent-framework` PyPI).
- **MI**: Managed Identity (Azure).
- **OTel**: OpenTelemetry.
- **DI**: Dependency Injection (FastAPI Depends / Angular `inject`).
- **SSE**: Server-Sent Events.
- **WidgetRegistry**: Mapping JSON tool-result → componente UI Angular.
- **Workflow Factory**: Callable `module:func` registrado en env var, retorna instancia de Workflow MAF.
- **Auth Resolver**: Callable `module:func` que extrae el `CurrentUser` del Request.
- **Zoneless**: Modo Angular sin `zone.js`; reactividad únicamente por signals + computed + effect.
- **PWA**: Progressive Web App.
- **MSAL**: Microsoft Authentication Library.

## 10. Referencias

- Proyecto referencia backend: `examples/aks-agent/` (`agent-framework==1.1.0`).
- Proyecto referencia frontend: `examples/web-ui/` (Angular 20.3.16 standalone zoneless).
- Plan maestro de sesión §10 (lista exhaustiva de patrones backend) y §11 (frontend).
- `agent-framework` 1.2.2 docs.
- aks-agent `GETTING_STARTED.md` (modelo para nuestro propio quickstart).
- aks-agent `BACKLOG.md` punto 1 (multi-agent routing — adoptamos como punto de partida).
- web-ui `.github/copilot-instructions.md` (TypeScript/Angular best practices — adoptamos textual).

---

# Parte B — Frontend Angular

## B.1 Objetivo (frontend)

Construir el **esqueleto del frontend miluca** (Angular 21 standalone + zoneless + Tailwind v4 + MSAL Angular 4) con los patrones de `examples/web-ui`. Desplegable en Azure Static Web Apps. Cero features de negocio (auth-oauth, gestion-pdfs, analisis-pdf-bcp-visa los van agregando).

## B.2 Capability del frontend

> *"miluca tiene un frontend Angular 21 desplegado en Azure Static Web Apps con un esqueleto extensible: app factory + zoneless change detection + lazy routing + auth scaffold (Google + Outlook unified) + WidgetRegistry para generative UI + SSE consumer manual + layout mobile-first responsivo con sidebar colapsable + onboarding service + session caches por usuario + nav toolbar con slots + componentes comunes (loading, error, info, footer, platform-logo, user-profile), listo para que features de negocio agreguen widgets, routes y lógica."*

## B.3 Inspiración y reuso

Patrones de `examples/web-ui/` (Angular 20.3.16). 60 patrones identificados; adopción 95% (descartamos solo `accounts.service.ts` token flow y diferimos `i18n` y `assistantMessage` action handling). Ver §11 del plan maestro para tabla completa.

**Cambio de versión**: web-ui Angular 20.3.16 → miluca Angular 21. Compatibilidad confirmada (las APIs `signal/computed/input/output/effect/inject/provideAppInitializer/provideZonelessChangeDetection` están en ambos). MSAL Angular @4 compatible con Angular 17+.

## B.4 Alcance frontend

### B.4.1 Estructura de directorios

```
frontend/
├── package.json              # Angular 21, MSAL@4, Tailwind v4, ngx-markdown, FA
├── angular.json              # builds dev/prod + budgets + i18n placeholder
├── staticwebapp.config.json  # SPA fallback + cache headers
├── tsconfig.json
├── tsconfig.app.json
├── tsconfig.spec.json
├── .postcssrc.json
├── public/
└── src/
    ├── main.ts               # bootstrapApplication(App, appConfig)
    ├── index.html
    ├── styles.css            # Tailwind imports + typography plugin
    ├── environments/
    │   ├── environment.ts
    │   └── environment.prod.ts
    └── app/
        ├── app.ts            # loading gate hasta auth.isInitialized()
        ├── app.config.ts     # MSAL factories + provideZoneless + provideMarkdown + provideWidgets + authInterceptor + provideAppInitializer
        ├── app.routes.ts     # lazy + authGuard
        ├── components/
        │   ├── common/
        │   │   ├── app-loading-component/
        │   │   ├── app-error-card-component/
        │   │   ├── app-info-card-component/
        │   │   ├── app-footer-component/
        │   │   ├── nav-toolbar-component/    # con <ng-content slot="toolbarStart">
        │   │   ├── platform-logo/
        │   │   ├── user-profile-component/
        │   │   └── onboarding-overlay/
        │   ├── login-component/              # botones Google + Outlook
        │   ├── home-component/               # landing post-login
        │   └── widget-core/
        │       ├── base-widget.ts
        │       ├── widget-registry.ts
        │       ├── widget-factory.ts
        │       ├── widget-outlet.ts
        │       ├── widget-expand-modal.ts
        │       ├── widget.model.ts
        │       └── index.ts
        ├── widgets/
        │   ├── provide-widgets.ts            # vacío en framework-base
        │   └── widget-showcase/              # página /widgets para QA
        ├── guards/
        │   └── auth.guard.ts
        ├── services/
        │   ├── auth.service.ts               # Google + Outlook unified
        │   ├── auth.interceptor.ts
        │   ├── session-cache.service.ts
        │   ├── application-event-registry.service.ts
        │   ├── onboarding.service.ts
        │   ├── sse-stream.service.ts         # streamPost extraído como helper reutilizable
        │   └── model/
        │       └── api.model.ts              # SseEvent union + requests/responses
        └── resolvers/
```

### B.4.2 Componentes y servicios

#### B.4.2.1 App bootstrap
- `main.ts` → `bootstrapApplication(App, appConfig)`.
- `appConfig` providers: `provideBrowserGlobalErrorListeners`, `provideZonelessChangeDetection`, `provideRouter(routes, withInMemoryScrolling({scrollPositionRestoration: 'top'}))`, `provideMarkdown`, `provideWidgets()`, `provideHttpClient(withInterceptors([authInterceptor]), withInterceptorsFromDi())`, MSAL providers + factories, `provideAppInitializer(() => authService.initialize())`.
- App component muestra `<app-loading>` hasta `auth.isInitialized()`.
- Routes: `/login`, `/app/...` (con `authGuard`), `/widgets` (showcase para QA).

#### B.4.2.2 Auth scaffold (`AuthService` unificado)
- Signals: `userState: signal<UserAccount | null>`, `msalInitialized: signal<boolean>`, `isAuthenticated = computed(() => userState() !== null)`.
- `UserAccount` interface: `homeAccountId`, `name`, `email`, `initials`, `photoUrl`, `provider: 'google' | 'microsoft'`.
- **`initialize()`**: prepara MSAL + Google client (PKCE state in localStorage); maneja redirect callbacks de ambos providers.
- **`loginGoogle()`**: redirect a `accounts.google.com/o/oauth2/v2/auth` con PKCE; state CSRF protection.
- **`loginMicrosoft()`**: `msalService.loginRedirect(...)` con scopes `api://{clientId}/access_as_user`.
- **`getToken$()`**: retorna Bearer JWT propio (firmado por backend) tras intercambiar id_token Google o token MSAL en endpoint `/auth/google` o `/auth/outlook` del backend.
- **`fetchUserPhoto()`**: para Outlook, blob de Microsoft Graph; para Google, URL `picture` del id_token.
- **`registerCache(cache)`**: AuthService colecta `SessionCacheService` instances; en logout las limpia.
- **`logout()`**: revoca photoUrl, limpia cachés, redirect a `/login`.

#### B.4.2.3 Auth guard + interceptor
- `authGuard: CanActivateFn` redirige a `/login` si no hay sesión.
- `authInterceptor: HttpInterceptorFn` agrega Bearer **solo** si la URL es `environment.assistantApiUrl`.

#### B.4.2.4 Widget System (frontend)
- `WidgetRegistry` `@Injectable({providedIn: 'root'})`: `register(toolType, ComponentType)`, `resolve(toolType): Type<BaseWidget> | undefined`, `has(toolType)`, `keys(): string[]`.
- `BaseWidget<T extends WidgetData>` abstract: `config = input.required<WidgetConfig<T>>()`, `expanded = input(false)`, `widgetAction = output<WidgetAction>()`, helper `protected onWidgetAction(actionId, payload)`.
- `WidgetFactory.create(toolType, resultJson, container)`: resuelve tipo del registry → `container.createComponent(type)` → `setInput('config', { type, data: JSON.parse(resultJson) })`.
- `WidgetOutletComponent` `selector: 'widget-outlet'`: inputs `toolType` + `resultJson`; usa `effect()` para re-crear widget al cambiar inputs; `viewChild('anchor', { read: ViewContainerRef })`; cleanup en `destroyRef.onDestroy`.
- `WidgetExpandModalComponent` `selector: 'widget-expand-modal'`: full-screen Tailwind con backdrop blur; renderea widget con `expanded=true`; close on backdrop click o Escape.
- `WidgetData` marker, `WidgetConfig<T> = { type: string, data: T }`, `WidgetAction = { actionId: string, payload: unknown }`.
- `provideWidgets()`: `EnvironmentProviders` que vía `provideAppInitializer` registra widgets concretos. En `framework-base` el array de registros está vacío; cada feature aporta sus registros y los llama desde `app.config.ts`.

#### B.4.2.5 Widget Showcase
- Page `/widgets` (canActivate: authGuard) que itera `widgetRegistry.keys()` y muestra cada widget con datos mock para QA visual.

#### B.4.2.6 SSE Consumer (`SseStreamService`)
- Extracción del patrón `streamPost` de aks-agent web-ui:
  - Acepta URL + body + (opcional) Bearer token override.
  - Retorna `Observable<SseEvent>`.
  - `fetch(url, { method: 'POST', headers: {Content-Type, Authorization}, body, signal: controller.signal })`.
  - `response.body.getReader()` + `TextDecoder` + buffer line-split parsing `data: {...}`.
  - `subscriber.error` en HTTP no-ok.
  - `controller.abort()` en teardown del Observable.
- Tipo `SseEvent` discriminated union con eventos miluca: `text`, `reasoning`, `tool_call`, `tool_result`, `error`, `stream_end`, `workflow_started`, `workflow_node_started`, `workflow_node_completed`, `workflow_completed`. (Más event types los agrega cada feature.)
- Helper `enrichMessages(messages)` para reconstruir vista a partir de payloads guardados.

#### B.4.2.7 Session cache + event registry
- `SessionCacheService<T>` constructor `(prefix, maxEntries=0)`, métodos: `get(userId)`, `get(userId, entryKey)`, `set(userId, value)`, `set(userId, value, entryKey)`, `clear()`. localStorage backed.
- `ApplicationEventRegistry` `@Injectable({providedIn:'root'})` con `Subject<ApplicationEvent>` + `emit(type, payload)` + `on<T>(type): Observable<T>`.

#### B.4.2.8 Onboarding
- `OnboardingService` con signals: `currentTour`, `currentStepIndex`, `active = computed(...)`, `step = computed(...)`. Métodos: `startTour(tour)`, `forceStartTour(tour)`, `next()`, `skip()`, `isTourCompleted(tourId)`, `resetTour(tourId)`. Persistencia en localStorage por `tourId`.
- `OnboardingStep`: `type: 'modal' | 'highlight'`, `targetSelector?`, `cardPlacement?`, `icon?`, `iconGradient?`, `title`, `description`.
- `OnboardingOverlayComponent`: render del tour activo, modal o highlight con tooltip.
- Selectores declarativos `data-onboarding="X"` en el HTML para que el highlight se posicione.

#### B.4.2.9 Layout responsivo y NavToolbar
- Sidebar colapsable: `drawerOpen = signal(matchMedia('(min-width: 768px)').matches)`; `MediaQueryList.addEventListener('change')` con cleanup en `destroyRef.onDestroy`. Drawer absoluto en mobile (`absolute md:relative`), translate hidden en mobile + visible en `md:translate-x-0`.
- `NavToolbarComponent` con `<ng-content selector="[toolbarStart]">` para slots de acciones contextuales.
- `UserProfileComponent`: foto del user con fallback a iniciales; menú dropdown con logout.
- `PlatformLogoComponent`: SVG configurable (`sizeClass` input).

#### B.4.2.10 Componentes comunes
- `AppLoadingComponent`: spinner Tailwind centrado.
- `AppErrorCardComponent`: card de error con icono FA + título + mensaje + acción opcional.
- `AppInfoCardComponent`: card informativo neutral.
- `AppFooterComponent`: footer mínimo con copy + links.

### B.4.3 Configuración de build

#### B.4.3.1 `package.json`
- Dependencies: `@angular/{common,compiler,core,forms,platform-browser,router}@^21.x`, `@angular/router`, `@azure/msal-angular@^4`, `@azure/msal-browser@^4`, `@fortawesome/fontawesome-free@^7`, `@tailwindcss/postcss@^4`, `marked@^16`, `ngx-markdown@^21`, `postcss@^8`, `prismjs@^1.30`, `rxjs@~7.8`, `tailwindcss@^4`, `tslib@^2.3`.
- DevDependencies: `@angular/{build,cli,compiler-cli,localize}@^21.x`, `@azure/static-web-apps-cli@^2`, `@tailwindcss/typography@^0.5`, `@types/{jasmine,node}`, `jasmine-core`, `karma`, `karma-{chrome-launcher,coverage,jasmine,jasmine-html-reporter}`, `typescript@~5.9`.
- Scripts: `start`, `build`, `test`, `swa` (preview SWA), `lint` opcional.
- `prettier` config inline con `printWidth: 100, singleQuote: true, parser angular para HTML`.

#### B.4.3.2 `angular.json`
- `builder: '@angular/build:application'`.
- Bundles: dev (no optimize, sourcemaps) vs production (hash, optimize).
- Budgets: `initial: warning 500kB, error 1MB; anyComponentStyle: warning 4kB, error 8kB`.
- Polyfills: `@angular/localize/init` (ya disponible para Fase 2).
- Styles: `src/styles.css`, `prismjs/themes/prism-okaidia.css`, `prismjs/plugins/line-numbers/prism-line-numbers.css`.
- Scripts: `prismjs/prism.js` + componentes.
- Test builder: `@angular/build:karma`.

#### B.4.3.3 `staticwebapp.config.json`
```json
{
  "navigationFallback": {
    "rewrite": "/index.html",
    "exclude": ["*.{css,scss,sass,js,json,ico,svg,png,jpg,jpeg,gif,woff,woff2,ttf,eot,md,html}"]
  },
  "globalHeaders": { "cache-control": "no-cache" },
  "responseOverrides": { "404": { "rewrite": "/index.html", "statusCode": 200 } },
  "mimeTypes": { ".json": "application/json", ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".md": "text/markdown" }
}
```

#### B.4.3.4 `environments/environment.ts`
```typescript
export const environment = {
  production: false,
  apiUrl: 'http://localhost:8000',
  google: {
    clientId: '',                   // .env equivalente, llenado por feature auth-oauth
    redirectUri: 'http://localhost:4200/auth/google/callback',
    scopes: 'openid email profile',
  },
  msal: {
    clientId: '',
    authority: 'https://login.microsoftonline.com/{tenantId}',
    redirectUri: 'http://localhost:4200',
    postLogoutRedirectUri: 'http://localhost:4200',
  },
};
```

### B.4.4 Routes en framework-base

```typescript
export const routes: Routes = [
  { path: 'login', component: LoginComponent },
  {
    path: 'app',
    canActivate: [authGuard],
    children: [
      { path: '', loadComponent: () => import('./components/home-component/home-component').then(m => m.HomeComponent) },
      // gestion-pdfs y analisis-pdf-bcp-visa agregan sus rutas hijas aquí
    ]
  },
  { path: 'widgets', canActivate: [authGuard], loadComponent: () => import('./widgets/widget-showcase/widget-showcase').then(m => m.WidgetShowcaseComponent) },
  { path: '**', redirectTo: 'app' },
];
```

## B.5 Fuera de alcance frontend (explícito)

- i18n / `@angular/localize` configuración activa (incluido en pyproject pero diferido).
- `assistantMessage` action handling (chat conversacional).
- `accounts.service.ts` token flow (descartado).
- Capacitor / nativo (mobile-first responsive PWA suficiente).
- Service Worker / `@angular/pwa` activo (incluido como dep, activación opcional en feature posterior).

## B.6 Criterios de éxito frontend

`framework-base@0.1.0` (frontend) se considera **`status: implemented`** cuando:
1. `npm run build` completa sin warnings/errors fuera de budgets.
2. `npm run swa` muestra la app en `localhost:4280` con login funcionando contra Entra ID configurado.
3. Click en login Outlook → redirect → callback → `<app-loading>` desaparece → muestra home.
4. `provideAppInitializer` espera correctamente; no aparece "flicker" de login route.
5. `auth.interceptor` agrega Bearer solo a llamadas a `apiUrl`.
6. `authGuard` redirige a `/login` cuando no hay sesión.
7. `WidgetRegistry` con un widget de prueba registrado renderea correctamente vía `<widget-outlet>`.
8. `<widget-expand-modal>` abre/cierra sin memory leaks (`destroy()` invocado en cleanup).
9. `SseStreamService.streamPost` consume un endpoint SSE de prueba (e.g. `POST /workflows/echo`) y emite eventos parseados.
10. `OnboardingService.startTour` muestra overlay y marca completed en localStorage.
11. `SessionCacheService` persiste valores por `userId` y `clear()` los borra.
12. Sidebar colapsable funciona en mobile (375px) y desktop (1280px).
13. Bundle inicial <500KB (warning). Tests Karma pasan ≥80% coverage.
14. Deploy a Static Web App `dev` y smoke E2E pasa.
15. Snapshot copiado a `versions/v0.1.0/` y entrada en `CHANGELOG.md`.

## B.7 Riesgos frontend

| Riesgo | Mitigación |
|---|---|
| Google OAuth web flow sin SDK puede tener edge cases (state CSRF, PKCE) | Implementar PKCE manualmente con `crypto.subtle`. Tests E2E del happy path + cancel + invalid state. |
| MSAL Angular @4 con Angular 21 | Pinear `@azure/msal-angular@^4` y validar con smoke. Compatible con 17+. |
| Zoneless puede romper librerías legacy que asumen zone.js | `ngx-markdown@21+` ya soporta zoneless; pinear y validar. |
| Tailwind v4 CSS-first config diferente de v3 | Seguir docs v4; usar `examples/web-ui` como referencia funcionando. |
| Widget dynamic creation memory leaks | Patrón `currentRef.destroy()` + `destroyRef.onDestroy()` cubre; tests unitarios verifican. |

## B.8 Decisión técnica: SSE consumer — `fetch + ReadableStream` manual (no `EventSource`)

### Contexto

`miluca` consume SSE para recibir progreso del Workflow MAF (5 nodos del análisis mensual, futuros agregados, futuro chat). Hay dos formas estándar de consumir SSE en el browser:

1. **`EventSource` API** (built-in browser).
2. **`fetch + ReadableStream + AbortController`** (manual).

### Comparación

| Eje | `EventSource` (estándar) | `fetch + ReadableStream` (manual) |
|---|---|---|
| Líneas de código | ~5 | ~40-60 |
| Método HTTP | **Solo `GET`** | Cualquiera (POST, PUT) |
| Body en request | ❌ No | ✅ Sí |
| Headers custom (`Authorization: Bearer`) | ❌ **No** | ✅ Sí |
| Auto-reconnect | ✅ Built-in browser con backoff | ⚠️ Manual (RxJS retry) |
| `Last-Event-ID` retransmit | ✅ Built-in | ⚠️ Manual |
| Cancelación limpia | `eventSource.close()` | ✅ `AbortController.abort()` |
| CORS preflight | Simple GET, raro | Preflight si POST + custom headers |
| Compresión respuesta | Limitada | Completa |
| Estándar LLM streaming (OpenAI, Anthropic, Foundry) | ❌ | ✅ De facto |

### Por qué miluca requiere la versión manual

**Tres razones bloqueantes**, cualquiera de ellas suficiente:

1. **`Authorization: Bearer <jwt>`** en cada request → `EventSource` no permite headers custom.
2. **POST con body** (`pdf_id`, opciones, mensajes del chat) → `EventSource` solo soporta GET.
3. **Cancelación limpia** vía `AbortController` cuando el usuario navega → control fino vs `EventSource.close()`.

Es exactamente el patrón que usan OpenAI SDK, Anthropic SDK, Foundry SDK y todos los chat LLM modernos.

### Alternativa evaluada y descartada: `@microsoft/fetch-event-source`

Existe librería oficial Microsoft (`@microsoft/fetch-event-source`) que da una API tipo `EventSource` sobre `fetch` con soporte de POST + headers + retry. Ventajas: menos código, parser robusto, retry built-in.

**Decisión: NO adoptar la librería en `framework-base@0.1.0`.** Razones:
- `examples/web-ui` ya tiene la implementación manual probada y la portamos directo.
- Cero dependencias adicionales que mantener/auditar.
- Control total sobre parsing (line buffering, malformed JSON tolerance, errores HTTP no-200).
- Sin "magic" que dificulte debug en App Insights.

Si en `chat-financiero` (Fase 2) necesitamos features avanzadas (auto-retry con backoff exponencial, `Last-Event-ID` retransmit), reevaluamos adoptar la librería como upgrade incremental — interfaz pública del `SseStreamService` no cambia.

### Implementación de referencia

```typescript
// frontend/src/app/services/sse-stream.service.ts (esqueleto)

@Injectable({ providedIn: 'root' })
export class SseStreamService {
  streamPost<T>(url: string, body: unknown, token?: string): Observable<T> {
    return new Observable<T>((subscriber) => {
      const controller = new AbortController();

      fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(body),
        signal: controller.signal,
      })
        .then(async (response) => {
          if (!response.ok) {
            const text = await response.text();
            subscriber.error(new Error(`HTTP ${response.status}: ${text}`));
            return;
          }
          const reader = response.body?.getReader();
          if (!reader) {
            subscriber.error(new Error('Response body not readable'));
            return;
          }
          const decoder = new TextDecoder();
          let buffer = '';
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() ?? '';
            for (const line of lines) {
              const trimmed = line.trim();
              if (!trimmed.startsWith('data:')) continue;
              const json = trimmed.slice(5).trim();
              if (!json) continue;
              try {
                subscriber.next(JSON.parse(json) as T);
              } catch {
                /* tolerar líneas malformadas */
              }
            }
          }
          subscriber.complete();
        })
        .catch((err) => {
          if (err.name !== 'AbortError') subscriber.error(err);
        });

      return () => controller.abort();
    });
  }
}
```

### Uso típico

```typescript
this.sseStream.streamPost<SseEvent>(
  `${this.apiUrl}/analysis/${pdfId}/stream`,
  { options: { detail: 'full' } },
  await firstValueFrom(this.auth.getToken$()),
).pipe(
  takeUntilDestroyed(this.destroyRef),
).subscribe({
  next: (event) => this.handleSseEvent(event),
  error: (err) => this.errorState.set(err.message),
  complete: () => this.completed.set(true),
});
```
