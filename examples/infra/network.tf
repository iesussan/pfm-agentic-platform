# =============================================================================
# network.tf — Networking & NSG configuration
# =============================================================================
#
# Architecture overview:
#   VNet (custom module)
#    ├── snet-aks-system       → NSG nodepool (AVM)  ← Istio Gateway ingress
#    ├── snet-aks-workload     → NSG nodepool (AVM)  ← AKS node-to-node
#    └── snet-private-endpoints → NSG PE (AVM)       ← Zero-trust PE access
#
# NSG strategy — 2 NSGs, minimal explicit rules:
#
#   NSG nodepool (snet-aks-system + snet-aks-workload):
#     100  allow-istio-gateway-inbound    Internet → NodePort 30000-32767
#     110  allow-aks-apiserver-kubelet    AzureCloud → 443,10250
#     120  allow-aks-tunnel               AzureCloud → 9000
#     (implicit: AllowVnetInBound, AllowAzureLBInBound, DenyAllInBound)
#
#   NSG private-endpoints (snet-private-endpoints):
#     100  allow-nodepool-to-pe           Nodepool CIDRs → 443,6380
#     4000 deny-all-other-inbound         * → * (explicit zero-trust)
#     (implicit: AllowVnetInBound, AllowAzureLBInBound, DenyAllInBound)
#
# Azure Standard LB evaluates NSG with PRE-DNAT addresses: the destination
# the NSG sees is the LB frontend VIP, NOT the node private IP.
# Therefore destination_address_prefix must be "*" (not nodepool CIDRs).
#
# Two NSGs participate in AKS traffic: custom (on subnet) + AKS-managed
# (on NIC in MC_ resource group). Both must allow traffic (AND logic).
# =============================================================================

# -----------------------------------------------------------------------------
# Virtual Network  (custom module)
# -----------------------------------------------------------------------------
# Outputs: module.vnet.subnet_ids → map(name → id)
# -----------------------------------------------------------------------------

module "vnet" {
  source = "./modules/azure-virtual-networks"

  virtual_network_name          = var.virtual_network_name
  resource_group_name           = module.rg.name
  location                      = module.rg.location
  virtual_network_address_space = var.virtual_network_address_space
  virtual_network_subnets       = var.virtual_network_subnets
  virtual_network_exists        = var.virtual_network_exists
  azure_bastion_exists          = var.azure_bastion_exists
  tags                          = local.base_tags
}

# -----------------------------------------------------------------------------
# NSG — AKS nodepool subnets (AVM module)
# -----------------------------------------------------------------------------
# Uses Azure/avm-res-network-networksecuritygroup/azurerm v0.5.1
# Only rules that fill gaps NOT covered by Azure implicit defaults.
# See header comment below for implicit rules documentation.
# Required ports: https://learn.microsoft.com/azure/aks/limit-egress-traffic
# -----------------------------------------------------------------------------

module "nsg_nodepool" {
  source  = "Azure/avm-res-network-networksecuritygroup/azurerm"
  version = "0.5.1"

  name                = "nsg-${local.prefix}-nodepool"
  resource_group_name = module.rg.name
  location            = module.rg.location
  enable_telemetry    = false

  security_rules = {
    allow_istio_gateway_inbound = {
      name                       = "allow-istio-gateway-inbound"
      priority                   = 100
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_address_prefix      = "Internet"
      source_port_range          = "*"
      destination_address_prefix = "*"
      destination_port_ranges    = ["80", "443", "30000-32767"]
      description                = "Internet to Istio gateway via LB (NSG sees pre-DNAT VIP, not node IP)"
    }
    allow_aks_apiserver_kubelet = {
      name                       = "allow-aks-apiserver-kubelet"
      priority                   = 110
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_address_prefix      = "AzureCloud.${var.location}"
      source_port_range          = "*"
      destination_address_prefix = "*"
      destination_port_range     = "10250"
      description                = "AKS control plane to kubelet API (metrics, exec, logs)"
    }
    allow_aks_tunnel = {
      name                       = "allow-aks-tunnel"
      priority                   = 120
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_address_prefix      = "AzureCloud.${var.location}"
      source_port_range          = "*"
      destination_address_prefix = "*"
      destination_port_range     = "1194"
      description                = "AKS tunnelfront/Konnectivity for kubectl exec and logs"
    }
  }

  tags = local.base_tags
}

resource "azurerm_subnet_network_security_group_association" "aks_system" {
  subnet_id                 = module.vnet.subnet_ids["snet-aks-system"]
  network_security_group_id = module.nsg_nodepool.resource_id
}

resource "azurerm_subnet_network_security_group_association" "aks_workload" {
  subnet_id                 = module.vnet.subnet_ids["snet-aks-workload"]
  network_security_group_id = module.nsg_nodepool.resource_id
}

# -----------------------------------------------------------------------------
# NSG — Private Endpoints subnet (AVM module)
# -----------------------------------------------------------------------------
# Zero-trust: only nodepool pods can reach PE ports (ACR + Redis).
# Requires private_endpoint_network_policies = "NetworkSecurityGroupEnabled" on subnet.
# -----------------------------------------------------------------------------

module "nsg_private_endpoints" {
  source  = "Azure/avm-res-network-networksecuritygroup/azurerm"
  version = "0.5.1"

  name                = "nsg-${local.prefix}-private-endpoints"
  resource_group_name = module.rg.name
  location            = module.rg.location
  enable_telemetry    = false

  security_rules = {
    allow_nodepool_to_pe = {
      name                         = "allow-nodepool-to-pe"
      priority                     = 100
      direction                    = "Inbound"
      access                       = "Allow"
      protocol                     = "Tcp"
      source_address_prefixes      = local.aks_nodepool_cidrs
      source_port_range            = "*"
      destination_address_prefix   = "*"
      destination_port_ranges      = ["443", "6380"]
      description                  = "Allow nodepool pods to reach private endpoints (ACR:443, Redis:6380)"
    }
    deny_all_other_inbound = {
      name                       = "deny-all-other-inbound"
      priority                   = 4000
      direction                  = "Inbound"
      access                     = "Deny"
      protocol                   = "*"
      source_address_prefix      = "*"
      source_port_range          = "*"
      destination_address_prefix = "*"
      destination_port_range     = "*"
      description                = "Zero-trust: deny all traffic not explicitly allowed"
    }
  }

  tags = local.base_tags
}

# NSG → subnet association: private endpoints
resource "azurerm_subnet_network_security_group_association" "private_endpoints" {
  subnet_id                 = module.vnet.subnet_ids["snet-private-endpoints"]
  network_security_group_id = module.nsg_private_endpoints.resource_id
}

# -----------------------------------------------------------------------------
# Private DNS Zones  (AVM)
# -----------------------------------------------------------------------------
# One zone + VNet link per entry in var.private_dns_zones.
# Reference from private_endpoint blocks as module.private_dns_zone["<key>"].resource_id
# -----------------------------------------------------------------------------

module "private_dns_zone" {
  for_each = var.private_dns_zones

  source  = "Azure/avm-res-network-privatednszone/azurerm"
  version = "0.5.0"

  domain_name      = each.value.domain_name
  parent_id        = module.rg.id
  enable_telemetry = false

  virtual_network_links = {
    link = {
      vnetlinkname = "pdnslink-${each.key}-${local.prefix}"
      vnetid       = module.vnet.azure_virtual_network_id
    }
  }

  tags = local.base_tags
}
