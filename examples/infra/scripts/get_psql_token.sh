#!/bin/bash
# get_psql_token.sh - Obtiene token de Entra ID para conectarse a Azure PostgreSQL
#
# Uso:
#   ./get_psql_token.sh <server> [database] [user]
#   ./get_psql_token.sh                              # lee server de terraform output
#
# Ejemplos:
#   ./get_psql_token.sh pgsql-resiliency-dev-abc12.postgres.database.azure.com
#   ./get_psql_token.sh pgsql-resiliency-dev-abc12.postgres.database.azure.com resiliencydb
#   ./get_psql_token.sh pgsql-resiliency-dev-abc12.postgres.database.azure.com resiliencydb my-user

set -euo pipefail

# ─── Config (parametrizado) ───────────────────────────────────────────────────
TF_DIR="$(dirname "$0")/.."
PG_SERVER="${1:-$(terraform -chdir="$TF_DIR" output -raw pgsql_server_fqdn 2>/dev/null || echo "")}"
PG_DATABASE="${2:-resiliencydb}"
PG_USER="${3:-terraform-provisioner}"
# ──────────────────────────────────────────────────────────────────────────────

if [[ -z "$PG_SERVER" ]]; then
  echo "Error: No se pudo determinar el servidor PostgreSQL."
  echo ""
  echo "Uso: $0 <server-fqdn> [database] [user]"
  echo ""
  echo "  server-fqdn  FQDN del PostgreSQL Flexible Server (requerido)"
  echo "  database     Nombre de la base de datos (default: resiliencydb)"
  echo "  user         UPN de Entra ID (default: terraform-provisioner)"
  echo ""
  echo "Alternativa: ejecuta desde el directorio infra/ para leer de terraform output."
  exit 1
fi

# Verificar que az CLI está autenticado
if ! az account show &>/dev/null; then
  echo "No estás autenticado en az CLI. Ejecuta: az login"
  exit 1
fi

echo ""
echo "Obteniendo token de Entra ID para PostgreSQL..."
TOKEN=$(az account get-access-token \
  --resource https://ossrdbms-aad.database.windows.net \
  --query accessToken \
  -o tsv)

EXPIRY=$(az account get-access-token \
  --resource https://ossrdbms-aad.database.windows.net \
  --query expiresOn \
  -o tsv)

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "   Datos para pgAdmin"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Host:     $PG_SERVER"
echo "  Port:     5432"
echo "  Database: $PG_DATABASE"
echo "  Username: $PG_USER"
echo "  SSL mode: require"
echo "  Token válido hasta: $EXPIRY"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "  Password (copia este token):"
echo ""
echo "$TOKEN"
echo ""

# Opcional: copiar al clipboard si está disponible
if command -v xclip &>/dev/null; then
  echo "$TOKEN" | xclip -selection clipboard
  echo "Token copiado al clipboard (xclip)"
elif command -v xsel &>/dev/null; then
  echo "$TOKEN" | xsel --clipboard --input
  echo "Token copiado al clipboard (xsel)"
elif command -v pbcopy &>/dev/null; then
  echo "$TOKEN" | pbcopy
  echo "Token copiado al clipboard (pbcopy - macOS)"
fi

echo ""

# Opcional: probar conexión con psql si está disponible
if command -v psql &>/dev/null; then
  read -rp "¿Probar conexión con psql? [y/N]: " TEST
  if [[ "${TEST,,}" == "y" ]]; then
    echo ""
    echo "🔌 Probando conexión..."
    PGPASSWORD="$TOKEN" psql \
      "host=$PG_SERVER port=5432 dbname=$PG_DATABASE user=$PG_USER sslmode=require" \
      -c "SELECT current_user, now();"
  fi
fi