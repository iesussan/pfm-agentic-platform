# -----------------------------------------------------------------------------
# Azure Monitor Workspace  (Managed Prometheus)
# -----------------------------------------------------------------------------
# Backend for AKS ama-metrics DaemonSet remote-write; AMG queries from here.
# -----------------------------------------------------------------------------

resource "azurerm_monitor_workspace" "this" {
  name                = "amw-${local.prefix}-${var.location_short}"
  resource_group_name = module.rg.name
  location            = module.rg.location
  tags                = local.base_tags
}

# -----------------------------------------------------------------------------
# Log Analytics Workspace  (AVM)
# -----------------------------------------------------------------------------
# Receives Container Insights data (pod/node logs) from the AKS OMS Agent addon.
# -----------------------------------------------------------------------------

module "law" {
  source  = "Azure/avm-res-operationalinsights-workspace/azurerm"
  version = "0.5.1"

  name                = "law-${local.prefix}-${var.location_short}"
  location            = module.rg.location
  resource_group_name = module.rg.name
  log_analytics_workspace_retention_in_days = var.law_retention_days
  enable_telemetry = true
  tags = local.base_tags
}
