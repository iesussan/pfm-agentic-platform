#!/usr/bin/env bash
# =============================================================================
# setup_oauth.sh — End-to-end App Registration para auth-oauth@v0.1.0
# =============================================================================
#
# Crea/recupera App Registrations OAuth para miluca y escribe valores a
# config/local.toml.
#
# Microsoft (Outlook): full automation con `az ad app create` + `az rest PATCH`
# (Microsoft Graph) para registrar redirects SPA — cliente público con PKCE
# vía MSAL Angular client-side (NO requiere client_secret).
#
# Google: semi-automation. Imprime URL pre-rellenada del Cloud Console y guía
# al usuario por consola para crear OAuth 2.0 Client tipo Web (Google requiere
# client_secret incluso con PKCE para Web app type).
#
# Uso:
#   ./setup_oauth.sh                      # local environment, defaults
#   ENVIRONMENT=dev ./setup_oauth.sh
#
# Variables configurables:
#   ENVIRONMENT          (default: local)              local | dev | prod
#   REDIRECT_HOST        (default: http://localhost:4200)
#   PROD_REDIRECT_HOST   (default: https://miluca.pe)
#   MILUCA_TOML_PATH     (default: ../../config/local.toml relative al script)
#   APP_DISPLAY_PREFIX   (default: miluca-spa)
#   GOOGLE_PROJECT_ID    (default: vacío — usuario escoge en consola)
#
# Pre-requisitos:
#   - az CLI instalado + `az login` activo
#   - Permisos para crear App Registrations en Entra ID
#   - openssl (para suffix random + JWT signing key)
#   - python3 (para escribir TOML preservando formato)
#
# Idempotencia:
#   - Si ya existe App Registration con display_name exacto, se reutiliza.
#   - Si jwt_signing_key ya está configurado y no es el placeholder, se mantiene.
#
# =============================================================================

set -euo pipefail

# -----------------------------------------------------------------------------
# Defaults
# -----------------------------------------------------------------------------
ENVIRONMENT="${ENVIRONMENT:-local}"
REDIRECT_HOST="${REDIRECT_HOST:-http://localhost:4200}"
PROD_REDIRECT_HOST="${PROD_REDIRECT_HOST:-https://miluca.pe}"
APP_DISPLAY_PREFIX="${APP_DISPLAY_PREFIX:-miluca-spa}"
GOOGLE_PROJECT_ID="${GOOGLE_PROJECT_ID:-}"

# Resolver path absoluto al config TOML (default: ../../config/local.toml)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_TOML="${SCRIPT_DIR}/../../config/local.toml"
MILUCA_TOML_PATH="${MILUCA_TOML_PATH:-$DEFAULT_TOML}"

