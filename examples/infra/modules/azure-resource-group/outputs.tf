output "name" {
  description = "Resource Group Name"
  value       = var.resource_group_exists ? data.azurerm_resource_group.existing[0].name : length(azurerm_resource_group.rg) > 0 ? azurerm_resource_group.rg[0].name : ""
}

output "location" {
  description = "Resource Group Location"
  value       = var.resource_group_exists ? data.azurerm_resource_group.existing[0].location : length(azurerm_resource_group.rg) > 0 ? azurerm_resource_group.rg[0].location : ""
}

output "id" {
  description = "Resource Group Id"
  value       = var.resource_group_exists ? data.azurerm_resource_group.existing[0].id : length(azurerm_resource_group.rg) > 0 ? azurerm_resource_group.rg[0].id : ""
}