terraform {
  backend "azurerm" {
    # Backend config viene de `terraform init -backend-config=backend/<env>.backend.hcl`
  }
}
