# =============================================================================
# Outputs — Resiliency Testing Platform
# =============================================================================
# These outputs are consumed by:
#   - CI/CD pipelines (kubeconfig, ACR login server)
#   - prom-push configuration (AMW ingestion endpoint)
#   - Grafana dashboard setup (AMG endpoint, AMW query endpoint)
#   - Post-provisioning scripts
# =============================================================================

# -----------------------------------------------------------------------------
# Resource Group
# -----------------------------------------------------------------------------

output "resource_group_name" {
  description = "Name of the resource group containing all platform resources."
  value       = module.rg.name
}

output "resource_group_id" {
  description = "Resource ID of the resource group."
  value       = module.rg.id
}

# -----------------------------------------------------------------------------
# Networking
# -----------------------------------------------------------------------------

output "vnet_id" {
  description = "Resource ID of the Virtual Network."
  value       = module.vnet.azure_virtual_network_id
}

output "vnet_name" {
  description = "Name of the Virtual Network."
  value       = module.vnet.azure_virtual_network_name
}

output "subnet_ids" {
  description = "Map of subnet name => resource ID for all subnets in the VNet."
  value       = module.vnet.subnet_ids
}

# -----------------------------------------------------------------------------
# AKS
# -----------------------------------------------------------------------------

output "aks_cluster_name" {
  description = "Name of the AKS cluster."
  value       = module.aks.name
}

output "aks_cluster_id" {
  description = "Resource ID of the AKS cluster."
  value       = module.aks.resource_id
}

output "aks_oidc_issuer_url" {
  description = "OIDC issuer URL for the AKS cluster. Used to configure Workload Identity federated credentials."
  value       = module.aks.oidc_issuer_profile_issuer_url
}

output "aks_kubelet_identity_object_id" {
  description = "Object ID of the AKS kubelet Managed Identity. Used to verify role assignments."
  value       = module.aks.kubelet_identity.objectId
}

output "aks_get_credentials_command" {
  description = "az CLI command to configure kubectl for this cluster."
  value       = "az aks get-credentials --resource-group ${module.rg.name} --name ${module.aks.name} --overwrite-existing"
}

# -----------------------------------------------------------------------------
# ACR
# -----------------------------------------------------------------------------

output "acr_login_server" {
  description = "Login server URL for the Azure Container Registry (e.g., acrresiliencydeveus2.azurecr.io)."
  value       = module.acr.resource.login_server
}

output "acr_resource_id" {
  description = "Resource ID of the ACR instance."
  value       = module.acr.resource_id
}

output "acr_push_command" {
  description = "Example command to log in and push an image to ACR."
  value       = "az acr login --name ${module.acr.resource.login_server} && docker push ${module.acr.resource.login_server}/<image>:<tag>"
}

# -----------------------------------------------------------------------------
# Azure Monitor Workspace (Managed Prometheus)
# -----------------------------------------------------------------------------

output "amw_resource_id" {
  description = "Resource ID of the Azure Monitor Workspace."
  value       = azurerm_monitor_workspace.this.id
}

output "amw_query_endpoint" {
  description = <<-EOT
    Prometheus query endpoint for the Azure Monitor Workspace.
    Use this as the Prometheus server URL when configuring Grafana data sources manually.
    Format: https://<amw-name>.<region>.prometheus.monitor.azure.com
  EOT
  value       = azurerm_monitor_workspace.this.query_endpoint
}

output "amw_default_dce_id" {
  description = <<-EOT
    ARM resource ID of the default Data Collection Endpoint auto-created by the AMW.
    Use with 'az monitor data-collection endpoint show --ids <this>' to retrieve the
    logs_ingestion_endpoint URL needed for Prometheus remote-write.
  EOT
  value       = azurerm_monitor_workspace.this.default_data_collection_endpoint_id
}

output "amw_dcr_immutable_id" {
  description = <<-EOT
    Immutable ID of the Prometheus Data Collection Rule.
    Combined with the DCE ingestion endpoint, forms the remote-write URL:
      {dce_logs_ingestion_endpoint}/dataCollectionRules/{this}/streams/Microsoft-PrometheusMetrics/api/v1/write
  EOT
  value       = azurerm_monitor_data_collection_rule.prometheus.immutable_id
}

# -----------------------------------------------------------------------------
# Azure Managed Grafana
# -----------------------------------------------------------------------------

output "amg_endpoint" {
  description = "HTTPS endpoint of the Azure Managed Grafana instance. Open this in a browser to access Grafana."
  value       = azurerm_dashboard_grafana.this.endpoint
}

output "amg_resource_id" {
  description = "Resource ID of the Azure Managed Grafana instance."
  value       = azurerm_dashboard_grafana.this.id
}

output "amg_principal_id" {
  description = "Principal ID of the Managed Grafana system-assigned identity. Used to verify role assignments."
  value       = azurerm_dashboard_grafana.this.identity[0].principal_id
}

# -----------------------------------------------------------------------------
# Grafana — Dashboards (v0.7.0)
# -----------------------------------------------------------------------------

output "grafana_folder_uid" {
  description = "UID of the Chaos Resiliency folder in Grafana."
  value       = try(grafana_folder.chaos_resiliency[0].uid, "")
}

output "grafana_dashboard_urls" {
  description = "Map of dashboard filename to full URL in Azure Managed Grafana."
  value = {
    for k, d in grafana_dashboard.chaos :
    k => d.url
  }
}

output "grafana_datasource_uid" {
  description = "UID of the Prometheus datasource created for chaos dashboards."
  value       = try(grafana_data_source.prometheus[0].uid, "")
}

