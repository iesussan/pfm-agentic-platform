provider "azurerm" {
  subscription_id = var.subscription_id

  features {
    resource_group {
      prevent_deletion_if_contains_resources = true
    }
    key_vault {
      purge_soft_delete_on_destroy    = false
      recover_soft_deleted_key_vaults = true
    }
  }
}

provider "azapi" {}

# azuread provider — used to manage Entra ID groups (devs, prod approvers) and
# Service Principal federated credentials. Authenticates from active az CLI session
# (data.azurerm_client_config.current).
provider "azuread" {}
