variable "resource_group_name" {
  description = "Resource Group name."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z0-9._()-]{1,90}$", var.resource_group_name))
    error_message = "resource_group_name must follow Azure RG naming rules (1-90 chars: alphanumeric, period, hyphen, underscore, parentheses)."
  }
}

variable "resource_group_location" {
  description = "Resource Group location (Azure region)."
  type        = string

  validation {
    condition     = contains(["eastus2", "swedencentral", "centralus", "eastus", "westus2", "canadacentral"], var.resource_group_location)
    error_message = "Invalid Azure region for miluca."
  }
}

variable "resource_group_tags" {
  description = "Tags applied to the Resource Group when created (ignored if importing existing)."
  type        = map(string)
  default     = {}
}

variable "resource_group_exists" {
  description = "If true, import the existing RG via `data` block instead of creating it."
  type        = bool
  default     = false
}
