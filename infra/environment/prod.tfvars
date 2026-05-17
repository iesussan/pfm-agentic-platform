# =============================================================================
# environment/prod.tfvars — Production environment values
# =============================================================================

# -----------------------------------------------------------------------------
# Subscription & Project
# -----------------------------------------------------------------------------
subscription_id = "<FILL_IN_SUBSCRIPTION_ID>"
project         = "miluca"
environment     = "prod"
location        = "eastus2"
location_short  = "eus2"

# -----------------------------------------------------------------------------
# Tagging
# -----------------------------------------------------------------------------
tags = {
  cost_center = "miluca-personal"
  owner       = "jesussan"
  criticality = "high"
}

tags_repo = "https://github.com/jesussan/miluca"

# -----------------------------------------------------------------------------
# Idempotency
# -----------------------------------------------------------------------------
resource_group_exists = false

# -----------------------------------------------------------------------------
# Entra ID groups
# -----------------------------------------------------------------------------
devs_group_object_id = "<FILL_IN_FROM_BOOTSTRAP_OUTPUT>"

# -----------------------------------------------------------------------------
# Developer access — empty in prod (no developer IPs allowed)
# -----------------------------------------------------------------------------
developer_ip_addresses = []

# -----------------------------------------------------------------------------
# Postgres (prod: same SKU but consider zone-redundant in v0.2.0)
# -----------------------------------------------------------------------------
postgres_sku_name      = "B_Standard_B1ms"
postgres_storage_mb    = 32768
postgres_version       = "17"
postgres_database_name = "miluca"

# -----------------------------------------------------------------------------
# Container App — scale-to-zero in prod (cold start ~3s acceptable for MVP)
# -----------------------------------------------------------------------------
container_app_min_replicas = 0
container_app_max_replicas = 5

# -----------------------------------------------------------------------------
# Static Web App — Standard for SLA + custom domain
# -----------------------------------------------------------------------------
static_web_app_sku           = "Standard"
static_web_app_custom_domain = "miluca.pe"

# -----------------------------------------------------------------------------
# Blob Storage (PDFs)
# -----------------------------------------------------------------------------
blob_pdfs_container_name = "pdfs"
