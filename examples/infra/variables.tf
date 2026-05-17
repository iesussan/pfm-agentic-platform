# =============================================================================
# Variables — Resiliency Testing Platform
# =============================================================================

# -----------------------------------------------------------------------------
# Global
# -----------------------------------------------------------------------------

variable "subscription_id" {
  description = "Azure Subscription ID where all resources are deployed."
  type        = string
}

variable "project" {
  description = "Short project identifier. Used as prefix in all resource names (lowercase, no spaces)."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]{2,12}$", var.project))
    error_message = "project must be 2-12 lowercase alphanumeric characters or hyphens."
  }
}

variable "environment" {
  description = "Deployment environment. Controls naming and may gate certain features."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "location" {
  description = "Primary Azure region for all resources."
  type        = string

  validation {
    condition     = can(regex("^(eastus|eastus2|centralus|westus|westus2|canadacentral|westeurope|northeurope|uksouth)$", var.location))
    error_message = "location must be a supported Azure region."
  }
}

variable "location_short" {
  description = "Short code appended to resource names to identify the region (e.g., eus2, cus, weu)."
  type        = string

  validation {
    condition     = can(regex("^[a-z]{2,6}$", var.location_short))
    error_message = "location_short must be 2-6 lowercase letters."
  }
}

variable "tags" {
  description = "Additional tags merged onto every resource. Base tags (project, environment, managed_by) are always applied."
  type        = map(string)
  default     = {}
}

variable "tags_repo" {
  description = "Repository URL or name tagged on resources for traceability."
  type        = string
  default     = ""
}

# -----------------------------------------------------------------------------
# Access control
# -----------------------------------------------------------------------------

variable "developer_ip_addresses" {
  description = <<-EOT
    List of public IP addresses (without /32) allowed to reach:
      - AKS API server (authorized_ip_ranges)
      - ACR public endpoint (network_rule_set ip_rule)
    Include both developer workstation IPs and CI/CD agent IPs.
  EOT
  type        = list(string)

  validation {
    condition = alltrue([
      for ip in var.developer_ip_addresses :
      can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}$", ip))
    ])
    error_message = "Each developer_ip_addresses entry must be a plain IPv4 address without a subnet mask."
  }
}

# -----------------------------------------------------------------------------
# Resource Group
# -----------------------------------------------------------------------------

variable "resource_group_exists" {
  description = "Set to true if the Resource Group already exists and must not be re-created."
  type        = bool
  default     = false
}

# -----------------------------------------------------------------------------
# Networking
# -----------------------------------------------------------------------------

variable "virtual_network_exists" {
  description = "Set to true if the Virtual Network already exists and must not be re-created."
  type        = bool
  default     = false
}

variable "azure_bastion_exists" {
  description = "Set to true if the AzureBastionSubnet already exists; its creation will be skipped."
  type        = bool
  default     = false
}

variable "virtual_network_name" {
  description = "Name of the Virtual Network resource."
  type        = string
}

variable "virtual_network_address_space" {
  description = "List of CIDR blocks that form the address space of the Virtual Network."
  type        = list(string)

  validation {
    condition = alltrue([
      for addr in var.virtual_network_address_space :
      can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/[0-9]{1,2}$", addr))
    ])
    error_message = "Each entry in virtual_network_address_space must be a valid CIDR block."
  }
}

variable "virtual_network_subnets" {
  description = "List of subnet definitions to create inside the Virtual Network."
  type = list(object({
    name              = string
    address_prefix    = string
    service_endpoints = list(string)
    delegation = optional(list(object({
      name                    = string
      service_delegation_name = string
      actions                 = list(string)
    })), [])
  }))
  default = []

  validation {
    condition = alltrue([
      for subnet in var.virtual_network_subnets :
      can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/[0-9]{1,2}$", subnet.address_prefix))
    ])
    error_message = "Each subnet address_prefix must be a valid CIDR block."
  }
}