# -----------------------------------------------------------------------------
# Log Analytics
# -----------------------------------------------------------------------------

output "law_workspace_id" {
  description = "Workspace ID (GUID) of the Log Analytics Workspace."
  value       = module.law.resource.workspace_id
  sensitive   = true
}

output "law_resource_id" {
  description = "Resource ID of the Log Analytics Workspace."
  value       = module.law.resource_id
}

# -----------------------------------------------------------------------------
# Deployment — consumed by deploy/deploy-apps.sh
# -----------------------------------------------------------------------------

output "acr_name" {
  description = "Name of the Azure Container Registry (for az acr build --registry)."
  value       = module.acr.name
}

output "redis_hostname" {
  description = "FQDN of the Azure Cache for Redis instance. Empty when Redis demo is disabled."
  value       = try(one(module.redis[*].resource.hostname), "")
  sensitive   = true
}

output "redis_ssl_port" {
  description = "SSL port of the Azure Cache for Redis instance (typically 6380). 0 when disabled."
  value       = try(one(module.redis[*].resource.ssl_port), 0)
  sensitive   = true
}

output "pgsql_server_fqdn" {
  description = "FQDN of the PostgreSQL Flexible Server. Empty when PGSQL demo is disabled."
  value       = try(one(module.pgsql[*].fqdn), "")
  sensitive   = true
}

output "pgsql_database_name" {
  description = "Name of the PostgreSQL database."
  value       = var.pgsql_database_name
}

output "mssql_server_fqdn" {
  description = "FQDN of the Azure SQL Server. Empty when MSSQL demo is disabled."
  value       = try(one(module.mssql[*].resource.fully_qualified_domain_name), "")
  sensitive   = true
}

output "mssql_server_name" {
  description = "Name of the Azure SQL Server. Empty when MSSQL demo is disabled."
  value       = try(one(module.mssql[*].resource_name), "")
}

output "mssql_database_name" {
  description = "Name of the SQL database."
  value       = var.mssql_database_name
}

output "mssql_admin_group_name" {
  description = "Display name of the Entra ID Group that is admin of the SQL Server. Empty when disabled."
  value       = try(one(azuread_group.mssql_admins[*].display_name), "")
}

output "mssql_admin_group_object_id" {
  description = "Object ID of the Entra ID Group admin of the SQL Server. Empty when disabled."
  value       = try(one(azuread_group.mssql_admins[*].object_id), "")
}

output "namespace_uami_client_ids" {
  description = "Map of namespace name → UAMI client_id. Used for ServiceAccount annotations (azure.workload.identity/client-id)."
  sensitive   = true
  value = {
    for ns, identity in azurerm_user_assigned_identity.namespace :
    ns => identity.client_id
  }
}

output "namespace_uami_principal_ids" {
  description = "Map of namespace name → UAMI principal_id (object ID). Used as Redis username for Entra ID auth."
  sensitive   = true
  value = {
    for ns, identity in azurerm_user_assigned_identity.namespace :
    ns => identity.principal_id
  }
}

output "namespace_uami_names" {
  description = "Map of namespace name → UAMI name. Used as PostgreSQL DB username for Entra ID auth."
  value = {
    for ns, identity in azurerm_user_assigned_identity.namespace :
    ns => identity.name
  }
}

output "namespace_service_account_names" {
  description = "Map of namespace name → Kubernetes ServiceAccount name. Must match FederatedIdentityCredential subject."
  value = {
    for ns, cfg in var.kubernetes_namespaces :
    ns => cfg.service_account_name
  }
}

output "istio_revision" {
  description = "Active Istio control-plane revision for sidecar injection labels."
  value       = try(var.aks_istio_revisions[0], "")
}

output "demos_enabled" {
  description = "Map of demo key → enabled boolean. Used by deploy-apps.sh to auto-detect which demos to deploy."
  value = {
    for k, v in var.demos : k => v.enabled
  }
}

# -----------------------------------------------------------------------------
# Quick-start summary
# -----------------------------------------------------------------------------

output "next_steps" {
  description = "Ordered list of post-provisioning commands."
  value       = <<-EOT
    ============================================================
    Post-provisioning checklist
    ============================================================

    1. Configure kubectl:
       az aks get-credentials \
         --resource-group ${module.rg.name} \
         --name ${module.aks.name} \
         --overwrite-existing

    2. Verify Managed Prometheus is scraping:
       kubectl get pods -n kube-system | grep ama-metrics

    3. Open Grafana:
       ${azurerm_dashboard_grafana.this.endpoint}

    4. Verify AMW data source in Grafana:
       Connections → Data sources → Azure Monitor Managed Service for Prometheus
       Server URL: ${azurerm_monitor_workspace.this.query_endpoint}

    5. Convert kubeconfig for Azure RBAC:
       kubelogin convert-kubeconfig -l azurecli

    6. Deploy demo applications (builds, pushes, and applies K8s manifests):
       ./deploy/deploy-apps.sh                    # all enabled demos
       ./deploy/deploy-apps.sh redis              # redis demo only
       ./deploy/deploy-apps.sh redis --skip-build # skip image build

    7. Verify deployment status:
       ./deploy/deploy-apps.sh --status

    8. Test connectivity via Istio Gateway:
       GATEWAY_IP=$(kubectl get svc -n aks-istio-ingress -l istio \
         -o jsonpath='{.items[0].status.loadBalancer.ingress[0].ip}')
       curl -s -H "Host: redis-default.demo.local" "http://$${GATEWAY_IP}/actuator/health"

    ============================================================
  EOT
}
