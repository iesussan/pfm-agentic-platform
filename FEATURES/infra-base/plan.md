---
feature: infra-base
artifact: plan
version: 0.1.0
status: approved
depends_on:
  - spec@0.1.0
---

# Plan de implementación — `infra-base@0.1.0`

## 1. Enfoque

Aplicar Terraform por **recursos individuales** (uno o pocos `.tf` files a la vez), validando con `terraform plan` después de cada incorporación. Replicar en `prod` solo después de `dev` operativo al 100%.

Filosofía:
- **AVM por default**, módulo local solo cuando aporta abstracción específica.
- **Estructura plana** (root flat + `environment/*.tfvars` + `backend/*.backend.hcl`).
- **State remoto** desde el primer `apply` (no se admite `local state`).
- **Sin secrets en código** (Key Vault + Managed Identity).
- **Idempotencia**: dos `apply` consecutivos sin cambios → `0 to add, 0 to change, 0 to destroy`.

## 2. Bootstrap manual (una sola vez, fuera de Terraform)

El backend remoto de Terraform necesita existir ANTES del primer `terraform init`. Se hace una vez:

1. Crear grupos Entra: `gr-miluca-devs`, `gr-miluca-prod-approvers`.
2. Crear RG dedicado: `rg-miluca-iac-state` (region: East US 2).
3. Crear Storage Account `stmilucaiacstate` (LRS, versioning + soft delete + public access disabled).
4. Crear container `tfstate` en el Storage Account.
5. Asignar `Storage Blob Data Contributor` sobre el SA a `gr-miluca-devs`.
6. Crear Service Principal `sp-miluca-iac` con federated credential GitHub OIDC (subject: `repo:owner/miluca:ref:refs/heads/main`, `repo:owner/miluca:pull_request`).
7. Asignar `Contributor` sobre la suscripción + `User Access Administrator` sobre el RG miluca a `sp-miluca-iac`.

Documentado en `infra/scripts/bootstrap-state.sh` (idempotente, runnable múltiple veces).

## 3. Layout del repo

```
infra/
├── README.md, .gitignore
├── terraform.tf, providers.tf, variables.tf, outputs.tf, main.tf
├── identity.tf, observability.tf, keyvault.tf, postgres.tf, blob.tf, acr.tf, containerapp.tf, staticwebapp.tf, foundry.tf
├── modules/azure-resource-group/{main,variables,outputs}.tf
├── environment/{dev,prod}.tfvars
├── backend/{dev,prod}.backend.hcl
└── scripts/{bootstrap-state.sh, infra-deploy.sh, get_psql_token.sh}
```

## 4. Decisiones técnicas

### 4.1 Versiones (terraform.tf)

```hcl
terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
    azapi   = { source = "azure/azapi",       version = "~> 2.4" }
    azuread = { source = "hashicorp/azuread", version = "~> 3.0" }
    random  = { source = "hashicorp/random",  version = ">= 3.5.1, < 5.0" }
    time    = { source = "hashicorp/time",    version = "~> 0.13" }
    modtm   = { source = "azure/modtm",       version = "~> 0.3" }
  }
}
```

### 4.2 Backend config separado por env (backend/dev.backend.hcl)

```hcl
resource_group_name  = "rg-miluca-iac-state"
storage_account_name = "stmilucaiacstate"
container_name       = "tfstate"
key                  = "dev.tfstate"
use_azuread_auth     = true
```

`backend/prod.backend.hcl` idéntico salvo `key = "prod.tfstate"`.

### 4.3 Naming + locals (main.tf)

```hcl
data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 5
  special = false
  upper   = false
  numeric = true
}

locals {
  suffix = random_string.suffix.result
  prefix = lower("${var.project}-${var.environment}-${local.suffix}")
  base_tags = merge({
    project     = var.project
    environment = var.environment
    managed_by  = "terraform"
    repo        = var.tags_repo
  }, var.tags)
}
```

### 4.4 Módulo local `azure-resource-group` (con flag exists)

Patrón "create OR import existing" portado de `examples/infra/modules/azure-resource-group/`. Permite reutilizar RG creado por procesos manuales o por otro Terraform sin re-crear.

### 4.5 AVMs a invocar y orden de aplicación

Orden recomendado (Terraform resuelve grafo internamente; este orden facilita el desarrollo y la validación):

| # | Archivo | Recurso(s) | Módulo |
|---|---|---|---|
| 1 | `main.tf` | RG, random_suffix, locals | local `azure-resource-group` |
| 2 | `identity.tf` | UAMI backend | AVM `Azure/avm-res-managedidentity-userassignedidentity` |
| 3 | `observability.tf` | Log Analytics + App Insights | AVM `Azure/avm-res-operationalinsights-workspace` + AVM `Azure/avm-res-insights-component` |
| 4 | `keyvault.tf` | Key Vault + role `Key Vault Secrets User` a UAMI | AVM `Azure/avm-res-keyvault-vault` |
| 5 | `acr.tf` | ACR + role `AcrPull` a UAMI | AVM `Azure/avm-res-containerregistry-registry` |
| 6 | `postgres.tf` | Postgres Flex + Entra admin = `gr-miluca-devs` + extension `pg_trgm` | AVM `Azure/avm-res-dbforpostgresql-flexibleserver` |
| 7 | `blob.tf` | Storage Account + container privado + lifecycle + role `Storage Blob Data Contributor` a UAMI | AVM `Azure/avm-res-storage-storageaccount` |
| 8 | `foundry.tf` | AI Hub + Project + deployments gpt-5.4 + gpt-5.4-mini + role `Cognitive Services OpenAI User` a UAMI | `azapi_resource` (azapi provider) |
| 9 | `containerapp.tf` | Container Apps Env + Container App backend con UAMI + Key Vault refs | AVM `Azure/avm-res-app-managedenvironment` + AVM `Azure/avm-res-app-containerapp` |
| 10 | `staticwebapp.tf` | Static Web App + custom domain `miluca.pe` | AVM `Azure/avm-res-web-staticsite` |

