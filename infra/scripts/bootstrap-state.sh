#!/usr/bin/env bash
# =============================================================================
# bootstrap-state.sh — One-time setup of Terraform remote state in Azure
# =============================================================================
#
# Idempotent: safe to run multiple times. Skips resources that already exist.
#
# Creates:
#   1. Resource Group `rg-miluca-iac-state`              (state container)
#   2. Storage Account `stmilucaiacstate` (LRS, versioning, soft-delete, RBAC)
#   3. Container        `tfstate`
#   4. Entra ID groups: `gr-miluca-devs`, `gr-miluca-prod-approvers`
#   5. Service Principal `sp-miluca-iac` for GitHub Actions OIDC
#   6. RBAC: gr-miluca-devs → Contributor on subscription
#           sp-miluca-iac  → Contributor + User Access Administrator on subscription
#           gr-miluca-devs → Storage Blob Data Contributor on stmilucaiacstate
#
# Outputs at end:
#   - devs_group_object_id        → paste into environment/dev.tfvars + prod.tfvars
#   - sp_iac_client_id            → use as AZURE_CLIENT_ID in GitHub secrets
#   - tenant_id, subscription_id  → use as AZURE_TENANT_ID, AZURE_SUBSCRIPTION_ID
#
# Pre-requisites:
#   - az CLI installed + logged in: `az login`
#   - User must be Owner of the subscription (to assign roles)
#
# Usage:
#   ./bootstrap-state.sh [--github-org <org>] [--github-repo <repo>]
#
# =============================================================================

set -euo pipefail

# -----------------------------------------------------------------------------
# Defaults
# -----------------------------------------------------------------------------
GITHUB_ORG="${GITHUB_ORG:-jesussan}"
GITHUB_REPO="${GITHUB_REPO:-miluca}"

RG_STATE="rg-miluca-iac-state"
STORAGE_ACCOUNT="stmilucaiacstate"
CONTAINER="tfstate"
LOCATION="eastus2"
DEVS_GROUP_NAME="gr-miluca-devs"
PROD_APPROVERS_GROUP_NAME="gr-miluca-prod-approvers"
SP_NAME="sp-miluca-iac"

# -----------------------------------------------------------------------------
# Parse args
# -----------------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case "$1" in
    --github-org)  GITHUB_ORG="$2"; shift 2 ;;
    --github-repo) GITHUB_REPO="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,30p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown arg: $1" >&2
      exit 1
      ;;
  esac
done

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
command -v az >/dev/null || { err "az CLI not found. Install from https://aka.ms/installazcli"; exit 1; }
az account show >/dev/null 2>&1 || { err "Not logged in. Run: az login"; exit 1; }

SUB_ID=$(az account show --query id -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)
SUB_SCOPE="/subscriptions/${SUB_ID}"

ok "Subscription: $SUB_ID"
ok "Tenant:       $TENANT_ID"
ok "GitHub:       ${GITHUB_ORG}/${GITHUB_REPO}"
echo

# -----------------------------------------------------------------------------
# 1. Resource Group for state
# -----------------------------------------------------------------------------
log "Ensuring Resource Group $RG_STATE exists..."
if az group show --name "$RG_STATE" >/dev/null 2>&1; then
  ok "RG $RG_STATE already exists"
else
  az group create --name "$RG_STATE" --location "$LOCATION" \
    --tags project=miluca environment=shared managed_by=bootstrap purpose=tfstate \
    >/dev/null
  ok "Created RG $RG_STATE"
fi

# -----------------------------------------------------------------------------
# 2. Storage Account for state
# -----------------------------------------------------------------------------
log "Ensuring Storage Account $STORAGE_ACCOUNT exists..."
if az storage account show --name "$STORAGE_ACCOUNT" --resource-group "$RG_STATE" >/dev/null 2>&1; then
  ok "Storage Account $STORAGE_ACCOUNT already exists"
