# -----------------------------------------------------------------------------
# Kubernetes - Managed Prometheus — Data Collection Rule
# -----------------------------------------------------------------------------
# Wires: AKS ama-metrics DaemonSet → DCR → AMW ingestion endpoint.
# -----------------------------------------------------------------------------

# DCR targeting the AMW ingestion endpoint
resource "azurerm_monitor_data_collection_rule" "prometheus" {
  name                = "dcr-${local.prefix}-prometheus"
  resource_group_name = module.rg.name
  location            = module.rg.location
  kind                = "Linux"
  tags                = local.base_tags

  destinations {
    monitor_account {
      monitor_account_id = azurerm_monitor_workspace.this.id
      name               = "MonitoringAccount"
    }
  }

  data_flow {
    streams      = ["Microsoft-PrometheusMetrics"]
    destinations = ["MonitoringAccount"]
  }

  data_sources {
    prometheus_forwarder {
      name    = "PrometheusDataSource"
      streams = ["Microsoft-PrometheusMetrics"]
    }
  }
}

# Associate DCR with the AKS cluster resource
resource "azurerm_monitor_data_collection_rule_association" "prometheus" {
  name                    = "dcra-${local.prefix}-prometheus"
  target_resource_id      = module.aks.resource_id
  data_collection_rule_id = azurerm_monitor_data_collection_rule.prometheus.id
}

# Monitoring Metrics Publisher — allows AKS kubelet MI to write metrics to AMW
resource "azurerm_role_assignment" "aks_metrics_publisher" {
  scope                = azurerm_monitor_workspace.this.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = module.aks.kubelet_identity.objectId

  depends_on = [module.aks]
}

# -----------------------------------------------------------------------------
# Azure Managed Grafana  (AMG)
# -----------------------------------------------------------------------------
# System-Assigned MI auto-linked to AMW; gains Monitoring Data Reader via grafana_integrations.
# -----------------------------------------------------------------------------

resource "azurerm_dashboard_grafana" "this" {
  name                              = local.grafana_name
  resource_group_name               = module.rg.name
  location                          = module.rg.location
  grafana_major_version             = var.grafana_major_version
  public_network_access_enabled     = true
  zone_redundancy_enabled           = false
  api_key_enabled                   = true
  deterministic_outbound_ip_enabled = false
  tags                              = local.base_tags

  identity {
    type = "SystemAssigned"
  }

  # Link AMW — auto-configures Prometheus data source and grants Monitoring Data Reader
  azure_monitor_workspace_integrations {
    resource_id = azurerm_monitor_workspace.this.id
  }
}

# Monitoring Data Reader — AMG MI queries metrics from AMW
resource "azurerm_role_assignment" "amg_monitoring_reader" {
  scope                = azurerm_monitor_workspace.this.id
  role_definition_name = "Monitoring Data Reader"
  principal_id         = azurerm_dashboard_grafana.this.identity[0].principal_id

  depends_on = [azurerm_dashboard_grafana.this]
}

# Grafana Admin for the terraform operator — required to import dashboards via API
resource "azurerm_role_assignment" "grafana_admin" {
  scope                = azurerm_dashboard_grafana.this.id
  role_definition_name = "Grafana Admin"
  principal_id         = data.azurerm_client_config.current.object_id

  depends_on = [azurerm_dashboard_grafana.this]
}