# -----------------------------------------------------------------------------
# ACR
# -----------------------------------------------------------------------------

variable "acr_sku" {
  description = "SKU tier of the Azure Container Registry. Premium is required for private endpoints and geo-replication."
  type        = string
  default     = "Premium"

  validation {
    condition     = contains(["Basic", "Standard", "Premium"], var.acr_sku)
    error_message = "acr_sku must be one of: Basic, Standard, Premium."
  }
}

# -----------------------------------------------------------------------------
# Private DNS Zones
# -----------------------------------------------------------------------------

variable "private_dns_zones" {
  description = <<-EOT
    Mapa de Private DNS Zones a crear y vincular a la VNet.
    La clave es un nombre simbólico usado para referenciar la zona en módulos
    (e.g. "acr", "redis"). domain_name es el FQDN de la zona privatelink.
    Ejemplos de dominios comunes:
      acr      = "privatelink.azurecr.io"
      redis    = "privatelink.redis.cache.windows.net"
      postgres = "privatelink.postgres.database.azure.com"
      sql      = "privatelink.database.windows.net"
      keyvault = "privatelink.vaultcore.azure.net"
  EOT
  type = map(object({
    domain_name = string
  }))
  default = {
    acr   = { domain_name = "privatelink.azurecr.io" }
    redis = { domain_name = "privatelink.redis.cache.windows.net" }
  }
}

variable "aks_service_cidr" {
  description = <<-EOT
    CIDR used for Kubernetes Service ClusterIPs.
    Must NOT overlap with the VNet address space or any connected network.
    Typical value: 172.16.0.0/16 or 192.168.0.0/16.
  EOT
  type        = string
  default     = "172.16.0.0/16"

  validation {
    condition     = can(cidrhost(var.aks_service_cidr, 0))
    error_message = "aks_service_cidr must be a valid CIDR block."
  }
}

variable "aks_dns_service_ip" {
  description = "IP address for the Kubernetes DNS service (kube-dns / CoreDNS). Must be within aks_service_cidr and typically its 10th address."
  type        = string
  default     = "172.16.0.10"

  validation {
    condition     = can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}$", var.aks_dns_service_ip))
    error_message = "aks_dns_service_ip must be a valid IPv4 address."
  }
}

# -----------------------------------------------------------------------------
# AKS — Cluster
# -----------------------------------------------------------------------------

variable "kubernetes_version" {
  description = "Kubernetes version for the control plane and node pools. Use 'az aks get-versions --location <region>' to list available versions."
  type        = string
  default     = "1.31"
}

variable "aks_network_plugin" {
  description = "Network plugin used by AKS. 'azure' (CNI) is required for Azure Network Policy and gives pods real VNet IPs."
  type        = string
  default     = "azure"

  validation {
    condition     = contains(["azure", "kubenet", "none"], var.aks_network_plugin)
    error_message = "aks_network_plugin must be one of: azure, kubenet, none."
  }
}

variable "aks_network_policy" {
  description = "Network policy engine for AKS pod-level traffic control. 'azure' requires network_plugin = 'azure'."
  type        = string
  default     = "azure"

  validation {
    condition     = contains(["azure", "calico", "cilium"], var.aks_network_policy)
    error_message = "aks_network_policy must be one of: azure, calico, cilium."
  }
}

# -----------------------------------------------------------------------------
# AKS — System node pool
# -----------------------------------------------------------------------------

variable "aks_system_vm_size" {
  description = "VM SKU for the system node pool. Runs kube-system components only. D-series v5 recommended for AzureLinux."
  type        = string
  default     = "Standard_D2ds_v5"
}

variable "aks_system_node_count" {
  description = "Initial node count for the system pool (before autoscaler adjusts)."
  type        = number
  default     = 2

  validation {
    condition     = var.aks_system_node_count >= 1
    error_message = "aks_system_node_count must be at least 1."
  }
}

