# Getting Started — Crear un agente y conectarlo al framework

Esta guía muestra paso a paso cómo crear un **nuevo agente** usando el
framework y registrarlo como entry point. Usaremos un `weather_assistant`
como ejemplo.

---

## 1. Crear la carpeta del agente

Cada agente vive en su propio directorio dentro de `src/assistants/`:

```
src/assistants/weather_assistant/
├── __init__.py
├── agent.py
└── SYSTEM_PROMPT.md
```

```bash
mkdir -p src/assistants/weather_assistant
touch src/assistants/weather_assistant/__init__.py
```

---

## 2. Escribir el system prompt

Crea `src/assistants/weather_assistant/SYSTEM_PROMPT.md` con las instrucciones
del agente:

```markdown
# Weather Assistant

## ROL
Eres un asistente de clima que proporciona información meteorológica
actualizada para cualquier ciudad del mundo.

## RESPONSABILIDADES
- Consultar el clima actual de una ciudad usando las tools disponibles.
- Presentar la información de forma clara: temperatura, humedad, condiciones.
- Si no tienes tools de clima disponibles, indica que no puedes obtener datos en tiempo real.
```

---

## 3. Definir tools (opcional)

Si tu agente necesita tools propias, créalas usando el decorador `@tool` de
`agent_framework`:

```python
# src/assistants/weather_assistant/tools.py
from __future__ import annotations

from agent_framework import tool


@tool
def get_current_weather(city: str) -> str:
    """Obtiene el clima actual de una ciudad.

    Args:
        city: Nombre de la ciudad (ej. "Lima", "Bogotá").
    """
    # Tu lógica aquí (llamada a API externa, etc.)
    return f"El clima en {city}: 22°C, parcialmente nublado, humedad 65%"
```

---

## 4. Crear la factory del agente

Este es el archivo central: `src/assistants/weather_assistant/agent.py`.

La función factory **debe** aceptar al menos dos parámetros posicionales
(`request`, `current_user`). El framework le pasa adicionalmente
`context_providers` y `providers`.

```python
# src/assistants/weather_assistant/agent.py
from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_framework import Agent
from fastapi import Request

from framework.agent_factory import build_agent, create_client
from framework.history_provider.registry import ProviderRegistry

_SYSTEM_PROMPT = Path(__file__).parent / "SYSTEM_PROMPT.md"


def create_weather_assistant(
    request: Request,
    current_user: Any = None,
    context_providers: list[Any] | None = None,
    providers: ProviderRegistry | None = None,
) -> Agent:
    """Factory que crea el Weather Assistant."""
    client = create_client()
    instructions = _SYSTEM_PROMPT.read_text(encoding="utf-8")

    # Tools locales del agente
    from assistants.weather_assistant.tools import get_current_weather

    tools: list = [get_current_weather]

    # (Opcional) agregar tools MCP si están configuradas
    # registry = request.app.state.mcp_registry
    # mcp_tool = registry.get("weather-mcp-server")
    # if mcp_tool is not None:
    #     tools.append(mcp_tool)

    return build_agent(
        client=client,
        name="WeatherAssistant",
        description="Asistente de información meteorológica",
        instructions=instructions,
        tools=tools,
        context_providers=context_providers or [],
    )
```

### Anatomía de la factory

| Parámetro | Qué recibe | Uso típico |
|---|---|---|
| `request` | El `Request` de FastAPI | Acceder a headers, `app.state.mcp_registry`, etc. |
| `current_user` | Usuario autenticado (`CurrentUser`) | Personalizar el agente según el usuario |
| `context_providers` | Lista de context providers del framework | Historial, preferencias, checkpoints |
| `providers` | `ProviderRegistry` (session, conversation, etc.) | Acceso a providers de persistencia |

### Utilidades de `framework.agent_factory`

| Función | Qué hace |
|---|---|
| `create_client(credential=None)` | Crea un `FoundryChatClient` conectado a Azure AI Foundry usando la config de `.env` |
| `build_agent(client, name, description, instructions, tools, ...)` | Construye el `Agent` con history provider, skills discovery, y context providers |
| `load_system_prompt(agent_dir)` | Carga `SYSTEM_PROMPT.md` desde un directorio dado |

---

## 5. Conectar el agente al framework

Edita `AGENT_FACTORY` en tu archivo `src/.env`:

```dotenv
AGENT_FACTORY=assistants.weather_assistant.agent:create_weather_assistant
```

El formato es `modulo.ruta:nombre_funcion` — el framework usa `importlib` para
importar dinámicamente el módulo y extraer la función.

**Eso es todo.** No necesitas tocar ningún archivo del framework.

---

## 6. Arrancar el servidor

```bash
cd src
uv run python main.py
```

Al iniciar, el framework:

1. Lee `AGENT_FACTORY` de la configuración
2. Importa dinámicamente `assistants.weather_assistant.agent`
3. Valida que `create_weather_assistant` existe y tiene la firma correcta
4. Si algo falla, el server **no arranca** y muestra el error exacto (fail-fast)

Una vez arriba, tu agente responde en los endpoints existentes:

```
POST /conversations              → Crear sesión
POST /conversations/{id}/stream  → Enviar mensaje (SSE)
GET  /health                     → Health check
```

---

## 7. Verificar

```bash
# Health check
curl http://localhost:8000/health

# Crear sesión y enviar mensaje
curl -X POST http://localhost:8000/conversations \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test-user"}'

curl -X POST http://localhost:8000/conversations/{session_id}/stream \
  -H "Content-Type: application/json" \
  -d '{"message": "¿Cómo está el clima en Lima?"}' \
  --no-buffer
```

---

## Resumen

| Paso | Acción | Archivos |
|------|--------|----------|
| 1 | Crear directorio del agente | `assistants/weather_assistant/` |
| 2 | Escribir system prompt | `SYSTEM_PROMPT.md` |
| 3 | Definir tools (opcional) | `tools.py` |
| 4 | Crear función factory | `agent.py` con `create_weather_assistant()` |
| 5 | Apuntar `AGENT_FACTORY` en `.env` | Solo cambiar una línea |
| 6 | Arrancar `uv run python main.py` | Cero cambios en framework |

Para cambiar entre agentes solo necesitas modificar una variable de entorno:

```dotenv
# AKS Manager
AGENT_FACTORY=assistants.aks_manager.agent:create_aks_manager

# Weather Assistant
AGENT_FACTORY=assistants.weather_assistant.agent:create_weather_assistant

# Loan Evaluator
AGENT_FACTORY=assistants.loan_evaluator.agent:create_loan_evaluator
```
