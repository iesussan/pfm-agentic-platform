# Backend config for `terraform init -backend-config=backend/dev.backend.hcl`
# State file for the dev environment.
#
# Storage Account `stmilucaiacstate` is created manually via scripts/bootstrap-state.sh
# (see infra-base/tasks.md items B3-B6).

resource_group_name  = "rg-miluca-iac-state"
storage_account_name = "stmilucaiacstate"
container_name       = "tfstate"
key                  = "dev.tfstate"
use_azuread_auth     = true
