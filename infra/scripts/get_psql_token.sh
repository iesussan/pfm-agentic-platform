#!/usr/bin/env bash
# =============================================================================
# get_psql_token.sh — Obtain Entra ID access token for PostgreSQL
# =============================================================================
#
# Usage:
#   source ./get_psql_token.sh        # exports PGPASSWORD and prints connect cmd
#   export PGPASSWORD=$(./get_psql_token.sh --quiet)
#
# Prereqs:
#   - az CLI installed + logged in (az login)
#   - Your user is a member of the Postgres Entra ID admin group (gr-miluca-devs)
#
# Token is valid ~1 hour. Re-run before reconnecting.
# =============================================================================

set -euo pipefail

QUIET=false
[[ "${1:-}" == "--quiet" ]] && QUIET=true

if ! command -v az >/dev/null; then
  echo "az CLI not found. Install from https://aka.ms/installazcli" >&2
  exit 1
fi

if ! az account show >/dev/null 2>&1; then
  echo "Not logged in. Run: az login" >&2
  exit 1
fi

TOKEN=$(az account get-access-token --resource-type oss-rdbms --query accessToken -o tsv)

if [[ "$QUIET" == true ]]; then
  echo "$TOKEN"
  exit 0
fi

export PGPASSWORD="$TOKEN"

echo "Token obtained (~1h validity). Connect with:"
echo
echo "  PGHOST=<server-fqdn>      # e.g. pg-miluca-dev-XXXXX.postgres.database.azure.com"
echo "  PGUSER=<your-entra-email> # the email you logged into az"
echo "  PGDATABASE=miluca"
echo "  PGSSLMODE=require"
echo
echo "  psql \"host=\$PGHOST user=\$PGUSER dbname=\$PGDATABASE sslmode=\$PGSSLMODE\""
echo
echo "PGPASSWORD env var has been exported in this shell (if you sourced this script)."
