# `/FEATURES` — miluca

Cada subdirectorio es un feature autónomo y versionado siguiendo
[`.github/copilot-instructions.md`](../.github/copilot-instructions.md).

## Producto: miluca

PFM agéntico para usuarios peruanos. Dominio: **miluca.pe**.
Foco MVP: análisis de tarjetas de crédito **BCP Visa**.

---

## Roadmap de features

### Fase 1 — MVP ennviable (orden estricto secuencial)

```
analisis-pdf-bcp-visa
        │  depends_on
        ▼
   gestion-pdfs ──▶ auth-oauth ──▶ framework-base ──▶ infra-base
```

| # | Feature | Capability | Estado |
|---|---|---|---|
| 1 | [`infra-base`](./infra-base/) | "La plataforma corre en Azure con observabilidad, secrets y CI/CD" | spec/plan/tasks **draft @ v0.1.0** |
| 2 | [`framework-base`](./framework-base/) | "Esqueleto FastAPI con lifespan + bootstrap registry + provider abstractions + storage adapters + dynamic loader + WidgetRegistry" | spec/plan/tasks **draft @ v0.1.0** |
| 3 | [`auth-oauth`](./auth-oauth/) | "El usuario inicia sesión con Google u Outlook y obtiene una sesión segura" | pendiente |
| 4 | [`gestion-pdfs`](./gestion-pdfs/) | "El usuario sube, lista y elimina sus estados de cuenta" | pendiente |
| 5 | [`analisis-pdf-bcp-visa`](./analisis-pdf-bcp-visa/) | "Sube tu PDF BCP Visa, obtén análisis mensual: categorización, hormigas, suscripciones, recomendaciones" | pendiente |

**Hito ennviable**: con 1-5 completos hay producto demoble end-to-end con un PDF real.

### Fase 2 — Profundidad y conversación

| Feature | Capability |
|---|---|
| `analisis-multimes` | Patrones reales con N meses cargados: suscripciones confirmadas, hormigas sostenidas, tendencias |
| `chat-financiero` | "Luca": ChatAgent conversacional sobre los análisis cacheados (activa providers `conversation`, `context`, `compaction` ya disponibles en framework-base) |

### Fase 3 — Diferida

- `analisis-pdf-otros-bancos` (Interbank, BBVA, Diners)
- `presupuestos`
- `notificaciones` (PWA push + email)

---

## Stack técnico (locked)

| Capa | Decisión |
|---|---|
| Frontend | **Angular 21 standalone, zoneless** (`provideZonelessChangeDetection`) PWA mobile-first → Azure Static Web Apps. **Tailwind CSS v4** + `@tailwindcss/typography` + `ngx-markdown` + `marked` + `prismjs` + `@fortawesome/fontawesome-free`. **`@azure/msal-angular@4`** para Outlook; Google OAuth web flow sin SDK. Bundle budgets 500kB warning / 1MB error. |
| Backend | **Python 3.13** + FastAPI (`APIRouter` + DI) + **Microsoft Agent Framework 1.2.2** + `agent-framework-azure-ai` → Azure Container Apps |
| LLM | Azure OpenAI vía Microsoft Foundry: `gpt-5.4@2026-03-05` (reasoning) + `gpt-5.4-mini` (tareas mecánicas) |
| Datos | Azure Database for PostgreSQL Flexible Server (Entra ID passwordless, RLS, JSONB) + Azure Blob Storage privado |
| Drivers DB | `psycopg[binary]>=3.1` (sync) envuelto en `asyncio.to_thread`; `sqlalchemy>=2.0` + `alembic` solo para migrations |
| Async | Server-Sent Events (SSE) — headers `X-Accel-Buffering: no`, `Cache-Control: no-cache` |
| Auth | OAuth Google + Microsoft (Outlook). JWT firmado por backend. `fastapi-azure-auth` para Entra. |
| IaC | **Terraform** (no Bicep) |
| Observabilidad | OpenTelemetry GenAI → Application Insights + Foundry Continuous Evaluation |
| Logging | `structlog` con OTel correlation auto (trace_id/span_id) |
| Config | `pydantic-settings` (`Settings` frozen, `lru_cache`, fail-fast) |
| Migrations | Alembic + auto-migrate en lifespan (flag) |
| Secretos | Azure Key Vault, accedido por Managed Identity |

## Patrones adoptados desde proyectos de referencia

`framework-base` porta y adapta patrones de **dos proyectos de referencia**:

### Desde `examples/aks-agent` (backend Python, `agent-framework==1.1.0`)