else
  az storage account create \
    --name "$STORAGE_ACCOUNT" \
    --resource-group "$RG_STATE" \
    --location "$LOCATION" \
    --sku Standard_LRS \
    --kind StorageV2 \
    --min-tls-version TLS1_2 \
    --allow-blob-public-access false \
    --allow-shared-key-access true \
    --tags project=miluca purpose=tfstate \
    >/dev/null

  # Enable blob versioning + soft-delete (recovery for state corruption)
  az storage account blob-service-properties update \
    --account-name "$STORAGE_ACCOUNT" \
    --resource-group "$RG_STATE" \
    --enable-versioning true \
    --enable-delete-retention true \
    --delete-retention-days 30 \
    >/dev/null
  ok "Created Storage Account $STORAGE_ACCOUNT (versioning + soft-delete enabled)"
fi

# -----------------------------------------------------------------------------
# 3. Container `tfstate`
# -----------------------------------------------------------------------------
log "Ensuring container $CONTAINER exists..."
SA_ID=$(az storage account show --name "$STORAGE_ACCOUNT" --resource-group "$RG_STATE" --query id -o tsv)

# Grant current user Storage Blob Data Contributor on SA so we can create the container via Entra
USER_OBJ=$(az ad signed-in-user show --query id -o tsv)
az role assignment create \
  --assignee-object-id "$USER_OBJ" \
  --assignee-principal-type User \
  --role "Storage Blob Data Contributor" \
  --scope "$SA_ID" \
  >/dev/null 2>&1 || true

# Wait for RBAC propagation
sleep 10

if az storage container show --name "$CONTAINER" --account-name "$STORAGE_ACCOUNT" --auth-mode login >/dev/null 2>&1; then
  ok "Container $CONTAINER already exists"
else
  az storage container create --name "$CONTAINER" --account-name "$STORAGE_ACCOUNT" --auth-mode login >/dev/null
  ok "Created container $CONTAINER"
fi

# -----------------------------------------------------------------------------
# 4. Entra ID groups
# -----------------------------------------------------------------------------
log "Ensuring Entra ID groups exist..."

ensure_group() {
  local NAME="$1"
  local DESC="$2"
  local existing
  existing=$(az ad group list --display-name "$NAME" --query "[0].id" -o tsv 2>/dev/null || echo "")
  if [[ -n "$existing" ]]; then
    echo "$existing"
    return 0
  fi
  az ad group create --display-name "$NAME" --mail-nickname "$NAME" --description "$DESC" --query id -o tsv
}

DEVS_GROUP_ID=$(ensure_group "$DEVS_GROUP_NAME" "miluca developers (subscription Contributor)")
ok "Devs group: $DEVS_GROUP_NAME → $DEVS_GROUP_ID"

PROD_APPROVERS_GROUP_ID=$(ensure_group "$PROD_APPROVERS_GROUP_NAME" "miluca prod approvers (manual gate)")
ok "Prod approvers group: $PROD_APPROVERS_GROUP_NAME → $PROD_APPROVERS_GROUP_ID"

# -----------------------------------------------------------------------------
# 5. Service Principal for GitHub Actions OIDC
# -----------------------------------------------------------------------------
log "Ensuring Service Principal $SP_NAME exists..."

SP_APP_ID=$(az ad app list --display-name "$SP_NAME" --query "[0].appId" -o tsv 2>/dev/null || echo "")
if [[ -z "$SP_APP_ID" ]]; then
  SP_APP_ID=$(az ad app create --display-name "$SP_NAME" --query appId -o tsv)
  ok "Created SP App registration $SP_NAME ($SP_APP_ID)"
else
  ok "SP App $SP_NAME already exists ($SP_APP_ID)"
fi

# Service Principal object behind the App registration
SP_OBJ_ID=$(az ad sp list --filter "appId eq '$SP_APP_ID'" --query "[0].id" -o tsv 2>/dev/null || echo "")
if [[ -z "$SP_OBJ_ID" ]]; then
  SP_OBJ_ID=$(az ad sp create --id "$SP_APP_ID" --query id -o tsv)
  ok "Created SP object: $SP_OBJ_ID"
else
  ok "SP object exists: $SP_OBJ_ID"
fi

