# =============================================================================
# environment/dev.tfvars — Development environment values
# =============================================================================
#
# IMPORTANT: This file may be commited to git ONLY if it contains no secrets.
# Real secrets (e.g. API keys) live in Key Vault. This file holds plain config.
#
# Required values must be filled in before first apply:
#   - subscription_id: from `az account show --query id -o tsv`
#   - devs_group_object_id: from output of bootstrap-state.sh
#   - developer_ip_addresses: your public IP (https://ifconfig.me)
#
# =============================================================================

# -----------------------------------------------------------------------------
# Subscription & Project
# -----------------------------------------------------------------------------
subscription_id = "<FILL_IN_SUBSCRIPTION_ID>"
project         = "miluca"
environment     = "dev"
location        = "eastus2"
location_short  = "eus2"

# -----------------------------------------------------------------------------
# Tagging
# -----------------------------------------------------------------------------
tags = {
  cost_center = "miluca-personal"
  owner       = "jesussan"
}

tags_repo = "https://github.com/jesussan/miluca"

# -----------------------------------------------------------------------------
# Idempotency
# -----------------------------------------------------------------------------
resource_group_exists = false

# -----------------------------------------------------------------------------
# Entra ID groups (created by bootstrap-state.sh)
# -----------------------------------------------------------------------------
devs_group_object_id = "<FILL_IN_FROM_BOOTSTRAP_OUTPUT>"

# -----------------------------------------------------------------------------
# Developer access
# -----------------------------------------------------------------------------
developer_ip_addresses = [
  # "1.2.3.4",  # tu IP pública (https://ifconfig.me)
]

# -----------------------------------------------------------------------------
# Postgres (dev: cheap defaults)
# -----------------------------------------------------------------------------
postgres_sku_name      = "B_Standard_B1ms"
postgres_storage_mb    = 32768
postgres_version       = "17"
postgres_database_name = "miluca"

# -----------------------------------------------------------------------------
# Container App (dev: keep at least 1 replica for fast feedback)
# -----------------------------------------------------------------------------
container_app_min_replicas = 1
container_app_max_replicas = 3

# -----------------------------------------------------------------------------
# Static Web App
# -----------------------------------------------------------------------------
static_web_app_sku           = "Free"
static_web_app_custom_domain = ""

# -----------------------------------------------------------------------------
# Foundry models (default values from variables.tf — uncomment to override)
# -----------------------------------------------------------------------------
# foundry_models = {
#   "gpt-5.4" = {
#     model_name    = "gpt-5.4"
#     model_version = "2026-03-05"
#     sku_name      = "Standard"
#     sku_capacity  = 50
#   }
#   "gpt-5.4-mini" = {
#     model_name    = "gpt-5.4-mini"
#     model_version = "2026-03-05"
#     sku_name      = "Standard"
#     sku_capacity  = 100
#   }
# }

# -----------------------------------------------------------------------------
# Blob Storage (PDFs)
# -----------------------------------------------------------------------------
blob_pdfs_container_name = "pdfs"