1. **Application Factory + Lifespan + BootRegistry** — bootstrap orquestado, fail-fast con detalle.
2. **BaseProvider ABC** (`startup → HealthResult`, `shutdown`, `mount(state)`) — contrato uniforme para Postgres, Blob, Foundry, Credential, Workflow.
3. **Loader pattern** (`module:function` strings) — `WORKFLOW_FACTORIES` map y `AUTH_RESOLVER` cargados dinámicamente vía `importlib`.
4. **Protocol contracts** runtime-checkable para callables dinámicos.
5. **Settings con pydantic-settings** frozen + lru_cache + diagnóstico fail-fast.
6. **ProviderRegistry** con `_ENTITY_MAP` declarativo y `_BACKEND_BUILDERS` switchable (file/postgres/cosmos/redis).
7. **StorageAdapter[T, Criteria] interface** sync envuelto con `asyncio.to_thread`.
8. **Generic criteria helpers** vía reflexión sobre `dataclass.fields`.
9. **CheckPointProvider** extiende `agent_framework.CheckpointStorage` — clave para resumir Workflow tras fallo.
10. **WidgetRegistry** — JSON externo mapea `function_result.<tool>` / `mcp_server_tool_result.<tool>` → componente Angular específico.
11. **Health Check k8s-style** — `/health/{liveness,readiness,startup}`.
12. **Structured logging** con OTel correlation auto.
13. **Auto-migrate en lifespan** (con flag).
14. **Background task pattern** (`set` global + `done_callback` discard).
15. **Headers SSE seguros para proxies/CDN** (`X-Accel-Buffering: no`).
16. **`_require()` helper** en dependencies (503 vs `NoneType`).
17. **`Annotated[T, Depends(...)]` type aliases** para signatures limpias.
18. **Health probe con `latency_ms`** por provider.
19. **Tool factory closure pattern** (session_id baked-in, LLM solo ve params del negocio).
20. **PhaseRelayExecutor** para multi-stage Workflows que evita HTTP 400 de Foundry por consecutive assistant messages (adopción condicional).
21. **SYSTEM_PROMPT.md** por nodo del Workflow (Markdown en disco, versionables).
22. **Auth resolver dinámico** (Google/Outlook/internal vía env var).

Patrones **deferidos** a Fase 2 (ya disponibles en `framework-base`, desactivados por flag): `MCPProvider`, `ConversationProvider`, `ContextProvider`, `CompactionProvider`, `SessionProvider`, `SkillsProvider`.

### Desde `examples/web-ui` (frontend Angular 20.3.16, generative UI)

1. **`bootstrapApplication` + `appConfig`** con providers funcionales.
2. **`provideZonelessChangeDetection`** — sin zone.js, signals como única reactividad.
3. **`changeDetection: OnPush`** + signals + `computed()` + `inject()` + `input()`/`output()` functions en TODOS los componentes.
4. **Lazy loading por ruta** con `loadComponent`.
5. **Tailwind CSS v4** CSS-first config + `@tailwindcss/typography` para Markdown.
6. **`ngx-markdown` + `marked` + `prismjs`** para recomendaciones y resumen ejecutivo en Markdown.
7. **`@azure/msal-angular@4`** factories (`MSALInstanceFactory`, `MSALGuardConfigFactory`, `MSALInterceptorConfigFactory`).
8. **`provideAppInitializer(() => authService.initialize())`** — bloquea bootstrap hasta auth listo.
9. **`AuthService` unificado** con signals (`userState`, `msalInitialized`, `isAuthenticated` computed); `UserAccount` interface; `fetchUserPhoto`; `acquireTokenSilent` con `InteractionRequiredAuthError` fallback.
10. **`authInterceptor` funcional** + **`authGuard` funcional**.
11. **`SessionCacheService<T>`** localStorage por user para cachear `MonthlyAnalysis` entre navegaciones.
12. **`registerCache(cache)`** en AuthService → todos los cachés se limpian en logout.
13. **`WidgetRegistry`** Angular (Map<string, Type<BaseWidget>>) — par perfecto del backend `widget_registry.py`.
14. **`BaseWidget<T>`** abstract con `input.required<WidgetConfig<T>>`, `expanded`, `widgetAction` output.
15. **`WidgetFactory` + `WidgetOutlet` + `WidgetExpandModal`** con `ViewContainerRef.createComponent` y `effect()`.
16. **`provideWidgets()`** con `provideAppInitializer` para registro al boot.
17. **`<widget-showcase>` page** para QA visual de widgets.
18. **SSE consumer manual** con `fetch()` + `ReadableStream` + `TextDecoder` + `AbortController` (NO `EventSource`, porque no soporta POST + Authorization).
19. **`SseEvent` discriminated union** tipada (mapea a `simplify_content` del backend).
20. **`ApplicationEventRegistry`** pub/sub con `Subject<ApplicationEvent>`.
21. **Layout responsivo con sidebar colapsable** (`drawerOpen = signal(matchMedia.matches)`); cleanup vía `destroyRef.onDestroy`.
22. **`OnboardingService`** + `OnboardingOverlay` + `data-onboarding="X"` selectors declarativos para tours.
23. **`afterNextRender()`** para timing de tours.
24. **`staticwebapp.config.json`** con SPA fallback + `cache-control: no-cache` + `responseOverrides 404→200`.
25. **Bundle budgets** 500kB warning / 1MB error.

