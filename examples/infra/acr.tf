# -----------------------------------------------------------------------------
# Azure Container Registry  (AVM)
# -----------------------------------------------------------------------------

module "acr" {
  source  = "Azure/avm-res-containerregistry-registry/azurerm"
  version = "0.5.1"

  name                          = replace("acr${local.prefix}${var.location_short}", "-", "")
  resource_group_name           = module.rg.name
  location                      = module.rg.location
  sku                           = var.acr_sku
  public_network_access_enabled = true
  zone_redundancy_enabled       = false
  enable_telemetry              = false
  network_rule_bypass_option    = "AzureServices"

  # Developer machine can push; AKS pulls via private endpoint (unaffected by network rules)
  network_rule_set = {
    default_action = "Allow"
    ip_rule = [
      for ip in var.developer_ip_addresses : {
        action   = "Allow"
        ip_range = "${ip}/32"
      }
    ]
  }

  private_endpoints = {
    acr_pe = {
      subnet_resource_id            = module.vnet.subnet_ids["snet-private-endpoints"]
      private_dns_zone_resource_ids = [module.private_dns_zone["acr"].resource_id]
    }
  }

  tags = local.base_tags
}

# ACrPull for AKS kubelet identity — allows nodes to pull images from ACR
resource "azurerm_role_assignment" "aks_acr_pull" {
  scope                = module.acr.resource_id
  role_definition_name = "AcrPull"
  principal_id         = module.aks.kubelet_identity.objectId

  depends_on = [module.aks]
}