variable "aks_system_min_count" {
  description = "Minimum node count for the system pool autoscaler."
  type        = number
  default     = 2
}

variable "aks_system_max_count" {
  description = "Maximum node count for the system pool autoscaler."
  type        = number
  default     = 4
}

variable "aks_system_os_sku" {
  description = "OS SKU for the system node pool VMs. AzureLinux is the recommended minimal footprint distro for AKS."
  type        = string
  default     = "AzureLinux"
}

variable "aks_system_os_disk_size_gb" {
  description = "OS disk size in GB for system node pool VMs. 0 uses the Azure default for the selected VM SKU."
  type        = number
  default     = 128
}

variable "aks_system_max_surge" {
  description = "Maximum surge nodes (count or %) allowed during system pool upgrades. '33%' adds ~1 extra node per 3 existing."
  type        = string
  default     = "33%"
}

# -----------------------------------------------------------------------------
# AKS — Workload node pool
# -----------------------------------------------------------------------------

variable "aks_workload_vm_size" {
  description = "VM SKU for the workload node pool. Runs spring-app replicas and the test orchestrator. D4ds_v5 recommended for resiliency tests."
  type        = string
  default     = "Standard_D4ds_v5"
}

variable "aks_workload_node_count" {
  description = "Initial node count for the workload pool."
  type        = number
  default     = 2

  validation {
    condition     = var.aks_workload_node_count >= 1
    error_message = "aks_workload_node_count must be at least 1."
  }
}

variable "aks_workload_min_count" {
  description = "Minimum node count for the workload pool autoscaler."
  type        = number
  default     = 1
}

variable "aks_workload_max_count" {
  description = "Maximum node count for the workload pool autoscaler."
  type        = number
  default     = 5
}

variable "aks_workload_os_sku" {
  description = "OS SKU for the workload node pool VMs."
  type        = string
  default     = "AzureLinux"
}

variable "aks_workload_os_disk_size_gb" {
  description = "OS disk size in GB for workload node pool VMs."
  type        = number
  default     = 128
}

variable "aks_workload_max_surge" {
  description = "Maximum surge nodes (count or %) allowed during workload pool upgrades."
  type        = string
  default     = "33%"
}

# -----------------------------------------------------------------------------
# AKS — Addons
# -----------------------------------------------------------------------------

variable "enable_web_app_routing" {
  description = <<-EOT
    Enable the Web App Routing addon (managed NGINX ingress + cert-manager + external-dns).
    Set to true only if you have an existing Azure DNS Zone and provide dns_zone_resource_id.
    For the resiliency testing platform, this is optional — services are typically internal.
  EOT
  type        = bool
  default     = false
}

variable "dns_zone_resource_id" {
  description = "Resource ID of the Azure DNS Zone used by Web App Routing. Required when enable_web_app_routing = true."
  type        = string
  default     = ""

  validation {
    condition = (
      var.enable_web_app_routing == false ||
      (var.enable_web_app_routing == true && var.dns_zone_resource_id != "")
    )
    error_message = "dns_zone_resource_id is required when enable_web_app_routing = true."
  }
}

variable "aks_service_mesh_mode" {
  description = "Service mesh mode for the AKS cluster. 'Istio' enables the managed Istio addon (ASM). 'Disabled' turns it off."
  type        = string
  default     = "Istio"

  validation {
    condition     = contains(["Istio", "Disabled"], var.aks_service_mesh_mode)
    error_message = "aks_service_mesh_mode must be 'Istio' or 'Disabled'."
  }
}

variable "aks_istio_revisions" {
  description = "List of Istio control-plane revisions to deploy (e.g. [\"asm-1-22\"]). Supports canary upgrades with two active revisions."
  type        = list(string)
  default     = ["asm-1-27"]
}

variable "aks_istio_internal_ingress_enabled" {
  description = "Enable the Istio internal ingress gateway. Exposes services inside the VNet without a public IP."
  type        = bool
  default     = true
}