Patrones **deferidos** del frontend a Fase 2: `i18n` (Angular `@angular/localize`), `assistantMessage` action handling (chat conversacional), `accounts.service.ts` (token-based fallback — descartado, vamos solo OAuth).

### Desde `examples/infra` (Terraform Azure con AVM, multi-env)

`infra-base` adopta los siguientes patrones del proyecto Terraform real:

1. **Root module flat** (no `envs/{dev,prod}/main.tf` separados): un solo directorio con `*.tf` files.
2. **Multi-environment via `environment/{dev,prod}.tfvars`** + **`backend/{dev,prod}.backend.hcl`** separados (no Terraform Workspaces).
3. **Azure Verified Modules (AVM)** como default; módulo local solo cuando aporta abstracción específica.
4. Pattern **"create OR import existing"** con `count = var.X_exists ? 0 : 1` + `data` source para idempotencia con infra externa.
5. **`random_string.suffix`** one-time-only persistido en state para evitar reservas Azure tras delete.
6. **`local.prefix`** + **`local.base_tags`** centralizados.
7. **Variables con `validation { condition / error_message }`** fail-fast en plan.
8. **Map de feature flags** con `enabled` + conditional resource via `count = try(var.X.enabled, false) ? 1 : 0`.
9. **Map de role assignments dinámicos** con `merge([for x in y: { ... } ]...)` flatten para RBAC granular.
10. **`scripts/infra-deploy.sh`** con `clean/plan/apply` modes + `--verbose` (`TF_LOG=DEBUG`) + confirmación interactiva.
11. **`scripts/get_psql_token.sh`** para token Entra ID hacia Postgres.
12. **`.gitignore`** específico Terraform.
13. **`outputs.tf`** estructurado con FQDNs, IDs, references.
14. **`depends_on` explícito** en role assignments donde el grafo implícito no es suficiente.
15. **GitHub OIDC + federated credentials** (no service principal con secret).

#### AVMs aplicables a miluca (catálogo)

`Azure/avm-res-managedidentity-userassignedidentity` · `Azure/avm-res-operationalinsights-workspace` · `Azure/avm-res-insights-component` · `Azure/avm-res-keyvault-vault` · `Azure/avm-res-storage-storageaccount` · `Azure/avm-res-containerregistry-registry` · `Azure/avm-res-app-managedenvironment` · `Azure/avm-res-app-containerapp` · `Azure/avm-res-web-staticsite` · `Azure/avm-res-dbforpostgresql-flexibleserver`. Foundry Hub/Project: `azapi_resource` (sin AVM dedicado aún).

#### Patrones del ejemplo NO adoptados en miluca

AKS + Helm + kubectl providers · Azure Managed Grafana + Prometheus DCR · Redis + MSSQL · Private DNS Zones + Private Endpoints (diferido a v0.2.0) · Azure VNet + multi-NSG architecture · Istio Service Mesh.

#### Cambio mayor

Mi plan original proponía `infra/envs/{dev,prod}/main.tf` con módulos compartidos. **Cambiado a estructura plana** según `examples/infra/`. Documentado en `infra-base/CHANGELOG.md` y plan maestro §12.

## Arquitectura agéntica (Fase 1)

Workflow MAF determinístico de 5 nodos (`WorkflowBuilder` de `agent-framework`):

```
PDF (Blob) ──▶ [1] Extractor          (pdfplumber, sin LLM)        → List[Transaction]
              [2] Normalizer         (gpt-5.4-mini)               → merchant limpio
              [3] Categorizer        (gpt-5.4-mini, batch)        → categoría L1 + L2
              [4] PatternDetector    (gpt-5.4 + reglas)           → hormigas, candidatos a suscripción, anomalías
              [5] Advisor            (gpt-5.4)                    → recomendaciones accionables
              ──▶ MonthlyAnalysis (Pydantic / JSONB cache)
```

Cada nodo emite eventos SSE; el frontend los renderiza con componentes Angular específicos vía `WidgetRegistry`. Markdown solo para narrativa.

`CheckPointProvider` persiste `WorkflowCheckpoint` por nodo. Falla en nodo 3 → reanuda en nodo 3 sin reparseaar.

## Categorías Nivel 1 (cerradas)

`Alimentación · Restaurantes · Salud · Bienestar · Transporte · Suscripciones · Viajes · Hogar y servicios · Compras · Entretenimiento · Educación · Cargos bancarios · Otros`

Cada transacción lleva además una **subcategoría libre Nivel 2** emitida por el LLM (drill-down, chip filtrable, no se agrega a charts globales).

## SLA

| Escenario | Target |
|---|---|
| Cache HIT | < 500 ms |
| TTFB en cualquier endpoint | < 500 ms |
| Cache MISS — primer dato útil vía SSE | < 3 s |
| Cache MISS — cómputo completo (mensual) | 8-15 s |
| Cache MISS — cómputo completo (agregado) | 15-25 s |

UX: skeletons + reveal progresivo conforme cada nodo del Workflow emite eventos.
