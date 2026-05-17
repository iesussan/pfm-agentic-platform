---
feature: framework-base
artifact: plan
version: 0.1.0
status: draft
depends_on:
  - spec@0.1.0
---

# Plan de implementación — `framework-base@0.1.0`

## 1. Enfoque

Portar y adaptar el código de `examples/aks-agent` por capas, validando en cada capa antes de avanzar. NO copiar y pegar — refactorizar mientras se porta para:
- Renombrar `agent_factory` → `workflow_factory`.
- Reemplazar `AGENT_FACTORY` → `WORKFLOW_FACTORIES` map.
- Reemplazar `assistants/` → `workflows/`.
- Reemplazar `agent_tools/` → `tools/`.
- Reemplazar `user_email` (partition key) → `user_id` (UUID) donde aplique.
- Pinear a `agent-framework==1.2.2` (revalidar APIs).
- Adaptar a Python 3.13.

## 2. Layout del repositorio

```
backend/
├── pyproject.toml
├── alembic.ini
├── alembic/
│   ├── env.py
│   └── versions/
│       ├── 001_checkpoints.py        # tabla checkpoints (activa Fase 1)
│       └── 002_phase2_tables.py      # tablas sessions, messages, preferences (schema listo, providers desactivados Fase 1)
└── src/
    ├── main.py
    ├── .env.example
    ├── result_widgets.json
    ├── framework/...
    └── workflows/echo/
```

## 3. Decisiones técnicas concretas

### 3.1 Versiones

| Componente | Versión |
|---|---|
| Python | 3.13 (con GIL, no free-threaded) |
| FastAPI | >=0.135.0 |
| uvicorn | [standard], última estable |
| `agent-framework` | **1.2.2** (pinneado) |
| `agent-framework-azure-ai` | >=1.0.0rc6 (prerelease allow) |
| `pydantic` | >=2.0 |
| `pydantic-settings` | >=2.0 |
| `psycopg[binary]` | >=3.1 |
| `sqlalchemy` | >=2.0 (solo alembic) |
| `alembic` | >=1.13 |
| `azure-identity` | latest |
| `azure-storage-blob` | latest |
| `httpx` | 0.28.1 |
| `structlog` | latest |
| `opentelemetry-sdk`, `opentelemetry-exporter-otlp` | latest |
| `fastapi-azure-auth` | >=4.0 |
| `python-dotenv` | latest |

Dev deps: `pytest>=8`, `pytest-asyncio>=0.23`, `pytest-mock`, `pytest-cov>=5`, `ruff>=0.4`, `vulture>=2.11`.

### 3.2 Settings (`framework/config.py`) — TOML con secciones + env override

**Archivo principal**: `config/local.toml` (copiado de `config/sample.toml` plantilla versionada). Path overridable via `MILUCA_CONFIG_PATH`. Override de claves específicas via `MILUCA_<SECCION>__<KEY>=valor` (doble underscore como separador).

`pydantic-settings` 2.x con `TomlConfigSettingsSource`:

