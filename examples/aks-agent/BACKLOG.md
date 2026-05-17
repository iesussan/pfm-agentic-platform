# Backlog

## Multi-Agent Routing por URL

**Estado:** Propuesta  
**Prioridad:** Media  

---

### Descripción

El framework actual soporta un solo agente activo por deployment (configurado via
`AGENT_FACTORY`). Para escenarios donde un solo servidor debe servir múltiples
agentes simultáneamente, se necesita routing por URL prefix.

**Estrategia elegida:** Routing por URL prefix (`/agents/{agent_name}/conversations`).
Es explícito, cacheable, y compatible con API gateways sin configuración adicional.

---

### 1. Configuración — `AGENT_FACTORIES` (plural)

Se añade un nuevo setting `AGENT_FACTORIES` que acepta un JSON map `agent_name → factory_path`.
El setting actual `AGENT_FACTORY` (singular) sigue funcionando como fallback para deployments
de un solo agente.

```env
# Un solo agente (funciona como hoy, backward-compatible)
AGENT_FACTORY=assistants.aks_manager.agent:create_aks_manager

# Múltiples agentes (nuevo)
AGENT_FACTORIES='{
  "aks-manager": "assistants.aks_manager.agent:create_aks_manager",
  "loan-evaluator": "assistants.loan_evaluator.agent:create_loan_evaluator",
  "data-collector": "assistants.data_collector.agent:create_data_collector"
}'
```

**Regla de precedencia:** Si `AGENT_FACTORIES` está presente, `AGENT_FACTORY` se ignora.
Si solo `AGENT_FACTORY` está presente, se comporta como un map con una sola entrada bajo
la key `"default"`.

**Cambios en `framework/config.py`:**

```python
# Nuevo setting
agent_factories: str = ""  # JSON map, vacío = usar agent_factory singular

@property
def resolved_factories(self) -> dict[str, str]:
    """Resuelve el map final de agent_name → factory_path."""
    if self.agent_factories:
        return json.loads(self.agent_factories)
    return {"default": self.agent_factory}
```

---

### 2. Bootstrap — `AgentProvider.mount()` carga N factories

**Archivo:** `framework/core/bootstrap/providers/agent_provider.py`

**Estado actual:** `mount()` hace `load_callable(settings.agent_factory)` y guarda una sola
`_factory` en `state.agent_factory`.

**Cambios:**

```python
async def startup(self) -> HealthResult:
    # Validar TODAS las factories al arrancar (fail-fast)
    for name, path in settings.resolved_factories.items():
        user_factory = load_callable(path)
        validate_factory_signature(user_factory, min_params=2)
    ...

def mount(self, state) -> None:
    factories: dict[str, Callable] = {}
    for name, path in settings.resolved_factories.items():
        user_factory = load_callable(path)
        def _make_factory(uf=user_factory):
            def _factory(request, current_user):
                return uf(
                    request=request,
                    current_user=current_user,
                    context_providers=providers.agent_context_providers(current_user) if providers else None,
                    providers=providers,
                )
            return _factory
        factories[name] = _make_factory()

    state.agent_factories = factories          # dict[str, Callable]
    state.agent_factory = factories.get("default", next(iter(factories.values())))  # backward compat
```

---

### 3. Routing — Nuevo URL prefix `/agents/{agent_name}`

**Estructura de URLs propuesta:**

| Operación | URL actual (single-agent) | URL nueva (multi-agent) |
|---|---|---|
| Crear conversación | `POST /conversations` | `POST /agents/{agent_name}/conversations` |
| Listar conversaciones | `GET /conversations` | `GET /agents/{agent_name}/conversations` |
| Enviar mensaje | `POST /conversations/{id}/messages` | `POST /agents/{agent_name}/conversations/{id}/messages` |
| Listar mensajes | `GET /conversations/{id}/messages` | `GET /agents/{agent_name}/conversations/{id}/messages` |
| Health check | `GET /health` | `GET /health` (global, reporta todos) |
| Listar agentes | — | `GET /agents` (nuevo) |

**Retrocompatibilidad:** Las URLs sin prefix (`/conversations`) siguen funcionando y usan
el agente `"default"`.

---

### 4. Cambios en `conversation_router.py`

Este es el archivo con mayor impacto. **Todos los endpoints** necesitan conocer el `agent_name`.

**Archivo:** `framework/api/routers/conversation_router.py`

#### 4.1 El router recibe `agent_name` como path param

```python
router = APIRouter(
    prefix="/agents/{agent_name}/conversations",
    tags=["conversations"],
)
```

#### 4.2 Nueva dependency: `get_agent_by_name`

**Archivo:** `framework/api/dependencies.py`

```python
def get_agent_by_name(agent_name: str, request: Request, current_user: CurrentUserDep) -> Any:
    """Resuelve el agente correcto basándose en el path param."""
    factories = getattr(request.app.state, "agent_factories", {})
    factory = factories.get(agent_name)
    if factory is None:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_name}' not registered")
    return factory(request, current_user)
```

#### 4.3 `create_conversation` — guardar `agent_id` correcto

Actualmente `agent_id=agent.id` viene del objeto Agent del SDK. Con multi-agent, se debe
guardar el `agent_name` del path para que las búsquedas posteriores lo usen:

```python
@router.post("")
async def create_conversation(
    agent_name: str,       # ← nuevo path param (automático del prefix)
    payload: CreateMessageRequest,
    ...
):
    agent = get_agent_by_name(agent_name, request, current_user)
    session = agent.create_session()
    new_chat_session = Session(
        agent_id=agent_name,   # ← guardar el nombre lógico, no el ID interno del SDK
        session_id=session.session_id,
        ...
    )
```

