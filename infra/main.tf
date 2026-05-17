# =============================================================================
# main.tf — Locals + identity + random suffix + Resource Group
# =============================================================================

# -----------------------------------------------------------------------------
# Current identity (for tags + RBAC self-grants when needed)
# -----------------------------------------------------------------------------

data "azurerm_client_config" "current" {}

# -----------------------------------------------------------------------------
# Random suffix — generated once, persisted in state forever.
# Prevents name-reservation conflicts when Azure services (PostgreSQL, Storage,
# ACR…) retain names for days after deletion.
# -----------------------------------------------------------------------------

resource "random_string" "suffix" {
  length  = 5
  special = false
  upper   = false
  numeric = true
}

# -----------------------------------------------------------------------------
# Locals — naming + tagging
# -----------------------------------------------------------------------------

locals {
  suffix = random_string.suffix.result

  # Standard prefix used in every resource name: e.g. "miluca-dev-a3kf2"
  prefix = lower("${var.project}-${var.environment}-${local.suffix}")

  # Storage Account names: 3-24 chars, lowercase alphanumeric only (no hyphens).
  # "stmilucadeva3kf2" = 16 chars; up to 8 chars left for resource-specific suffix.
  storage_prefix = replace(lower("st${var.project}${var.environment}${local.suffix}"), "-", "")

  # Base tags applied to every resource; merged with user-provided var.tags.
  base_tags = merge(
    {
      project     = var.project
      environment = var.environment
      managed_by  = "terraform"
      repo        = var.tags_repo
      feature     = "infra-base"
    },
    var.tags
  )

  # Developer IPs as /32 CIDR (Postgres firewall rules use start/end IP, not CIDR;
  # ACR uses CIDR. Kept here for symmetric reuse.)
  developer_ips_cidr = [for ip in var.developer_ip_addresses : "${ip}/32"]
}

# -----------------------------------------------------------------------------
# Resource Group (local module with `exists` flag)
# -----------------------------------------------------------------------------

module "rg" {
  source = "./modules/azure-resource-group"

  resource_group_name     = "rg-${local.prefix}-${var.location_short}"
  resource_group_location = var.location
  resource_group_tags     = local.base_tags
  resource_group_exists   = var.resource_group_exists
}