```python
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict, TomlConfigSettingsSource

class AppCfg(BaseModel):
    title: str = "miluca API"
    version: str = "0.1.0"
    environment: Literal["local", "dev", "prod"] = "local"
    log_level: str = "INFO"

class StorageCfg(BaseModel):
    backend: Literal["file", "postgres"] = "postgres"
    postgres_dsn: str
    postgres_auto_migrate: bool = True
    enabled_providers: list[str] = ["checkpoint"]
    file_dir: str = "./.local/data"

class BlobCfg(BaseModel):
    auth_mode: Literal["connection_string", "managed_identity"] = "connection_string"
    account_url: str
    container_pdfs: str = "pdfs"
    connection_string: str | None = None  # solo cuando auth_mode == "connection_string"

class FoundryCfg(BaseModel):
    auth_mode: Literal["managed_identity"] = "managed_identity"
    project_endpoint: str
    api_version: str = "2025-01-01-preview"
    deployment_full: str = "gpt-5.4"
    deployment_mini: str = "gpt-5.4-mini"

class GoogleAuthCfg(BaseModel):
    client_id: str = ""
    client_secret: str = ""
    redirect_uri: str = "http://localhost:4200/auth/google/callback"
    scopes: str = "openid email profile"

class MicrosoftAuthCfg(BaseModel):
    tenant_id: str = ""
    app_client_id: str = ""
    app_client_secret: str = ""
    scopes: str = "openid email profile"

class AuthCfg(BaseModel):
    resolver: str = "framework.api.auth:resolve_dev_user"
    jwt_issuer: str = "miluca"
    jwt_audience: str = "miluca-api"
    jwt_signing_key: str
    jwt_ttl_seconds: int = 3600
    google: GoogleAuthCfg = GoogleAuthCfg()
    microsoft: MicrosoftAuthCfg = MicrosoftAuthCfg()

class WorkflowsCfg(BaseModel):
    factories: dict[str, str] = {}

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        toml_file=os.getenv("MILUCA_CONFIG_PATH", "config/local.toml"),
        env_prefix="MILUCA_",
        env_nested_delimiter="__",
        frozen=True,
        extra="ignore",
    )
    app: AppCfg = AppCfg()
    api: ApiCfg = ApiCfg()
    storage: StorageCfg
    blob: BlobCfg
    foundry: FoundryCfg
    auth: AuthCfg
    workflows: WorkflowsCfg = WorkflowsCfg()
    widgets: WidgetsCfg = WidgetsCfg()
    telemetry: TelemetryCfg = TelemetryCfg()
    features: FeaturesCfg = FeaturesCfg()

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings):
        return (init_settings, env_settings, TomlConfigSettingsSource(settings_cls), file_secret_settings)
```

**Variables tipadas y validadas** desde TOML al boot. Override puntual via env vars:

```bash
export MILUCA_API__PORT=8001
export MILUCA_FOUNDRY__PROJECT_ENDPOINT=https://other.example.com
```

Plantilla completa con todas las secciones: `config/sample.toml` (raíz del repo).

### 3.3 Orden de portado

Cada paso es un PR independiente o commit verificable.

**Capa 0 — Skeleton**
1. `pyproject.toml`, `alembic.ini`, `.env.example`, `main.py`, layout vacío.
2. `framework/config.py` (Settings, get_settings con fail-fast).
3. `framework/utils/logging.py` (structlog + OTel).
4. `framework/loader.py` (load_callable + validate_factory_signature).
5. `framework/contracts.py` (WorkflowFactory + AuthResolver Protocols).

**Capa 1 — Bootstrap**
6. `framework/core/bootstrap/base.py` (BaseProvider, HealthResult).
7. `framework/core/bootstrap/registry.py` (BootRegistry, ProviderStartupError).
8. `framework/core/bootstrap/lifespan.py` (orquestador con providers vacío).
9. `framework/api/server.py` (create_app + CORS + lifespan).
10. `framework/api/routers/health_router.py`.
11. Smoke: `uvicorn main:app` arranca sin errores; `GET /health/liveness` 200.

**Capa 2 — Storage abstraction**
12. `framework/history_provider/adapters/storage_adapter.py` (interface).
13. `framework/history_provider/adapters/file_storage_adapter.py` (JSONL).
14. `framework/history_provider/models/checkpoint.py` (Checkpoint, CheckpointCriteria).
15. `framework/history_provider/checkpoint_provider.py` (extiende `agent_framework.CheckpointStorage` 1.2.2 — **revalidar API**).
16. `framework/history_provider/registry.py` (ProviderRegistry, build_providers, _ENTITY_MAP, _BACKEND_BUILDERS con solo `file` por ahora).
17. Tests unitarios CheckPointProvider con FileStorageAdapter.

