# `backend/` — miluca · `framework-base@v0.1.0`

Backend Python 3.13 + FastAPI + Microsoft Agent Framework 1.2.2.

> Spec/plan/tasks de este feature: [`/FEATURES/framework-base/`](../FEATURES/framework-base/)

## Quickstart local

### 1. Pre-requisitos

- Python 3.13 (con GIL, no free-threaded)
- [uv](https://docs.astral.sh/uv/) para dependency management
- **Apple Container Runtime** (`container` CLI) — NO Docker. Instala con `brew install --cask container`.
- `az login` activo (para acceder a Foundry remoto via `AzureCliCredential`)

### 2. Servicios locales (Apple Container Runtime)

El proyecto usa **`container`** (Apple Container Runtime) — NO Docker.

```bash
./infra/scripts/local-up.sh
```

Esto:
- Detecta o crea un contenedor Postgres (preserva tus DBs existentes; solo añade `miluca` user + db).
- Habilita extensiones `pg_trgm`, `citext`, `pgcrypto` en la DB `miluca`.
- Crea/inicia el contenedor `miluca-azurite` (Blob emulator) en `localhost:10000`.

Para apagar:

```bash
./infra/scripts/local-down.sh
```

Endpoints locales:
- **Postgres** en `localhost:5432` (db `miluca`, user `miluca`, password `milucalocal`)
- **Azurite** en `localhost:10000` (Blob emulator)

### 3. Configuración

```bash
cp config/sample.toml config/local.toml
# Editar config/local.toml con tu Foundry endpoint y tus OAuth client IDs
# (los valores de [foundry], [auth.google], [auth.microsoft])
```

### 4. Instalar dependencias del backend

```bash
cd backend
uv sync
```

### 5. Correr el backend

```bash
uv run python src/main.py
```

Endpoints disponibles:
- `GET /health/liveness`
- `GET /health/readiness`
- `GET /health/startup`
- `GET /workflows`
- `POST /workflows/echo`

### 6. Tests

```bash
uv run pytest --cov=framework --cov-report=term-missing
```

### 7. Lint / format

```bash
uv run ruff check .
uv run ruff format .
```

## Estructura

```
backend/
├── pyproject.toml         # Python 3.13, agent-framework==1.2.2, FastAPI, ...
├── alembic.ini
├── alembic/versions/      # 001_checkpoints, 002_phase2_tables, ...
├── src/
│   ├── main.py
│   ├── framework/         # ← framework-base feature
│   │   ├── api/
│   │   ├── core/bootstrap/
│   │   ├── history_provider/
│   │   ├── database/
│   │   ├── utils/
│   │   ├── config.py
│   │   ├── contracts.py
│   │   ├── loader.py
│   │   ├── widget_registry.py
│   │   └── workflow_factory.py
│   ├── workflows/
│   │   └── echo/          # smoke test workflow
│   └── tools/
└── tests/
    ├── unit/
    └── integration/
```

## Configuración

Ver [`/config/sample.toml`](../config/sample.toml) para todas las secciones disponibles.

Override de claves específicas via env vars:

```bash
export MILUCA_API__PORT=8001
export MILUCA_FOUNDRY__PROJECT_ENDPOINT="https://other.example.com"
```

Path del archivo de config:

```bash
export MILUCA_CONFIG_PATH=/ruta/a/otro.toml
```
