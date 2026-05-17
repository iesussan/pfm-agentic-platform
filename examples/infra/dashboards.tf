# -----------------------------------------------------------------------------
# Grafana — Dashboards, Folder & Datasource (v0.7.0)
# -----------------------------------------------------------------------------
# Deploys the 6 chaos resiliency dashboards into Azure Managed Grafana.
# Controlled by var.grafana_dashboards_enabled (default: true).
# Auth: provider reads GRAFANA_AUTH env var automatically (Azure AD bearer token).
# -----------------------------------------------------------------------------

# --- Folder -------------------------------------------------------------------

resource "grafana_folder" "chaos_resiliency" {
  count = var.grafana_dashboards_enabled ? 1 : 0
  title = var.grafana_folder_name

  depends_on = [azurerm_role_assignment.grafana_admin]
}

# --- Datasource (Prometheus → Azure Monitor Workspace) ------------------------
# Uses Azure Managed Identity (MSI) auth — AMG's System-Assigned MI already has
# Monitoring Data Reader on the AMW (granted in observability.tf).
# is_default = true because this Grafana instance is dedicated to chaos resiliency.

resource "grafana_data_source" "prometheus" {
  count = var.grafana_dashboards_enabled ? 1 : 0

  type       = "prometheus"
  name       = "Chaos Resiliency Prometheus"
  uid        = "chaos-prometheus"
  url        = azurerm_monitor_workspace.this.query_endpoint
  is_default = true

  json_data_encoded = jsonencode({
    httpMethod = "POST"
    azureCredentials = {
      authType = "msi"
    }
  })

  depends_on = [azurerm_role_assignment.grafana_admin]
}

# --- Dashboards (for_each over JSON files) ------------------------------------

locals {
  dashboard_files = var.grafana_dashboards_enabled ? fileset(
    "${path.module}/../dashboard", "*.json"
  ) : toset([])
}

resource "grafana_dashboard" "chaos" {
  for_each = local.dashboard_files

  folder    = grafana_folder.chaos_resiliency[0].id
  overwrite = true

  config_json = file("${path.module}/../dashboard/${each.value}")
}