**Capa 3 — Postgres adapter + auto-migrate**
18. `framework/history_provider/adapters/postgres_storage_adapter.py` (psycopg v3 sync, _validate_identifier, Jsonb wrap).
19. `alembic/env.py` configurado.
20. `alembic/versions/001_checkpoints.py` (tabla `checkpoints` activa en Fase 1).
21. `alembic/versions/002_phase2_tables.py` (tablas `sessions`, `messages`, `preferences` con schema listo pero providers desactivados; se activan en Fase 2 cambiando `ENABLED_PROVIDERS`).
22. `framework/database/auto_migrate.py` (ensure_database_exists + run_migrations).
23. Smoke: lifespan en dev arranca, crea DB, aplica migrations 001 + 002, ProviderRegistry inicia con CheckPointProvider activo (sessions/messages/preferences inactive).

**Capa 4 — Providers Azure**
22. `framework/core/bootstrap/providers/credential_provider.py` (DefaultAzureCredential).
23. `framework/core/bootstrap/providers/storage_provider.py` (envuelve build_providers).
24. `framework/core/bootstrap/providers/foundry_provider.py` (FoundryChatClient con MI).
25. `framework/core/bootstrap/providers/blob_provider.py` (BlobServiceClient con MI, lazy creation per request).
26. Smoke: `app.state.credential`, `app.state.providers`, `app.state.foundry_client`, `app.state.blob_client` poblados al boot.

**Capa 5 — Workflow scaffolding**
27. `framework/workflow_factory.py` (create_foundry_client + build_workflow helpers, port adaptado de agent_factory).
28. `framework/core/bootstrap/providers/workflow_provider.py` (lee `WORKFLOW_FACTORIES`, valida cada factory, monta dict en `app.state.workflows`).
29. `workflows/echo/workflow.py` (Workflow trivial con `WorkflowBuilder` 1.2.2 — **revalidar API**).
30. `workflows/echo/prompts/echo.md`.

**Capa 6 — API extensible y SSE**
31. `framework/api/auth.py` (CurrentUser dataclass + `resolve_dev_user` placeholder).
32. `framework/api/dependencies.py` (_require, get_workflow, get_*_provider, type aliases).
33. `framework/api/schemas.py` (Pydantic + simplify_content + headers SSE — port).
34. `framework/widget_registry.py` + `result_widgets.json` mínimo.
35. `framework/api/routers/workflows_router.py` (`POST /workflows/{name}` + `GET /workflows`).
36. Smoke: `POST /workflows/echo` retorna SSE válido con `stream_end`.

**Capa 7 — Providers desactivados pero portados**
37. `framework/history_provider/models/{session,conversation_message,user_preferences}.py`.
38. `framework/history_provider/{session_provider,conversation_provider,context_provider,compaction_provider}.py` (port literal, **revalidar APIs MAF 1.2.2**).
39. Migrations alembic agregadas (tablas sessions, messages, preferences) — listas pero no usadas.
40. Tests unitarios de los providers con FileStorageAdapter.

**Capa 8 — Documentación y CI**
41. `backend/README.md` con quickstart.
42. `backend/GETTING_STARTED.md` (port adaptado: cómo agregar un workflow nuevo en 6 pasos).
43. `backend/ARCHITECTURE.md` (diagrama Mermaid del bootstrap + provider tree).
44. GitHub Actions workflow `backend-ci.yml`: ruff + pytest + coverage.
45. Dockerfile multi-stage para Container App.

### 3.4 Test strategy

