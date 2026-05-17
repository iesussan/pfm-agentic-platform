variable "virtual_network_exists" {
  description = "Flag to determine if the virtual network should be created"
  type        = bool
}
variable "azure_bastion_exists" {
  description = "Flag to determine if the Azure Bastion should be created"
  type        = bool
}
variable "virtual_network_name" {
  description = "The name of the virtual network"
  type        = string
}

variable "resource_group_name" {
  description = "The name of the resource group in which to create the virtual network"
  type        = string
}

variable "location" {
  description = "The location/region where the virtual network is created"
  type        = string
}

variable "virtual_network_address_space" {
  description = "The address space that is used the virtual network"
  type        = list(string)
  validation {
    condition = alltrue([
      for adress_space in var.virtual_network_address_space :
      can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/[0-9]{1,2}$", adress_space))
    ])
    error_message = "The address space must contain exactly one address prefix in CIDR notation."
  }
}

variable "virtual_network_subnets" {
  description = "A list of subnets"
  type = list(object({
    name              = string
    address_prefix    = string
    service_endpoints = list(string)
    delegation = optional(list(object({
      name                    = string
      service_delegation_name = string
      actions                 = list(string)
    })), [])
    private_endpoint_network_policies = optional(string, null)
  }))
  validation {
    condition = alltrue([
      for subnet in var.virtual_network_subnets :
      can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/[0-9]{1,2}$", subnet.address_prefix))
    ])
    error_message = "Each subnet address prefix must be in CIDR notation."
  }
}

variable "tags" {
  default     = {}
  description = "Any tags that should be present on the Virtual Network resources"
  type        = map(string)
}
