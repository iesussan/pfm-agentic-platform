# =============================================================================
# Resiliency Testing Platform — AKS Infrastructure
# =============================================================================
# RG · VNet · NSG · Private DNS Zones · ACR · AMW · LAW · AKS
# Redis · Managed Grafana · Workload Identity · Post-Deploy (K8s)
# =============================================================================

# -----------------------------------------------------------------------------
# Current identity
# -----------------------------------------------------------------------------

data "azurerm_client_config" "current" {}

# -----------------------------------------------------------------------------
# Random suffix — generated once, stored in state forever.
# Prevents name-reservation conflicts when Azure services (PostgreSQL, Redis,
# AKS DNS prefix…) retain names for days after deletion.
# -----------------------------------------------------------------------------

resource "random_string" "suffix" {
  length  = 5
  special = false
  upper   = false
  numeric = true
}

# -----------------------------------------------------------------------------
# Locals
# -----------------------------------------------------------------------------

locals {
  suffix = random_string.suffix.result
  prefix = lower("${var.project}-${var.environment}-${local.suffix}")

  # Grafana: max 23 chars (letters/numbers/dashes, start with letter).
  # "amg-<project>-<suffix>" = "amg-resiliency-1toh6" = 20 chars.
  grafana_name = "amg-${var.project}-${local.suffix}"

  # AKS kubeconfig (user-level). Con disable_local_accounts=true, kube_admin_config es null.
  # Se extrae host y CA cert del kube_config (Entra ID); el token lo provee kubelogin.
  _kube_cfg    = try(yamldecode(module.aks.kube_config), null)
  kube_host    = try(local._kube_cfg.clusters[0].cluster.server, "")
  kube_ca_cert = try(base64decode(local._kube_cfg.clusters[0].cluster["certificate-authority-data"]), "")

  # CIDRs de subnets "snet-aks-*" — usados en NSG rules del nodepool.
  aks_nodepool_cidrs = [
    for s in var.virtual_network_subnets : s.address_prefix
    if startswith(s.name, "snet-aks-")
  ]

  # IPs de desarrolladores en formato /32 — requerido por AKS authorized_ip_ranges.
  aks_authorized_ip_ranges = [
    for ip in var.developer_ip_addresses : "${ip}/32"
  ]

  base_tags = merge(
    {
      project     = var.project
      environment = var.environment
      managed_by  = "terraform"
      repo        = var.tags_repo
    },
    var.tags
  )

  # Per-demo scope sources — each maps a demo key to its ARM resource ID when enabled.
  # Adding a new demo requires only one new line here.
  demo_scope_sources = {
    redis = try(var.demos["redis"].enabled, false) ? one(module.redis[*].resource_id) : null
    pgsql = try(var.demos["pgsql"].enabled, false) ? one(module.pgsql[*].resource_id) : null
    mssql = try(var.demos["mssql"].enabled, false) ? one(module.mssql[*].resource_id) : null
  }

  # Scope keys simbólicos → ARM IDs para role_assignments de namespaces.
  # Core scopes (always present) + demo scopes (only when enabled).
  namespace_scope_map = merge(
    {
      amw            = azurerm_monitor_workspace.this.id
      dcr_prometheus = azurerm_monitor_data_collection_rule.prometheus.id
    },
    { for k, v in local.demo_scope_sources : k => v if v != null },
  )

  # Mapa plano "<ns>::<scope>::<role>" → cada entrada es independiente en el plan.
  namespace_role_assignments = merge([
    for ns_key, ns_cfg in var.kubernetes_namespaces : {
      for ra in ns_cfg.role_assignments :
      "${ns_key}::${ra.scope_key}::${ra.role_definition_name}" => {
        namespace_key        = ns_key
        scope                = local.namespace_scope_map[ra.scope_key]
        role_definition_name = ra.role_definition_name
      }
    }
  ]...)
}

# -----------------------------------------------------------------------------
# Resource Group
# -----------------------------------------------------------------------------

module "rg" {
  source = "./modules/azure-resource-group"

  resource_group_name     = "rg-${local.prefix}-${var.location_short}"
  resource_group_location = var.location
  resource_group_tags     = local.base_tags
  resource_group_exists   = var.resource_group_exists
}
