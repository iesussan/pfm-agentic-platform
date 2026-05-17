variable "resource_group_name" {
  type        = string
  description = "Resource Group Name"
}

variable "resource_group_location" {
  type        = string
  description = "Resource Group Location"
  validation {
    condition     = contains(["eastus", "eastus2", "westus", "westus2", "centralus", "canadacentral"], var.resource_group_location)
    error_message = "Invalid location"
  }
}

variable "resource_group_tags" {
  type        = map(any)
  default     = {}
  description = "Resource Group tags"
}

variable "resource_group_exists" {
  type        = bool
  default     = false
  description = "Check if the resource group exists"
}