Cada paso: `terraform plan -var-file=environment/dev.tfvars` antes de `apply`.

### 4.6 Pipeline GitHub Actions

`.github/workflows/terraform.yml`:

```yaml
on:
  pull_request: { paths: ['infra/**'] }
  push: { branches: [main], paths: ['infra/**'] }

jobs:
  plan:
    if: github.event_name == 'pull_request'
    permissions: { id-token: write, contents: read, pull-requests: write }
    steps:
      - checkout
      - setup-terraform
      - azure/login@v2 (OIDC con sp-miluca-iac)
      - terraform init -backend-config=backend/dev.backend.hcl
      - terraform plan -var-file=environment/dev.tfvars -out=plan.tfplan
      - comment plan summary on PR

  apply-dev:
    if: github.event_name == 'push'
    environment: dev
    needs: []

  apply-prod:
    if: github.event_name == 'push'
    environment: prod   # requires manual approve via GitHub Environments protection
    needs: [apply-dev]
```

### 4.7 Script `infra-deploy.sh`

Adoptado de `examples/infra/scripts/infra-deploy.sh` con simplificaciones (no Grafana token):

```bash
infra-deploy.sh clean                                  # limpia .terraform/, *.tfplan
infra-deploy.sh plan dev.tfvars                        # init + plan
infra-deploy.sh plan prod.tfvars prod.tfplan           # plan custom
infra-deploy.sh apply prod.tfplan --verbose            # apply con TF_LOG=DEBUG
```

Confirmación interactiva en `apply` (read y/n).

### 4.8 Script `bootstrap-state.sh`

Idempotente. Para correrse manualmente la primera vez antes de cualquier `terraform init`. Crea RG state + SA + container + role assignments + SP federated.

### 4.9 Script `get_psql_token.sh`

Adoptado de `examples/infra/scripts/get_psql_token.sh`. Para conectarse a Postgres con `psql` usando token Entra ID:

```bash
export PGPASSWORD=$(az account get-access-token --resource-type oss-rdbms --query accessToken -o tsv)
psql "host=$PGHOST user=$PGUSER dbname=$PGDB sslmode=require"
```

### 4.10 Costo dev mensual

Ver §9 de spec. Total estimado: ~60 USD/mes idle.

## 5. Validación post-apply

| # | Check | Comando |
|---|---|---|
| V1 | Backend health | `curl https://<backend-fqdn>/health` 200 |
| V2 | Frontend | `curl https://miluca.pe` retorna HTML 200 |
| V3 | Postgres con MI token | `bash scripts/get_psql_token.sh && psql -c 'SELECT 1'` |
| V4 | Blob lectura/escritura con MI | script Python que lista + sube + descarga |
| V5 | Foundry response | script Python llama a `gpt-5.4-mini` con prompt "ping" |
| V6 | App Insights traces | KQL `requests \| where timestamp > ago(5m)` retorna el ping |
| V7 | Idempotencia | `terraform plan` muestra `0 to add, 0 to change, 0 to destroy` |
| V8 | Tagging | `az resource list --tag project=miluca` retorna todos con tags consistentes |

## 6. Plan de rollback

- `terraform destroy` por ambiente en `dev` (acepta pérdida).
- `prod`: NUNCA `destroy`. Cambios desviados se revierten con `terraform apply` apuntando al commit anterior.
- Postgres Flex: 7 días retención automática (puede subirse a 35).
- Storage SA tfstate: versioning + soft delete (recuperación de state).

## 7. Asunciones

- Suscripción Azure activa con Owner.
- Quota gpt-5.4 (snapshot `2026-03-05`) y gpt-5.4-mini en East US 2 o Sweden Central.
- Dominio `miluca.pe` adquirido y DNS configurable.
- GitHub repo creado.

## 8. Dependencias externas

- DNS `miluca.pe` (manual, registrador peruano).
- Cuota Foundry / Azure OpenAI.
- Aprobación de gasto mensual.

## 9. Entregable v0.1.0

- Directorio `infra/` con todos los archivos del §3.
- Pipeline GitHub Actions.
- `dev` desplegado y validado contra V1-V8.
- `prod` provisionado pero sin tráfico.
- Documentación: `infra/README.md` (quickstart), `infra/architecture.md` (diagrama Mermaid + decisiones).
- Snapshot a `versions/v0.1.0/` + entrada `[0.1.0]` en `CHANGELOG.md`.

## 10. Definition of Done

`infra-base@0.1.0` se cierra cuando:
1. Bootstrap manual ejecutado y documentado.
2. Estructura `infra/` completa.
3. Los 11 criterios del spec §7 verificados.
4. Las 8 validaciones V1-V8 pasan.
5. Pipeline CI/CD opera (plan en PR, apply en main con manual approve para prod).
6. PR mergeado y deploy `dev` accesible.
7. Snapshot a `versions/v0.1.0/` + CHANGELOG actualizado.
