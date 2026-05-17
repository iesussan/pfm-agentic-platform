# Backend config for `terraform init -backend-config=backend/prod.backend.hcl`
# State file for the prod environment.

resource_group_name  = "rg-miluca-iac-state"
storage_account_name = "stmilucaiacstate"
container_name       = "tfstate"
key                  = "prod.tfstate"
use_azuread_auth     = true
