#!/usr/bin/env bash
# =============================================================================
# local-up.sh — Levanta servicios locales para desarrollo de miluca
# =============================================================================
#
# Usa Apple Container Runtime (`container`), NO Docker.
#
# Servicios:
#   1. Postgres (instancia existente `postgres-18` o crea `miluca-postgres`)
#   2. Azurite (Blob emulator) en `miluca-azurite`
#
# El backend miluca tiene su propio user `miluca` y db `miluca` dentro del
# contenedor postgres existente — no toca otras DBs (e.g. `openley`).
#
# Servicios remotos NO incluidos (se acceden vía az CLI / DefaultAzureCredential):
#   - Azure AI Foundry / Azure OpenAI
# =============================================================================

set -euo pipefail

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[1;33m'; BLU='\033[0;34m'; NC='\033[0m'
log()  { echo -e "${BLU}▸${NC} $*"; }
ok()   { echo -e "${GRN}✓${NC} $*"; }
warn() { echo -e "${YEL}⚠${NC} $*"; }
err()  { echo -e "${RED}✗${NC} $*" >&2; }

command -v container >/dev/null || { err "Apple Container Runtime no encontrado. Instala con: brew install --cask container"; exit 1; }

# -----------------------------------------------------------------------------
# 1. Postgres
# -----------------------------------------------------------------------------
log "Verificando Postgres..."

PG_CONTAINER=""
PG_PASS=""

# Buscar contenedor postgres existente (cualquier nombre)
EXISTING_PG=$(container ls -a --format json 2>/dev/null | python3 -c "
import json, sys
try:
    arr = json.load(sys.stdin)
    for c in arr:
        cfg = c.get('configuration', {})
        img = cfg.get('image', {}).get('reference', '')
        if 'postgres' in img.lower():
            print(c.get('configuration', {}).get('id', ''))
            break
except Exception:
    pass
" || true)

if [[ -n "$EXISTING_PG" ]]; then
  PG_CONTAINER="$EXISTING_PG"
  STATE=$(container ls -a --format json 2>/dev/null | python3 -c "
import json, sys
arr = json.load(sys.stdin)
for c in arr:
    cfg = c.get('configuration', {})
    if cfg.get('id') == '$PG_CONTAINER':
        print(c.get('status', ''))
        break
" || true)
  if [[ "$STATE" != "running" ]]; then
    log "Iniciando $PG_CONTAINER..."
    container start "$PG_CONTAINER" >/dev/null
    sleep 3
  fi
  ok "Postgres container '$PG_CONTAINER' running"
else
  log "Creando contenedor miluca-postgres..."
  PG_CONTAINER="miluca-postgres"
  container run -d --name "$PG_CONTAINER" \
    -p 5432:5432 \
    -e POSTGRES_PASSWORD=Casa1234! \
    -e POSTGRES_DB=postgres \
    docker.io/library/postgres:17-alpine >/dev/null
  sleep 5
  ok "Postgres container '$PG_CONTAINER' creado y running"
fi

# Esperar a que Postgres responda (max 30s)
log "Esperando Postgres en localhost:5432..."
for i in $(seq 1 30); do
  if PGPASSWORD=Casa1234! python3 -c "
import psycopg
try:
    psycopg.connect('postgresql://postgres:Casa1234!@localhost:5432/postgres', connect_timeout=2).close()
    print('ok')
except Exception as e:
    raise SystemExit(1)
" 2>/dev/null | grep -q ok; then
    ok "Postgres responde"
    break
  fi
  if [[ $i -eq 30 ]]; then
    err "Postgres no responde tras 30s. Revisa: container logs $PG_CONTAINER"
    exit 1
  fi
  sleep 1
done

# Crear user + db miluca si no existen
log "Inicializando user/db miluca..."
python3 -c "
import psycopg, sys, os
ADMIN_PASS = os.getenv('MILUCA_PG_ADMIN_PASS', 'Casa1234!')
admin_dsn = f'postgresql://postgres:{ADMIN_PASS}@localhost:5432/postgres'
try:
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(\"SELECT 1 FROM pg_roles WHERE rolname = 'miluca'\")
            if not cur.fetchone():
                cur.execute(\"CREATE USER miluca WITH PASSWORD 'milucalocal' CREATEDB\")
                print('user miluca creado', file=sys.stderr)
            cur.execute(\"SELECT 1 FROM pg_database WHERE datname = 'miluca'\")
            if not cur.fetchone():
                cur.execute('CREATE DATABASE miluca OWNER miluca')
                print('db miluca creada', file=sys.stderr)
            cur.execute('GRANT ALL PRIVILEGES ON DATABASE miluca TO miluca')

    # Habilitar extensiones (requiere superuser; conectamos como postgres a miluca)
    miluca_admin_dsn = f'postgresql://postgres:{ADMIN_PASS}@localhost:5432/miluca'
    with psycopg.connect(miluca_admin_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            for ext in ('pg_trgm', 'citext', 'pgcrypto'):
                cur.execute(f'CREATE EXTENSION IF NOT EXISTS {ext}')
                print(f'extension {ext}', file=sys.stderr)
            # Para que la suite de tests pueda crear roles ad-hoc (RLS tests).
            cur.execute(\"ALTER ROLE miluca CREATEROLE\")
            print('granted CREATEROLE to miluca', file=sys.stderr)
except Exception as e:
    print(f'ERROR: {e}', file=sys.stderr)
    raise
"
ok "User/DB miluca + extensiones listas"

# -----------------------------------------------------------------------------
# 2. Azurite
# -----------------------------------------------------------------------------
log "Verificando Azurite..."

AZURITE_STATE=$(container ls -a --format json 2>/dev/null | python3 -c "
import json, sys
arr = json.load(sys.stdin)
for c in arr:
    if c.get('configuration', {}).get('id') == 'miluca-azurite':
        print(c.get('status', ''))
        break
" || true)

if [[ "$AZURITE_STATE" == "running" ]]; then
  ok "Azurite ya running"
elif [[ -n "$AZURITE_STATE" ]]; then
  log "Iniciando miluca-azurite..."
  container start miluca-azurite >/dev/null
  sleep 3
  ok "Azurite running"
else
  log "Creando contenedor miluca-azurite..."
  container run -d --name miluca-azurite \
    -p 10000:10000 \
    mcr.microsoft.com/azure-storage/azurite \
    azurite-blob --blobHost 0.0.0.0 --blobPort 10000 --skipApiVersionCheck >/dev/null
  sleep 3
  ok "Azurite creado y running"
fi

# Verificar Azurite responde
if curl -sS --max-time 3 -o /dev/null -w "%{http_code}" "http://127.0.0.1:10000/devstoreaccount1?comp=list" | grep -qE "^(200|403)$"; then
  ok "Azurite responde en http://127.0.0.1:10000"
else
  warn "Azurite no respondió a check rápido — revisa: container logs miluca-azurite"
fi

# -----------------------------------------------------------------------------
# Listo
# -----------------------------------------------------------------------------
echo
echo -e "${GRN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GRN}║              Servicios locales listos                        ║${NC}"
echo -e "${GRN}╚══════════════════════════════════════════════════════════════╝${NC}"
echo
echo "Postgres: postgresql://miluca:milucalocal@localhost:5432/miluca"
echo "Azurite:  http://127.0.0.1:10000/devstoreaccount1"
echo
echo "Próximos pasos:"
echo "  cd backend"
echo "  uv sync                              # primera vez"
echo "  cd src && uv run python main.py     # arranca el backend"
echo
echo "Para apagar: ./infra/scripts/local-down.sh"