# -----------------------------------------------------------------------------
# Colors
# -----------------------------------------------------------------------------
RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[1;33m'; BLU='\033[0;34m'; NC='\033[0m'
log()  { echo -e "${BLU}▸${NC} $*"; }
ok()   { echo -e "${GRN}✓${NC} $*"; }
warn() { echo -e "${YEL}⚠${NC} $*"; }
err()  { echo -e "${RED}✗${NC} $*" >&2; }

# -----------------------------------------------------------------------------
# Pre-flight
# -----------------------------------------------------------------------------
command -v az >/dev/null     || { err "az CLI no encontrado. Instala desde https://aka.ms/installazcli"; exit 1; }
command -v openssl >/dev/null || { err "openssl no encontrado"; exit 1; }
command -v python3 >/dev/null || { err "python3 no encontrado"; exit 1; }

az account show >/dev/null 2>&1 || { err "No estás logueado. Ejecuta: az login"; exit 1; }

if [[ ! -f "$MILUCA_TOML_PATH" ]]; then
  err "Config TOML no encontrado: $MILUCA_TOML_PATH"
  err "  Sugerencia: cp config/sample.toml config/local.toml"
  exit 1
fi

TENANT_ID=$(az account show --query tenantId -o tsv)
SUB_ID=$(az account show --query id -o tsv)
USER_NAME=$(az account show --query user.name -o tsv)

ok "Azure context"
echo "  tenant       : $TENANT_ID"
echo "  subscription : $SUB_ID"
echo "  user         : $USER_NAME"
echo "  environment  : $ENVIRONMENT"
echo "  config TOML  : $MILUCA_TOML_PATH"
echo

# -----------------------------------------------------------------------------
# Helper: escribir valor a sección.key del TOML (preserva resto del archivo)
# -----------------------------------------------------------------------------
toml_set() {
  local section="$1"   # ej: "auth.microsoft"
  local key="$2"       # ej: "app_client_id"
  local value="$3"     # string sin comillas (las añade el script)
  local path="$MILUCA_TOML_PATH"

  python3 <<PYEOF
import re
import sys
from pathlib import Path

path = Path("$path")
content = path.read_text(encoding="utf-8")

section = "$section"
key = "$key"
value = """$value"""

# Encuentra la línea de la sección
section_pattern = re.compile(rf'^\[{re.escape(section)}\]\s*$', re.MULTILINE)
m = section_pattern.search(content)
if not m:
    print(f"ERROR: section [{section}] no encontrada en {path}", file=sys.stderr)
    sys.exit(1)

# Encuentra la siguiente sección (o EOF) para limitar el rango
next_section = re.search(r'^\[', content[m.end():], re.MULTILINE)
end_pos = m.end() + next_section.start() if next_section else len(content)
section_block = content[m.end():end_pos]

# Buscar key existente dentro del bloque
key_pattern = re.compile(rf'^(\s*{re.escape(key)}\s*=\s*).*$', re.MULTILINE)
new_line = f'{key:<18} = "{value}"'

if key_pattern.search(section_block):
    new_block = key_pattern.sub(new_line, section_block, count=1)
else:
    # Insertar al final del bloque preservando newline después del header.
    # Asegurar que el bloque empiece con \n (separación del header de sección).
    block_stripped = section_block.rstrip("\n")
    if not block_stripped.startswith("\n"):
        block_stripped = "\n" + block_stripped
    new_block = block_stripped + f"\n{new_line}\n"
    if section_block.endswith("\n\n"):
        new_block += "\n"

new_content = content[:m.end()] + new_block + content[end_pos:]
path.write_text(new_content, encoding="utf-8")
print(f"  set [{section}].{key} = \"{value[:40]}{'...' if len(value) > 40 else ''}\"")
PYEOF
}

# -----------------------------------------------------------------------------
# 1. Microsoft App Registration (SPA — cliente público con PKCE, single-tenant)
# -----------------------------------------------------------------------------
echo
log "Configurando Microsoft App Registration (SPA con PKCE)..."

DISPLAY_NAME="${APP_DISPLAY_PREFIX}-${ENVIRONMENT}"

EXISTING_APP_ID=$(az ad app list --display-name "$DISPLAY_NAME" --query "[0].appId" -o tsv 2>/dev/null || echo "")

# sign-in-audience deseado: Single-tenant Entra (your home tenant only)
#   - Backend valida iss = https://login.microsoftonline.com/{tenant_id}/v2.0
#   - JWKS URL = /{tenant_id}/discovery/v2.0/keys
#   - provider_subject = oid (estable dentro del tenant)
#   - Para usuarios externos (outlook.com, hotmail.com, otros @company.com),
#     usar el botón "Continuar con Google" en su lugar.
DESIRED_AUDIENCE="AzureADMyOrg"

if [[ -n "$EXISTING_APP_ID" ]]; then
  ok "App Registration '$DISPLAY_NAME' ya existe — reusando ($EXISTING_APP_ID)"
  MS_APP_ID="$EXISTING_APP_ID"
  CURRENT_AUD=$(az ad app show --id "$MS_APP_ID" --query "signInAudience" -o tsv 2>/dev/null || echo "")
  if [[ "$CURRENT_AUD" != "$DESIRED_AUDIENCE" ]]; then
    log "Actualizando signInAudience: $CURRENT_AUD → $DESIRED_AUDIENCE..."
    az ad app update --id "$MS_APP_ID" --sign-in-audience "$DESIRED_AUDIENCE" >/dev/null
    ok "signInAudience actualizado a $DESIRED_AUDIENCE"
  else
    ok "signInAudience ya es $DESIRED_AUDIENCE"
  fi
else
  log "Creando App Registration '$DISPLAY_NAME' con audiencia $DESIRED_AUDIENCE (single-tenant)..."
  MS_APP_ID=$(az ad app create \
    --display-name "$DISPLAY_NAME" \
    --sign-in-audience "$DESIRED_AUDIENCE" \
    --enable-id-token-issuance true \
    --enable-access-token-issuance false \
    --query appId -o tsv)
  ok "App Registration creada: $MS_APP_ID"
fi

# Construir lista de SPA redirects (local + prod)
log "Configurando SPA redirect URIs vía Microsoft Graph..."

SPA_URIS_JSON=$(python3 -c "
import json
local = '$REDIRECT_HOST'
prod = '$PROD_REDIRECT_HOST'
uris = list(set([
    local,
    f'{local}/auth/outlook/callback',
    prod,
    f'{prod}/auth/outlook/callback',
]))
print(json.dumps(uris))
")

# az rest PATCH a Microsoft Graph para registrar redirects SPA
# (az ad app create no soporta --spa-redirect-uris)
az rest --method PATCH \
  --uri "https://graph.microsoft.com/v1.0/applications(appId='${MS_APP_ID}')" \
  --headers "Content-Type=application/json" \
  --body "{\"spa\": {\"redirectUris\": ${SPA_URIS_JSON}}}" >/dev/null
ok "SPA redirect URIs registradas: $(echo "$SPA_URIS_JSON" | python3 -c 'import json,sys; print(", ".join(json.load(sys.stdin)))')"

# Asegurar que el Service Principal asociado existe
SP_OBJ_ID=$(az ad sp list --filter "appId eq '$MS_APP_ID'" --query "[0].id" -o tsv 2>/dev/null || echo "")
if [[ -z "$SP_OBJ_ID" ]]; then
  log "Creando Service Principal para la App..."
  az ad sp create --id "$MS_APP_ID" >/dev/null
  ok "Service Principal creado"
else
  ok "Service Principal ya existe ($SP_OBJ_ID)"
fi

# Persistir a config TOML
log "Escribiendo a $MILUCA_TOML_PATH..."
toml_set "auth.microsoft" "tenant_id"     "$TENANT_ID"
toml_set "auth.microsoft" "app_client_id" "$MS_APP_ID"
ok "Microsoft config persistida"

# -----------------------------------------------------------------------------
# 2. Google OAuth Client (semi-automation — Google no expone API pública)
#
# Modelo A con GIS SDK frontend: solo se necesita client_id (filtro de aud).
# NO necesitamos client_secret (GIS no usa /token exchange backend).
# NO necesitamos redirect_uri (GIS callback es JS dentro del SPA).
# -----------------------------------------------------------------------------
echo
log "Configurando Google OAuth Client..."

# Verificar si ya existe client_id válido en config
CURRENT_GOOGLE_ID=$(python3 -c "
import re
content = open('$MILUCA_TOML_PATH').read()
m = re.search(r'\[auth\.google\][^\[]*?client_id\s*=\s*\"([^\"]*)\"', content, re.DOTALL)
print(m.group(1) if m else '')
")

if [[ -n "$CURRENT_GOOGLE_ID" ]] && [[ "$CURRENT_GOOGLE_ID" == *.apps.googleusercontent.com ]]; then
  ok "Google OAuth client_id ya configurado: ${CURRENT_GOOGLE_ID:0:30}..."
  warn "Si quieres reconfigurar, edita config/local.toml manualmente y vuelve a correr."
else
  cat <<EOF

  ┌────────────────────────────────────────────────────────────────┐
  │  Google OAuth Client — pasos manuales (Google Cloud, mayo 2026)│
  └────────────────────────────────────────────────────────────────┘

  Google Cloud Console NO expone API pública para crear OAuth Clients.
  miluca v0.1.0 usa Google Identity Services (GIS) SDK en el frontend,
  por lo que SOLO necesitas el client_id (no client_secret, no redirect_uri).

  En 2024–2025 Google reorganizó la UI: lo que antes era "OAuth consent
  screen" + "Credentials" ahora vive bajo "Google Auth Platform". Pasos
  actualizados a la UI vigente en mayo 2026:

   1. Crear (o seleccionar) un Project en https://console.cloud.google.com/
      - Si es tu primera vez: acepta TOS, salta el "free trial" (no requiere
        tarjeta para OAuth). Project name: miluca.

   2. Acceder a "Google Auth Platform" del proyecto seleccionado:
      https://console.cloud.google.com/auth/overview

   3. Branding (equivalente al viejo "OAuth consent screen"):
      https://console.cloud.google.com/auth/branding
      - App name: miluca
      - User support email: tu email
      - Authorized domains: localhost (y miluca.pe para prod)
      - Developer contact: tu email
      - Save

   4. Audience (equivalente al viejo "Test users"):
      https://console.cloud.google.com/auth/audience
      - User type: External
      - Publishing status: Testing (default — adecuado para desarrollo)
      - Test users → + Add users → tu email Google personal

   5. Data Access (Scopes):
      https://console.cloud.google.com/auth/scopes
      - Add or Remove Scopes
      - Selecciona: openid, .../auth/userinfo.email, .../auth/userinfo.profile
      - Update → Save

   6. Clients (equivalente al viejo "Credentials → OAuth client ID"):
      https://console.cloud.google.com/auth/clients
      - + Create Client
      - Application type: Web application
      - Name: miluca-${ENVIRONMENT}
      - Authorized JavaScript origins (URIs 1 y 2):
          ${REDIRECT_HOST}
          ${PROD_REDIRECT_HOST}
      - Authorized redirect URIs: DEJAR VACÍO
        (GIS no usa redirect HTTP; el callback es JS dentro del SPA)
      - Create

   7. El popup mostrará Client ID + Client Secret. Copia SOLO el Client ID
      (formato xxxxx-xxxxx.apps.googleusercontent.com) y pégalo abajo.

EOF

  read -r -p "  Google OAuth client_id (formato xxx.apps.googleusercontent.com): " GOOGLE_CLIENT_ID
  if [[ -z "$GOOGLE_CLIENT_ID" || "$GOOGLE_CLIENT_ID" != *.apps.googleusercontent.com ]]; then
    warn "client_id vacío o formato inválido — saltando Google."
  else
    toml_set "auth.google" "client_id" "$GOOGLE_CLIENT_ID"
    ok "Google config persistida (solo client_id; GIS SDK no requiere secret)"
  fi
fi

# -----------------------------------------------------------------------------
# Resumen
# -----------------------------------------------------------------------------
echo
echo -e "${GRN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GRN}║              Setup OAuth completado                          ║${NC}"
echo -e "${GRN}╚══════════════════════════════════════════════════════════════╝${NC}"
echo
echo "  Microsoft App Registration : $MS_APP_ID"
echo "  Tenant ID                  : $TENANT_ID"
echo "  Config persistido en       : $MILUCA_TOML_PATH"
echo
echo "  Próximos pasos:"
echo "    cd backend && uv run python src/main.py"
echo "    # Frontend Angular: usar MSAL para Microsoft, PKCE manual para Google"
echo