variable "aks_istio_external_ingress_enabled" {
  description = "Enable the Istio external ingress gateway. Exposes services with a public IP. Not recommended for resiliency tests that don't require external access."
  type        = bool
  default     = false
}


# -----------------------------------------------------------------------------
# Log Analytics
# -----------------------------------------------------------------------------

variable "law_retention_days" {
  description = "Data retention in days for the Log Analytics Workspace. Minimum 30, maximum 730."
  type        = number
  default     = 30

  validation {
    condition     = var.law_retention_days >= 30 && var.law_retention_days <= 730
    error_message = "law_retention_days must be between 30 and 730."
  }
}

# -----------------------------------------------------------------------------
# Grafana
# -----------------------------------------------------------------------------

variable "grafana_major_version" {
  description = "Major version of Azure Managed Grafana to deploy. Allowed values: 11, 12."
  type        = string
  default     = "12"

  validation {
    condition     = contains(["11", "12"], var.grafana_major_version)
    error_message = "grafana_major_version must be 11 or 12."
  }
}

variable "grafana_folder_name" {
  description = "Name of the Grafana folder where chaos resiliency dashboards are organized."
  type        = string
  default     = "Chaos Resiliency"
}

variable "grafana_dashboards_enabled" {
  description = "Deploy chaos resiliency dashboards to Azure Managed Grafana. Set to false to skip dashboard provisioning."
  type        = bool
  default     = true
}

# -----------------------------------------------------------------------------
# Post-Deploy — Kubernetes
# -----------------------------------------------------------------------------

variable "cert_manager_version" {
  description = "Helm chart version of cert-manager to install. Check https://artifacthub.io/packages/helm/cert-manager/cert-manager for latest."
  type        = string
  default     = "v1.16.1"
}

variable "chaos_mesh_version" {
  description = "Chaos Mesh Helm chart version. Must be compatible with Azure Chaos Studio. See https://learn.microsoft.com/azure/chaos-studio/chaos-studio-versions"
  type        = string
  default     = "2.8.2"
}

variable "otel_collector_chart_version" {
  description = "OpenTelemetry Collector Helm chart version (contrib distribution). Image tag resolved via chart appVersion."
  type        = string
  default     = "0.152.0"
}

variable "ksm_chart_version" {
  description = "kube-state-metrics Helm chart version for the CRS-only WorkflowNode exporter. Requires v5.15+ (KSM v2.10+ with CRS support)."
  type        = string
  default     = "5.29.0"
}

variable "letsencrypt_email" {
  description = "Email address registered with Let's Encrypt ACME. Used for certificate expiry notifications."
  type        = string
}

# -----------------------------------------------------------------------------
# Workload Identity
# -----------------------------------------------------------------------------

variable "kubernetes_namespaces" {
  description = <<-EOT
    Mapa de namespaces de Kubernetes a crear en el post-deploy.
    Cada entrada define:
      - service_account_name: SA vinculado al UAMI vía Federated Identity Credential.
      - role_assignments: permisos Azure RBAC asignados al UAMI del namespace.
          scope_key referencia una clave de local.namespace_scope_map (e.g. "amw", "dcr_prometheus").
    El acceso a servicios de plano de datos (Redis, SQL, etc.) se configura en var.demos.
  EOT
  type = map(object({
    service_account_name = string
    role_assignments = optional(list(object({
      scope_key            = string
      role_definition_name = string
    })), [])
  }))
  default = {
    "resiliency-test" = {
      service_account_name = "resiliency-test"
      role_assignments = [
        { scope_key = "dcr_prometheus", role_definition_name = "Monitoring Metrics Publisher" },
        { scope_key = "amw",            role_definition_name = "Monitoring Metrics Publisher" },
      ]
    }
    "spring-app-default" = {
      service_account_name = "spring-app-default"
      role_assignments = [
        { scope_key = "dcr_prometheus", role_definition_name = "Monitoring Metrics Publisher" },
        { scope_key = "amw",            role_definition_name = "Monitoring Metrics Publisher" },
      ]
    }
    "spring-app-tuned" = {
      service_account_name = "spring-app-tuned"
      role_assignments = [
        { scope_key = "dcr_prometheus", role_definition_name = "Monitoring Metrics Publisher" },
        { scope_key = "amw",            role_definition_name = "Monitoring Metrics Publisher" },
      ]
    }
  }

  validation {
    condition = alltrue([
      for ns, cfg in var.kubernetes_namespaces :
      can(regex("^[a-z0-9-]{1,63}$", ns)) &&
      can(regex("^[a-z0-9-]{1,63}$", cfg.service_account_name))
    ])
    error_message = "Cada namespace y service_account_name deben ser nombres Kubernetes válidos: lowercase, alfanumérico y guiones, máximo 63 caracteres."
  }
}

