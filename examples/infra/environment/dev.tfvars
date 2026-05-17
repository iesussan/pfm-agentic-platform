# =============================================================================
# Subscription & Project
# =============================================================================
subscription_id = "6ec87e86-6979-4efc-8ae2-ee572946de04"
project         = "resiliency"
environment     = "dev"
location        = "canadacentral"
location_short  = "cac"

tags = {
  team = "microsoft-platform-engineering-team"
}

tags_repo = "<PLACEHOLDER: e.g. https://github.com/org/resiliency-platform>"

developer_ip_addresses = [
  "38.25.16.168",
  "4.172.217.152",
  "167.220.149.118"
]

# =============================================================================
# Feature flags: activar/desactivar demos y sus recursos Azure
# =============================================================================
demos = {
  redis = {
    enabled = true
    namespace_access = {
      "spring-app-default" = "DataContributorWithInfo"
      "spring-app-tuned"   = "DataContributorWithInfo"
    }
  }
  pgsql = {
    enabled = true
    namespace_access = {
      "spring-app-default" = "pgsql_app_admin"
      "spring-app-tuned"   = "pgsql_app_admin"
    }
  }
  mssql = {
    enabled = true
    namespace_access = {
      "spring-app-default" = "mssql_app_admin"
      "spring-app-tuned"   = "mssql_app_admin"
    }
  }
}

# =============================================================================
# Networking
# =============================================================================
resource_group_exists  = false
virtual_network_exists = false
azure_bastion_exists   = false

virtual_network_name          = "vnet-resiliency-dev-eus2-001"
virtual_network_address_space = ["192.168.0.0/16"]

virtual_network_subnets = [
  {
    name              = "snet-aks-system"
    address_prefix    = "192.168.0.0/22"
    service_endpoints = []
    delegation        = []
  },
  {
    name              = "snet-aks-workload"
    address_prefix    = "192.168.4.0/22"
    service_endpoints = []
    delegation        = []
  },
  {
    name              = "snet-private-endpoints"
    address_prefix    = "192.168.8.0/24"
    service_endpoints = []
    delegation        = []
    private_endpoint_network_policies = "NetworkSecurityGroupEnabled"
  }
]

# =============================================================================
# Private DNS Zones
# =============================================================================
private_dns_zones = {
  acr   = { domain_name = "privatelink.azurecr.io" }
  redis = { domain_name = "privatelink.redis.cache.windows.net" }
  pgsql = { domain_name = "privatelink.postgres.database.azure.com" }
  mssql = { domain_name = "privatelink.database.windows.net" }
}

# =============================================================================
# Log Analytics
# =============================================================================
law_retention_days = 30

# =============================================================================
# Azure Managed Grafana
# =============================================================================
grafana_major_version = "11"

# =============================================================================
# Azure Cache for Redis
# =============================================================================
redis_sku_name                      = "Standard"
redis_capacity                      = 1
redis_minimum_tls_version           = "1.2"
redis_public_network_access_enabled = true
redis_azure_ad_enabled              = true

# =============================================================================
# PostgreSQL Flexible Server
# =============================================================================
pgsql_server_version       = "16"
pgsql_sku_name             = "B_Standard_B1ms"
pgsql_storage_mb           = 32768
pgsql_database_name        = "resiliencydb"
pgsql_admin_principal_type = "User"

# =============================================================================
# Azure SQL Server (MSSQL)
# =============================================================================
mssql_database_name           = "resiliencydb"
mssql_database_sku            = "S0"
mssql_database_max_size_gb    = 10
mssql_database_zone_redundant = false
mssql_admin_principal_type    = "User"

# =============================================================================
# Azure Container Registry
# =============================================================================
acr_sku = "Premium"

# =============================================================================
# AKS cluster
# =============================================================================
kubernetes_version = "1.34"
aks_network_plugin = "azure"
aks_network_policy = "azure"
aks_service_cidr   = "172.16.0.0/16"
aks_dns_service_ip = "172.16.0.10"

# --- System node pool (kube-system only) ---
aks_system_vm_size         = "Standard_D2ds_v5"
aks_system_node_count      = 2
aks_system_min_count       = 2
aks_system_max_count       = 4
aks_system_os_sku          = "AzureLinux"
aks_system_os_disk_size_gb = 128
aks_system_max_surge       = "33%"

# --- Workload node pool (spring-app + orchestrator) ---
aks_workload_vm_size         = "Standard_D4ds_v5"
aks_workload_node_count      = 2
aks_workload_min_count       = 2
aks_workload_max_count       = 5
aks_workload_os_sku          = "AzureLinux"
aks_workload_os_disk_size_gb = 128
aks_workload_max_surge       = "33%"

# --- AKS addons ---
enable_web_app_routing             = false
dns_zone_resource_id               = ""
aks_service_mesh_mode              = "Istio"
aks_istio_revisions                = ["asm-1-29"]
aks_istio_internal_ingress_enabled = false
aks_istio_external_ingress_enabled = true

# =============================================================================
# Kubernetes post-deploy
# =============================================================================
cert_manager_version = "v1.16.1"
letsencrypt_email    = "platform@example.com"

kubernetes_namespaces = {
  "resiliency-test" = {
    service_account_name = "resiliency-test"
    role_assignments = [
      { scope_key = "dcr_prometheus", role_definition_name = "Monitoring Metrics Publisher" },
      { scope_key = "amw",            role_definition_name = "Monitoring Metrics Publisher" }
    ]
  }
  "spring-app-default" = {
    service_account_name = "spring-app-default"
    role_assignments = [
      { scope_key = "dcr_prometheus", role_definition_name = "Monitoring Metrics Publisher" },
      { scope_key = "amw",            role_definition_name = "Monitoring Metrics Publisher" }
    ]
  }
  "spring-app-tuned" = {
    service_account_name = "spring-app-tuned"
    role_assignments = [
      { scope_key = "dcr_prometheus", role_definition_name = "Monitoring Metrics Publisher" },
      { scope_key = "amw",            role_definition_name = "Monitoring Metrics Publisher" }
    ]
  }
}
