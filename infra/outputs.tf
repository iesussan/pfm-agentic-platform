# =============================================================================
# outputs.tf — Outputs consumidos por features posteriores y CI/CD
# =============================================================================
#
# Estos outputs alimentan:
#   - framework-base: connection strings, identity client_id, foundry endpoint
#   - auth-oauth:     Postgres FQDN, Key Vault URI
#   - gestion-pdfs:   Blob account URL, container name
#   - analisis-*:     Foundry endpoint + model deployment names
#   - CI/CD:          backend FQDN, frontend URL para smoke tests
#
# Algunos outputs se irán activando conforme se agreguen los .tf files de
# cada recurso (identity.tf, postgres.tf, etc.). Por ahora exportamos solo
# los del Resource Group + identidad.
# =============================================================================

output "resource_group_name" {
  description = "Resource Group name."
  value       = module.rg.name
}

output "resource_group_id" {
  description = "Resource Group ARM ID."
  value       = module.rg.id
}

output "location" {
  description = "Primary Azure region."
  value       = var.location
}

output "location_short" {
  description = "Region short code."
  value       = var.location_short
}

output "prefix" {
  description = "Standard prefix used in every resource name."
  value       = local.prefix
}

output "suffix" {
  description = "Random 5-char suffix appended to resource names."
  value       = local.suffix
}

output "tenant_id" {
  description = "Azure AD / Entra ID tenant ID."
  value       = data.azurerm_client_config.current.tenant_id
}

output "subscription_id" {
  description = "Azure Subscription ID."
  value       = data.azurerm_client_config.current.subscription_id
}
