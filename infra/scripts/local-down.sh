#!/usr/bin/env bash
# =============================================================================
# local-down.sh — Detiene servicios locales (Postgres + Azurite).
# =============================================================================
#
# NO elimina los contenedores ni la data — solo los detiene.
# Para borrar: container delete <name> después de detener.
# =============================================================================

set -euo pipefail

GRN='\033[0;32m'; BLU='\033[0;34m'; NC='\033[0m'
log() { echo -e "${BLU}▸${NC} $*"; }
ok()  { echo -e "${GRN}✓${NC} $*"; }

for c in miluca-azurite; do
  if container ls -a --format json 2>/dev/null | python3 -c "
import json, sys
arr = json.load(sys.stdin)
for cnt in arr:
    cfg = cnt.get('configuration', {})
    if cfg.get('id') == '$c':
        if cnt.get('status') == 'running':
            print('running')
            break
" 2>/dev/null | grep -q running; then
    log "Deteniendo $c..."
    container stop "$c" >/dev/null
    ok "$c detenido"
  fi
done

# Postgres se deja corriendo (puede ser compartido con otras DBs)
echo
echo "Postgres se mantuvo corriendo (es compartido con otras DBs)."
echo "Para detenerlo: container stop <nombre-postgres-container>"
