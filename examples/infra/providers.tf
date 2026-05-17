provider "azurerm" {
  subscription_id = var.subscription_id

  features {
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }
}

provider "azapi" {}

# azuread provider — used to manage Entra ID groups for SQL Server multi-admin pattern.
# Azure SQL only allows ONE Entra ID admin per server — we work around this by
# making a Group the admin and adding multiple UAMIs as members of that Group.
# Authenticates from the active az CLI session (data.azurerm_client_config.current).
provider "azuread" {}

# Helm y kubectl usan Entra ID auth vía kubelogin (exec plugin).
# disable_local_accounts = true → kube_admin_config es null; se usa kube_config (user).
# host + cluster_ca_certificate se extraen de local._kube_cfg (main.tf locals).
# El token lo obtiene kubelogin desde la sesión activa de az login / workload identity.
# AKS AAD server app ID (constante en Azure Public Cloud): 6dae42f8-4368-4678-94ff-3960e28e3630
provider "helm" {
  kubernetes {
    host                   = local.kube_host
    cluster_ca_certificate = local.kube_ca_cert

    exec {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "kubelogin"
      args = [
        "get-token",
        "--login",     "azurecli",
        "--server-id", "6dae42f8-4368-4678-94ff-3960e28e3630",
      ]
    }
  }
}

provider "kubectl" {
  host                   = local.kube_host
  cluster_ca_certificate = local.kube_ca_cert
  load_config_file       = false

  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    command     = "kubelogin"
    args = [
      "get-token",
      "--login",     "azurecli",
      "--server-id", "6dae42f8-4368-4678-94ff-3960e28e3630",
    ]
  }
}

# Grafana provider — authenticates to Azure Managed Grafana via GRAFANA_AUTH env var.
# The env var must contain an Azure AD bearer token with scope https://grafana.azure.com/.default
# obtained via: az account get-access-token --resource https://grafana.azure.com --query accessToken -o tsv
# The operator must have "Grafana Admin" role on the AMG instance (assigned in observability.tf).
provider "grafana" {
  url = azurerm_dashboard_grafana.this.endpoint
}