#### 4.4 `list_conversations` — filtrar por `agent_name`

**Estado actual:** `GET /conversations` devuelve TODAS las conversaciones del usuario,
sin filtrar por agente. Usa `SessionCriteria(user_email=...)`.

**Cambio:** Filtrar por `agent_id` para que cada agente solo muestre sus conversaciones:

```python
@router.get("")
async def list_conversations(
    agent_name: str,
    session_repo: SessionProviderDep,
    current_user: CurrentUserDep,
    ...
):
    page = session_repo.find_all(
        SessionCriteria(
            limit=limit,
            offset=offset,
            user_email=current_user.email,
            agent_id=agent_name,              # ← NUEVO: filtro por agente
        )
    )
```

> **Nota:** `SessionCriteria` ya tiene el campo `agent_id: Optional[str]` — no requiere
> cambios en el modelo. Solo hay que asegurarse de que **todos los adapters** (file, postgres,
> cosmos, redis) lo usen en sus queries.

#### 4.5 `create_new_message` — validar que la sesión pertenece al agente

Actualmente solo valida `user_email`. Con multi-agent hay que validar también que la
conversación pertenece al agente del path:

```python
@router.post("/{conversation_id}/messages")
async def create_new_message(
    agent_name: str,
    conversation_id: str,
    ...
):
    database_session = session_repo.find_by_id(conversation_id)
    if not database_session:
        raise HTTPException(status_code=404, detail="Session not found")
    if database_session.user_email != current_user.email:
        raise HTTPException(status_code=403, detail="Not authorized")
    if database_session.agent_id != agent_name:           # ← NUEVO
        raise HTTPException(status_code=404, detail="Session not found for this agent")
    ...
```

#### 4.6 `list_messages` — misma validación de agente

```python
@router.get("/{conversation_id}/messages")
async def list_messages(agent_name: str, conversation_id: str, ...):
    ...
    if database_session.agent_id != agent_name:
        raise HTTPException(status_code=404, detail="Session not found for this agent")
```

---

### 5. Cambios en el persistence layer

#### 5.1 Adapters — respetar `agent_id` en queries

Revisar que los 4 adapters (file, postgres, cosmos, redis) filtren por `agent_id`
cuando `SessionCriteria.agent_id` no es `None`. Actualmente el campo existe en el
criteria pero puede que no todos los adapters lo apliquen.

**Archivos a revisar:**
- `framework/history_provider/adapters/file_storage_adapter.py`
- `framework/history_provider/adapters/postgres_storage_adapter.py`
- `framework/history_provider/adapters/cosmos_storage_adapter.py`
- `framework/history_provider/adapters/redis_storage_adapter.py`

#### 5.2 Índices (postgres/cosmos)

- **Postgres:** Crear índice compuesto `(user_email, agent_id)` para `list_conversations`
- **Cosmos:** Si se usa `agent_id` como partition key alternativa, documentar la estrategia

---

### 6. Nuevo endpoint: `GET /agents`

Lista los agentes disponibles en el deployment:

```python
@router.get("/agents")
async def list_agents(request: Request):
    factories = getattr(request.app.state, "agent_factories", {})
    return {"agents": list(factories.keys())}
```

---

### 7. Health check — reportar por agente

**Archivo:** `framework/api/routers/health_router.py`

El health check actual reporta un solo agente. Con multi-agent:

```json
{
  "status": "healthy",
  "agents": {
    "aks-manager": {"status": "ok", "factory": "assistants.aks_manager.agent:create_aks_manager"},
    "loan-evaluator": {"status": "ok", "factory": "assistants.loan_evaluator.agent:create_loan_evaluator"}
  }
}
```

---

### 8. Resumen de archivos impactados

| Archivo | Tipo de cambio |
|---|---|
| `framework/config.py` | Nuevo setting `agent_factories`, property `resolved_factories` |
| `framework/core/bootstrap/providers/agent_provider.py` | `mount()` carga N factories, valida todas en `startup()` |
| `framework/api/dependencies.py` | Nueva dep `get_agent_by_name`, mantener `get_agent` para compat |
| `framework/api/routers/conversation_router.py` | Nuevo prefix, filtro por `agent_name` en list/create/messages |
| `framework/api/routers/health_router.py` | Reportar estado por agente |
| `framework/api/server.py` | Montar router multi-agent + router legacy |
| `framework/history_provider/adapters/*.py` | Asegurar filtro por `agent_id` en queries |
| (nuevo) `framework/api/routers/agents_router.py` | Endpoint `GET /agents` |

---

### 9. Plan de migración

1. **Fase A — Sin romper nada:** Añadir `AGENT_FACTORIES` como setting opcional. Si no está
   presente, todo funciona exactamente como hoy.
2. **Fase B — Registrar múltiples factories:** `AgentProvider` carga el map y monta en
   `state.agent_factories`. `state.agent_factory` sigue existiendo para compat.
3. **Fase C — Nuevo router:** Montar `/agents/{agent_name}/conversations` junto al
   `/conversations` existente. Ambos funcionan simultáneamente.
4. **Fase D — Filtros en persistence:** Asegurar que todos los adapters filtren por `agent_id`.
5. **Fase E — Deprecar ruta legacy:** Marcar `/conversations` como deprecated en OpenAPI,
   apuntando a `/agents/default/conversations`.