# =============================================================================
# Demos — Feature Flags
# =============================================================================

variable "demos" {
  description = <<-EOT
    Feature flags para los demos de resiliencia.
    Cada clave activa/desactiva un módulo Azure completo y define qué namespaces
    reciben acceso a su plano de datos.

    Claves soportadas: redis, pgsql, mssql.
      enabled:          true = módulo aprovisionado + permisos activos.
      namespace_access: semántica por servicio:
        redis → nombre de la Redis access policy (aplicado por Terraform vía cache_access_policy_assignments).
        pgsql → nombre del rol PostgreSQL a GRANT-ear post-provisioning (informativo; Terraform solo registra el UAMI como ad_administrator).
        mssql → nombre del rol SQL a GRANT-ear post-provisioning (informativo; Terraform agrega el UAMI como member del Entra ID Group que es admin del servidor).
  EOT
  type = map(object({
    enabled          = bool
    namespace_access = optional(map(string), {})
  }))
  default = {}

  validation {
    condition     = alltrue([for k in keys(var.demos) : contains(["redis", "pgsql", "mssql"], k)])
    error_message = "demos solo acepta las claves: redis, pgsql, mssql. Elimine claves no soportadas."
  }
}

# =============================================================================
# Azure Cache for Redis
# =============================================================================

variable "redis_name" {
  description = <<-EOT
    Nombre de la instancia de Azure Cache for Redis (debe ser globalmente único).
    Si es null se calcula como "redis-<prefix>" (e.g. "redis-resiliency-dev").
  EOT
  type    = string
  default = null
}

variable "redis_sku_name" {
  description = "SKU de Azure Cache for Redis. Standard C1 es el mínimo con replicación."
  type        = string
  default     = "Standard"

  validation {
    condition     = contains(["Basic", "Standard", "Premium"], var.redis_sku_name)
    error_message = "redis_sku_name debe ser Basic, Standard o Premium."
  }
}

variable "redis_capacity" {
  description = <<-EOT
    Capacidad del caché (tamaño de la instancia).
    Basic/Standard: 0=250 MB, 1=1 GB, 2=2.5 GB, 3=6 GB, 4=13 GB, 5=26 GB, 6=53 GB.
    Premium:        1=6 GB,   2=13 GB, 3=26 GB,  4=53 GB.
  EOT
  type    = number
  default = 1
}

variable "redis_minimum_tls_version" {
  description = "Versión mínima de TLS para conexiones al caché."
  type        = string
  default     = "1.2"
}

variable "redis_public_network_access_enabled" {
  description = <<-EOT
    Habilita acceso público a Redis. Deshabilitar y configurar
    un Private Endpoint para ambientes de producción.
  EOT
  type    = bool
  default = false
}

variable "redis_zones" {
  description = "Zonas de disponibilidad para Redis (solo SKU Premium). Null deshabilita el pinning de zonas."
  type        = list(string)
  default     = null
}

