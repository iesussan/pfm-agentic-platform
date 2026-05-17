# `infra/` — miluca · `infra-base@v0.1.0`

Terraform root module que aprovisiona la plataforma base de **miluca** en Azure usando
[Azure Verified Modules (AVM)](https://aka.ms/avm) por default y módulos locales solo
cuando aportan abstracción específica.

> Spec/plan/tasks de este feature: [`/FEATURES/infra-base/`](../FEATURES/infra-base/)

## Stack provisionado

| Recurso | Módulo |
|---|---|
| Resource Group | local: [`./modules/azure-resource-group`](./modules/azure-resource-group/) (con flag `exists`) |
| User-Assigned Managed Identity | AVM `Azure/avm-res-managedidentity-userassignedidentity` |
| Log Analytics Workspace | AVM `Azure/avm-res-operationalinsights-workspace` |
| Application Insights | AVM `Azure/avm-res-insights-component` (workspace-based) |
| Key Vault | AVM `Azure/avm-res-keyvault-vault` (RBAC mode) |
| Storage Account (PDFs) | AVM `Azure/avm-res-storage-storageaccount` (privado, lifecycle) |
| Container Registry | AVM `Azure/avm-res-containerregistry-registry` |
| Container Apps Environment | AVM `Azure/avm-res-app-managedenvironment` |
| Container App (backend) | AVM `Azure/avm-res-app-containerapp` |
| Static Web App (frontend) | AVM `Azure/avm-res-web-staticsite` |
| PostgreSQL Flexible Server | AVM `Azure/avm-res-dbforpostgresql-flexibleserver` |
| Foundry Hub + Project + deployments | `azapi_resource` (`gpt-5.4@2026-03-05` + `gpt-5.4-mini`) |

## Multi-environment

- Valores por ambiente: [`environment/{dev,prod}.tfvars`](./environment/)
- Backend remoto separado: [`backend/{dev,prod}.backend.hcl`](./backend/)
- Mismo código root para todos los ambientes (cero duplicación).

## Quickstart

### 0. Bootstrap manual (una sola vez)

Crea el RG + Storage Account de tfstate + grupos Entra + Service Principal con OIDC.

```bash
./scripts/bootstrap-state.sh
```

Documentación detallada en [`scripts/bootstrap-state.sh`](./scripts/bootstrap-state.sh) y en `infra-base/tasks.md` items B1-B9.

### 1. Login Azure

```bash
az login
az account set --subscription "<SUBSCRIPTION_ID>"
```

### 2. Init con backend de un ambiente

```bash
cd infra
terraform init -backend-config=backend/dev.backend.hcl
```

### 3. Plan + apply

Vía script (recomendado):

```bash
./scripts/infra-deploy.sh plan dev.tfvars
./scripts/infra-deploy.sh apply plan.tfplan
```

O directo:

```bash
terraform plan  -var-file=environment/dev.tfvars -out=plan.tfplan
terraform apply plan.tfplan
```

### 4. Smoke validation

```bash
./scripts/smoke/postgres.py
./scripts/smoke/blob.py
./scripts/smoke/foundry.py
```

## Naming convention

```
<resource_prefix>-${project}-${environment}-${suffix}-${location_short}

Ejemplos (project=miluca, environment=dev, suffix=a3kf2, location_short=eus2):
  rg-miluca-dev-a3kf2-eus2          (Resource Group)
  id-miluca-dev-a3kf2-backend       (User-Assigned Managed Identity)
  log-miluca-dev-a3kf2              (Log Analytics)
  appi-miluca-dev-a3kf2             (App Insights)
  kv-miluca-dev-a3kf2               (Key Vault)
  stmilucadeva3kf2pdfs              (Storage Account, sin guiones, max 24)
  cr-miluca-dev-a3kf2               (Container Registry)
  cae-miluca-dev-a3kf2              (Container Apps Env)
  ca-miluca-dev-a3kf2-backend       (Container App)
  swa-miluca-dev-a3kf2              (Static Web App)
  pg-miluca-dev-a3kf2               (Postgres Flex)
  fnd-miluca-dev-a3kf2              (Foundry hub)
  fnd-miluca-dev-a3kf2-proj         (Foundry project)
```

`suffix` se genera UNA VEZ con `random_string` y persiste en state — evita conflictos
con reservas de Azure tras delete.

## Tagging

Todos los recursos llevan:

```hcl
project       = "miluca"
environment   = "dev" | "prod"
managed_by    = "terraform"
repo          = var.tags_repo
# + tags adicionales del ambiente
```

## Out of scope (v0.1.0)

- Private Endpoints / VNet integration (recursos públicos con ACL).
- Multi-región / DR.
- WAF / Front Door.
- Ambiente `staging`.
- Compliance certifications.

Diferido a v0.2.0+ según necesidad.

## Documentación adicional

- [`./architecture.md`](./architecture.md) (TODO) — diagrama Mermaid + decisiones.
- [`./runbook.md`](./runbook.md) (TODO) — rotar secrets, ampliar quota Foundry, restaurar Postgres.