# -----------------------------------------------------------------------------
# 5.b Federated credentials (GitHub OIDC)
# -----------------------------------------------------------------------------
ensure_fed_cred() {
  local NAME="$1"
  local SUBJECT="$2"
  if az ad app federated-credential list --id "$SP_APP_ID" --query "[?name=='$NAME'].name" -o tsv | grep -q "^${NAME}$"; then
    ok "Federated cred '$NAME' already exists"
    return
  fi
  az ad app federated-credential create --id "$SP_APP_ID" --parameters "$(cat <<EOF
{
  "name":      "$NAME",
  "issuer":    "https://token.actions.githubusercontent.com",
  "subject":   "$SUBJECT",
  "audiences": ["api://AzureADTokenExchange"]
}
EOF
)" >/dev/null
  ok "Created federated cred: $NAME"
}

ensure_fed_cred "gh-${GITHUB_REPO}-main"      "repo:${GITHUB_ORG}/${GITHUB_REPO}:ref:refs/heads/main"
ensure_fed_cred "gh-${GITHUB_REPO}-pr"        "repo:${GITHUB_ORG}/${GITHUB_REPO}:pull_request"
ensure_fed_cred "gh-${GITHUB_REPO}-env-dev"   "repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:dev"
ensure_fed_cred "gh-${GITHUB_REPO}-env-prod"  "repo:${GITHUB_ORG}/${GITHUB_REPO}:environment:prod"

# -----------------------------------------------------------------------------
# 6. RBAC assignments
# -----------------------------------------------------------------------------
log "Assigning RBAC roles..."

# SP needs Contributor + User Access Administrator on subscription (UAA needed for Terraform to assign role assignments)
az role assignment create --assignee-object-id "$SP_OBJ_ID" --assignee-principal-type ServicePrincipal --role "Contributor"                  --scope "$SUB_SCOPE" >/dev/null 2>&1 || true
az role assignment create --assignee-object-id "$SP_OBJ_ID" --assignee-principal-type ServicePrincipal --role "User Access Administrator"   --scope "$SUB_SCOPE" >/dev/null 2>&1 || true
ok "SP $SP_NAME: Contributor + User Access Administrator on subscription"

# Devs group: Storage Blob Data Contributor on the state SA (so terraform init via Entra works)
az role assignment create --assignee-object-id "$DEVS_GROUP_ID" --assignee-principal-type Group --role "Storage Blob Data Contributor" --scope "$SA_ID" >/dev/null 2>&1 || true
ok "Devs group: Storage Blob Data Contributor on $STORAGE_ACCOUNT"

# Devs group: Contributor on subscription (for local terraform plan/apply during dev)
az role assignment create --assignee-object-id "$DEVS_GROUP_ID" --assignee-principal-type Group --role "Contributor" --scope "$SUB_SCOPE" >/dev/null 2>&1 || true
ok "Devs group: Contributor on subscription"

# -----------------------------------------------------------------------------
# Done — print summary
# -----------------------------------------------------------------------------
echo
echo -e "${GRN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GRN}║                Bootstrap complete                            ║${NC}"
echo -e "${GRN}╚══════════════════════════════════════════════════════════════╝${NC}"
echo
echo "Add these to environment/dev.tfvars and prod.tfvars:"
echo
echo "  subscription_id      = \"$SUB_ID\""
echo "  devs_group_object_id = \"$DEVS_GROUP_ID\""
echo
echo "Add these as GitHub Actions secrets/variables:"
echo
echo "  AZURE_CLIENT_ID       = $SP_APP_ID"
echo "  AZURE_TENANT_ID       = $TENANT_ID"
echo "  AZURE_SUBSCRIPTION_ID = $SUB_ID"
echo
echo "Then run:"
echo
echo "  cd infra"
echo "  terraform init -backend-config=backend/dev.backend.hcl"
echo "  terraform plan -var-file=environment/dev.tfvars -out=plan.tfplan"
echo
echo "Or use the helper script:"
echo
echo "  ./scripts/infra-deploy.sh plan dev.tfvars"
echo