| Tipo | Cobertura objetivo | Herramienta |
|---|---|---|
| Unit (providers, adapters, helpers) | ≥80% | pytest + pytest-mock |
| Integration (lifespan, /health/*, /workflows/echo) | flujos críticos | pytest + httpx AsyncClient |
| Smoke (real Postgres + real Foundry) | E2E | script en `scripts/smoke/` ejecutable manualmente |
| Lint | 100% | ruff |

`pytest.ini_options` con `asyncio_mode = "auto"`.

### 3.5 Validación de compatibilidad MAF 1.2.2

**Antes** de empezar Capa 2, ejecutar smoke script que importe y use:
- `from agent_framework import CheckpointStorage, WorkflowCheckpoint`
- `from agent_framework._workflows._checkpoint_encoding import encode_checkpoint_value, decode_checkpoint_value` (verificar que el path no cambió)
- `from agent_framework import HistoryProvider, ContextProvider, CompactionProvider, SlidingWindowStrategy`
- `from agent_framework import WorkflowBuilder, AgentExecutorRequest, AgentExecutorResponse, Executor, handler, WorkflowContext`
- `from agent_framework import Agent, Message, Content, AgentSession, SessionContext, SupportsAgentRun, UsageDetails, add_usage_details, tool, InMemoryHistoryProvider, SkillsProvider, MCPStreamableHTTPTool`
- `from agent_framework.foundry import FoundryChatClient`

Si alguna API cambió:
- Documentar diferencia en `framework-base/CHANGELOG.md` bajo "Breaking from aks-agent reference".
- Actualizar el código y/o las opciones (e.g. `client.as_agent` puede haber cambiado argumentos).

### 3.6 Pinning estricto

`pyproject.toml` pinear:
- `agent-framework==1.2.2` (exact).
- `fastapi-azure-auth>=4.0.0`.
- `httpx==0.28.1` (estabilidad probada en aks-agent).
- Resto: `>=` con ceiling razonable (`<5`, `<2` etc.) para SemVer.

`uv.lock` commiteado.

## 4. Validación post-implementación

| # | Check | Comando |
|---|---|---|
| V1 | Boot limpio en dev | `cd backend && uv run python src/main.py` (ver logs sin errores) |
| V2 | Liveness | `curl http://localhost:8000/health/liveness` → 200 |
| V3 | Readiness | `curl http://localhost:8000/health/readiness` → 200 con providers ok |
| V4 | Startup detallado | `curl http://localhost:8000/health/startup` → JSON con latency_ms |
| V5 | Echo workflow SSE | `curl -N http://localhost:8000/workflows/echo` con body → ver `data: {...}` y `stream_end` |
| V6 | Auto-migrate en DB limpia | DROP DB → boot → tablas creadas |
| V7 | Tests | `uv run pytest --cov=framework --cov-fail-under=80` |
| V8 | Lint | `uv run ruff check .` 0 errores |
| V9 | Container App deploy | Image push a ACR + revisión Container App + smoke V2-V5 contra prod |
| V10 | OTel correlation | Trace request en App Insights con `trace_id` correlado en logs |

## 5. Asunciones

- `infra-base@v0.1.0` está `implemented`: Container App, ACR, Postgres, Blob, Foundry, Key Vault, Managed Identity, RBAC, App Insights ya existen y la UAMI tiene los roles necesarios.
- Existe quota para `gpt-5.4` y `gpt-5.4-mini` deployments en Foundry.
- Python 3.13 disponible localmente (uv install) y en imagen Docker.

## 6. Estimado de costo *adicional* (sobre infra-base idle)

`framework-base` por sí solo no consume nada extra significativo:
- 1-2 réplicas Container App con tráfico mínimo: ~5-10 USD/mes
- 1-2 llamadas LLM por minuto en smoke tests: <1 USD/mes
- Logs/traces: cubierto por App Insights base

## 7. Plan de rollback

- Container App tiene revision history (azurerm `ingress`/`revision_mode = single` con history retain).
- Rollback = activar la revision anterior (kubectl-style en Container Apps).
- Postgres migrations: cada migration tiene `downgrade()` (alembic standard).

## 8. Definition of Done

`framework-base@0.1.0` (backend) se cierra cuando:
1. Los 10 criterios del spec §6 pasan.
2. Las 10 validaciones V1-V10 del §4 pasan.
3. Tests con coverage ≥80% en `framework/`.
4. Documentación: README + GETTING_STARTED + ARCHITECTURE en `backend/`.
5. PR mergeado a `main` y deploy a `dev` completado.
6. Snapshot a `versions/v0.1.0/` y entrada `[0.1.0]` en `CHANGELOG.md`.

---

# Parte B — Plan Frontend

## B.1 Enfoque (frontend)

Portar y adaptar `examples/web-ui/` a Angular 21 con los mismos patrones, ajustando:
- Versión Angular 20.3.16 → 21 (smoke test compatibilidad).
- AuthService MSAL único → AuthService unificado Google + Outlook.
- Descartar `accounts.service.ts` (token flow legacy).
- Diferir i18n (mantener config en `angular.json` para que el feature de Fase 2 lo active).
- Renombrar/limpiar widgets de ejemplo (web-ui tiene aks-* widgets) — quedan solo los de framework-core.

## B.2 Capas (frontend)

**Capa 9 — Skeleton Angular**
1. `frontend/package.json` con todas las deps pinneadas.
2. `frontend/angular.json` con builds dev/prod + budgets + i18n placeholder.
3. `frontend/staticwebapp.config.json`.
4. `frontend/tsconfig.{json,app.json,spec.json}`, `.postcssrc.json`, `.gitignore`, `.editorconfig`.
5. `src/{main.ts, index.html, styles.css, environments/}`.
6. Smoke: `npm install && npm start` arranca app vacía en `localhost:4200`.

**Capa 10 — App bootstrap + auth scaffold**
7. `app/app.config.ts` con MSAL factories + provideZoneless + provideMarkdown + provideHttpClient(authInterceptor).
8. `app/app.ts` con loading gate.
9. `app/services/auth.service.ts` (Google + Outlook unified, `provideAppInitializer`).
10. `app/services/auth.interceptor.ts`.
11. `app/guards/auth.guard.ts`.
12. `app/components/login-component/` con botones Google + Outlook.
13. `app/services/session-cache.service.ts`.
14. `app/services/application-event-registry.service.ts`.
15. Smoke: login Outlook → redirect → app home accessible.

**Capa 11 — Widget System**
16. `app/components/widget-core/{base-widget, widget-registry, widget-factory, widget-outlet, widget-expand-modal, widget.model, index}.ts` (port literal con cambios mínimos).
17. `app/widgets/provide-widgets.ts` con array vacío.
18. `app/widgets/widget-showcase/` page (template para QA).
19. Smoke: registrar un widget mock, navegarlo desde `<widget-outlet>` con datos hardcodeados.

**Capa 12 — SSE consumer + común**
20. `app/services/sse-stream.service.ts` (extraído de `streamPost` de web-ui).
21. `app/services/model/api.model.ts` con `SseEvent` discriminated union.
22. `app/components/common/{app-loading-component, app-error-card-component, app-info-card-component, app-footer-component, nav-toolbar-component, platform-logo, user-profile-component, onboarding-overlay}/`.
23. `app/services/onboarding.service.ts`.
24. Smoke: `<app-loading>`, `<app-error-card>` visualmente correctos a 375px y 1280px.

**Capa 13 — Layout responsivo + home + showcase**
25. Layout responsivo: sidebar colapsable signal-based.
26. `app/components/home-component/`.
27. `app/widgets/widget-showcase/widget-showcase.ts`.
28. Routes en `app/app.routes.ts`.

**Capa 14 — CI/Deploy frontend**
29. `.github/workflows/frontend-ci.yml`: install + lint + build + test --coverage.
30. `.github/workflows/frontend-deploy.yml`: build + deploy a Static Web App vía Azure SWA action.
31. Configurar Static Web App con custom domain `miluca.pe`.

## B.3 Decisiones técnicas frontend

### B.3.1 Versiones pinneadas

| Componente | Versión |
|---|---|
| `@angular/*` | `^21.x` |
| `@azure/msal-angular` | `^4.0` |
| `@azure/msal-browser` | `^4.0` |
| Tailwind CSS | `^4.x` (CSS-first config) |
| `ngx-markdown` | `^21.x` (zoneless-compatible) |
| `marked` | `^16.x` |
| `prismjs` | `^1.30` |
| `@fortawesome/fontawesome-free` | `^7.x` |
| TypeScript | `~5.9.x` |
| RxJS | `~7.8.x` |

### B.3.2 Reglas de código (de `examples/web-ui/.github/copilot-instructions.md`)

Adoptamos textual:
- Strict type checking; no `any`, usar `unknown`.
- Standalone components; NO `standalone: true` explícito (es default).
- Signals para state; `update`/`set` (no `mutate`).
- Lazy loading por feature route.
- NO `@HostBinding`/`@HostListener`; usar `host` object.
- `NgOptimizedImage` para imágenes estáticas.
- `OnPush` change detection en TODOS los componentes.
- `inject()` function (no constructor injection).
- `input()`/`output()` functions (no decoradores).
- `computed()` para derived state.
- Reactive forms (no template-driven).
- `class`/`style` bindings (no `ngClass`/`ngStyle`).
- `@if`/`@for`/`@switch` (no `*ngIf`/`*ngFor`/`*ngSwitch`).
- Async pipe para observables.

### B.3.3 Test strategy frontend

- Unit (services, signals, helpers): Karma + Jasmine ≥80% coverage.
- Component shallow tests: Karma + Jasmine.
- E2E: diferido (no en framework-base).

### B.3.4 Estimado costo Static Web App

- Free tier: $0/mes.
- Si requiere SLA / custom auth → Standard tier ~$10/mes.

## B.4 Validación post-implementación frontend

| # | Check | Comando/método |
|---|---|---|
| FV1 | `npm install` sin errores | `npm install` |
| FV2 | Build dev | `npm start` → app sirve en `:4200` |
| FV3 | Build prod | `npm run build` → `dist/` con bundle <500KB warning |
| FV4 | SWA preview | `npm run swa` → `:4280` con SPA routing |
| FV5 | Login Outlook E2E | manual: click → redirect → callback → `/app` |
| FV6 | Login Google E2E | manual idem |
| FV7 | Logout limpia cachés | manual: registrar SessionCache, login, write entry, logout, login otra vez → entry vacío |
| FV8 | Widget render | mock widget en showcase route renderea correctamente |
| FV9 | Widget expand modal | click expand → modal full-screen → close (backdrop, ESC, X) |
| FV10 | SSE consumer | endpoint dev `POST /workflows/echo` → recibe eventos parseados |
| FV11 | Sidebar mobile | manual a 375px → drawer colapsado → toggle abre |
| FV12 | Onboarding tour | `forceStartTour` → muestra modal → next → highlight → next → completes |
| FV13 | Bundle budget | `npm run build` no excede 500KB warning |
| FV14 | Tests | `npm test -- --code-coverage` ≥80% coverage |
| FV15 | Deploy a SWA dev | swa CLI deploy → URL accesible |

## B.5 Plan de rollback frontend

- Static Web App tiene "staging environments" automáticas por PR.
- Rollback a `prod` = re-deploy del commit anterior vía GitHub Actions (manual approve).

## B.6 Definition of Done combinado

`framework-base@0.1.0` se cierra cuando **AMBOS** Backend (Parte A) y Frontend (Parte B) cumplen:
1. Los criterios del spec §6 (backend) y §B.6 (frontend) pasan.
2. Las validaciones V1-V11 (backend) y FV1-FV15 (frontend) pasan.
3. Coverage ≥80% en `backend/framework/` y `frontend/src/app/{services,components/widget-core}/`.
4. Documentación completa.
5. PR mergeado y deploy a `dev` (Container App + Static Web App) accesibles públicamente.
6. Snapshot único a `versions/v0.1.0/` con ambos artefactos.