variable "redis_azure_ad_enabled" {
  description = <<-EOT
    Habilita autenticación Microsoft Entra ID en el plano de datos de Redis.
    Requerido para que los pods con Workload Identity accedan sin contraseñas.
    Nota: acceso de datos se controla vía cache_access_policy_assignments (no Azure RBAC).
  EOT
  type    = bool
  default = true
}

# =============================================================================
# PostgreSQL Flexible Server
# =============================================================================

variable "pgsql_name" {
  description = "Nombre del PostgreSQL Flexible Server (globalmente único). Null → 'pgsql-<prefix>'."
  type        = string
  default     = null
}

variable "pgsql_admin_principal_type" {
  description = <<-EOT
    Tipo de la identidad que ejecuta Terraform, registrada como AD administrator de PostgreSQL.
    "ServicePrincipal" → SP o Managed Identity (CI/CD, GitHub Actions).
    "User"             → usuario interactivo (az login, developer local).
  EOT
  type    = string
  default = "ServicePrincipal"

  validation {
    condition     = contains(["ServicePrincipal", "User", "Group"], var.pgsql_admin_principal_type)
    error_message = "pgsql_admin_principal_type debe ser ServicePrincipal, User o Group."
  }
}

variable "pgsql_server_version" {
  description = "Versión del motor PostgreSQL."
  type        = string
  default     = "16"

  validation {
    condition     = contains(["14", "15", "16"], var.pgsql_server_version)
    error_message = "pgsql_server_version debe ser 14, 15 o 16."
  }
}

variable "pgsql_sku_name" {
  description = "SKU del servidor: 'B_Standard_B1ms' (burstable/dev), 'GP_Standard_D2s_v3' (general purpose)."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "pgsql_storage_mb" {
  description = "Almacenamiento inicial en MB (mínimo 32768)."
  type        = number
  default     = 32768
}

variable "pgsql_database_name" {
  description = "Nombre de la base de datos a crear en el servidor."
  type        = string
  default     = "resiliencydb"
}


# =============================================================================
# Azure SQL Server (MSSQL)
# =============================================================================
# Auth: Entra ID-only (azuread_authentication_only = true).
# Multi-admin: Azure SQL solo acepta UN admin Entra ID por servidor — usamos
# un Entra ID Group como admin y agregamos múltiples UAMIs como members del
# group para lograr efecto de co-administradores.

variable "mssql_name" {
  description = <<-EOT
    Nombre del Azure SQL Server (globalmente único). Null → 'mssql-<prefix>'.
  EOT
  type    = string
  default = null
}

variable "mssql_admin_principal_type" {
  description = <<-EOT
    Tipo de la identidad que ejecuta Terraform, agregada como member del Entra ID Group
    que es admin del SQL Server.
    "ServicePrincipal" → SP o Managed Identity (CI/CD, GitHub Actions).
    "User"             → usuario interactivo (az login, developer local).
  EOT
  type    = string
  default = "ServicePrincipal"

  validation {
    condition     = contains(["ServicePrincipal", "User", "Group"], var.mssql_admin_principal_type)
    error_message = "mssql_admin_principal_type debe ser ServicePrincipal, User o Group."
  }
}

variable "mssql_database_name" {
  description = "Nombre de la base de datos a crear en el servidor."
  type        = string
  default     = "resiliencydb"
}

variable "mssql_database_sku" {
  description = <<-EOT
    SKU de la base de datos:
      'S0', 'S1', 'S2'    → Standard DTU (predecible, dev/QA).
      'GP_S_Gen5_2'       → Serverless General Purpose (auto-pause, cost-optimized para dev).
      'GP_Gen5_2'         → General Purpose provisioned.
  EOT
  type    = string
  default = "S0"
}

variable "mssql_database_max_size_gb" {
  description = "Tamaño máximo de la base de datos en GB."
  type        = number
  default     = 10
}

variable "mssql_database_zone_redundant" {
  description = "Zone redundancy para la database (true en GP/BC SKUs, false en S0)."
  type        = bool
  default     = false
}
