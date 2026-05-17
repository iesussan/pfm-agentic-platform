# -----------------------------------------------------------------------------
# AKS Cluster  (AVM)
# -----------------------------------------------------------------------------

module "aks" {
  source  = "Azure/avm-res-containerservice-managedcluster/azurerm"
  version = "0.5.3"

  name               = "aks-${local.prefix}-${var.location_short}"
  location           = module.rg.location
  parent_id          = module.rg.id
  dns_prefix         = replace(local.prefix, "-", "")
  kubernetes_version = var.kubernetes_version
  enable_telemetry   = false

  # System-Assigned MI for AKS; kubelet gets its own auto-created MI (used for ACR pull + AMA).
  managed_identities = {
    system_assigned = true
  }

  enable_rbac            = true
  disable_local_accounts = true

  # Entra ID: managed AAD + Azure RBAC for K8s authorization.
  # admin_group_object_ids acepta usuarios, SPs y grupos — el provisioner
  # recibe Cluster Admin. disable_local_accounts elimina credenciales estáticas.
  aad_profile = {
    managed                = true
    enable_azure_rbac      = true
    tenant_id              = data.azurerm_client_config.current.tenant_id
    admin_group_object_ids = [data.azurerm_client_config.current.object_id]
  }

  # ── Control plane access ─────────────────────────────────────────────────
  # Public API server locked to known IPs. Add CI/CD agent IPs for pipeline runs.
  api_server_access_profile = {
    authorized_ip_ranges = local.aks_authorized_ip_ranges
  }

  # ── OIDC + Workload Identity ──────────────────────────────────────────────
  # Required for pods to authenticate to Azure services without static secrets.
  oidc_issuer_profile = {
    enabled = true
  }

  security_profile = {
    workload_identity = {
      enabled = true
    }
  }

  # ── Networking ────────────────────────────────────────────────────────────
  # Azure CNI: pods get real VNet IPs. Separate subnets per pool for independent NSG/scaling.
  network_profile = {
    network_plugin = var.aks_network_plugin
    network_policy = var.aks_network_policy
    service_cidr   = var.aks_service_cidr
    dns_service_ip = var.aks_dns_service_ip
  }

  # ── System node pool ──────────────────────────────────────────────────────
  # Tainted CriticalAddonsOnly=true:NoSchedule — kube-system only, no app pods.
  default_agent_pool = {
    name                = "system"
    vm_size             = var.aks_system_vm_size
    count_of            = var.aks_system_node_count
    vnet_subnet_id      = module.vnet.subnet_ids["snet-aks-system"]
    enable_auto_scaling = true
    min_count           = var.aks_system_min_count
    max_count           = var.aks_system_max_count
    os_sku              = var.aks_system_os_sku
    os_disk_size_gb     = var.aks_system_os_disk_size_gb
    upgrade_settings = {
      max_surge = var.aks_system_max_surge
    }
    node_labels = {
      "node-role" = "system"
    }
  }

  # ── User node pools ───────────────────────────────────────────────────────
  agent_pools = {

    # Workload pool: spring-app (default + tuned) and resiliency-test orchestrator.
    workload = {
      name                = "workload"
      vm_size             = var.aks_workload_vm_size
      count_of            = var.aks_workload_node_count
      vnet_subnet_id      = module.vnet.subnet_ids["snet-aks-workload"]
      enable_auto_scaling = true
      min_count           = var.aks_workload_min_count
      max_count           = var.aks_workload_max_count
      mode                = "User"
      os_sku              = var.aks_workload_os_sku
      os_disk_size_gb     = var.aks_workload_os_disk_size_gb
      node_labels = {
        "node-role"     = "workload"
        "workload-type" = "app"
      }
      upgrade_settings = {
        max_surge = var.aks_workload_max_surge
      }
    }
  }

  # ── Addons ────────────────────────────────────────────────────────────────

  # Container Insights: pod/node logs and basic metrics → Log Analytics.
  addon_profile_oms_agent = {
    enabled = true
    config = {
      log_analytics_workspace_resource_id = module.law.resource_id
    }
  }

  # Managed Prometheus: ama-metrics DaemonSet remote-writes to AMW ingestion URL.
  azure_monitor_profile = {
    metrics = {
      enabled = true
    }
  }
  prometheus_workspace_id = azurerm_monitor_workspace.this.id

  # Web App Routing: managed NGINX ingress + cert-manager + external-dns.
  ingress_profile = {
    web_app_routing = {
      enabled               = var.enable_web_app_routing
      dns_zone_resource_ids = var.enable_web_app_routing ? [var.dns_zone_resource_id] : []
    }
  }

  # Istio ASM: managed control plane with ingress gateways.
  # Internal gateway (ILB) for VNet-scoped traffic; External (public IP) for internet-facing.
  service_mesh_profile = {
    mode = var.aks_service_mesh_mode
    istio = {
      revisions = var.aks_istio_revisions
      components = {
        ingress_gateways = concat(
          var.aks_istio_internal_ingress_enabled ? [{ enabled = true, mode = "Internal" }] : [],
          var.aks_istio_external_ingress_enabled ? [{ enabled = true, mode = "External" }] : [],
        )
      }
    }
  }

  tags = local.base_tags

  depends_on = [
    module.vnet,
    azurerm_subnet_network_security_group_association.aks_system,
    azurerm_subnet_network_security_group_association.aks_workload,
  ]
}

# -----------------------------------------------------------------------------
# Role Assignments — AKS
# -----------------------------------------------------------------------------

# Network Contributor on AKS nodepool subnets — required for Azure CNI NIC management

resource "azurerm_role_assignment" "aks_network_contributor_system" {
  scope                = module.vnet.subnet_ids["snet-aks-system"]
  role_definition_name = "Network Contributor"
  principal_id         = module.aks.kubelet_identity.objectId

  depends_on = [module.aks]
}

resource "azurerm_role_assignment" "aks_network_contributor_workload" {
  scope                = module.vnet.subnet_ids["snet-aks-workload"]
  role_definition_name = "Network Contributor"
  principal_id         = module.aks.kubelet_identity.objectId

  depends_on = [module.aks]
}

# Web App Routing identity needs DNS Zone Contributor to create DNS records
resource "azurerm_role_assignment" "web_app_routing_dns" {
  count = var.enable_web_app_routing ? 1 : 0

  scope                = var.dns_zone_resource_id
  role_definition_name = "DNS Zone Contributor"
  principal_id         = module.aks.ingress_profile_web_app_routing_identity.objectId

  depends_on = [module.aks]
}

# Azure RBAC Cluster Admin for the Terraform provisioner — required when
# enable_azure_rbac = true. admin_group_object_ids alone is NOT sufficient;
# Azure RBAC authorization requires an explicit role assignment on the cluster.
# All post-deploy K8s resources (helm, kubectl) depend on this.
resource "azurerm_role_assignment" "aks_cluster_admin" {
  scope                = module.aks.resource_id
  role_definition_name = "Azure Kubernetes Service RBAC Cluster Admin"
  principal_id         = data.azurerm_client_config.current.object_id

  depends_on = [module.aks]
}
