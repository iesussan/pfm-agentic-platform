---
feature: infra-base
artifact: spec
version: 0.1.0
status: approved
depends_on: []
---

# Spec — `infra-base@0.1.0`

## 1. Objetivo

Establecer la **plataforma base de Azure** sobre la que correrán todos los
features de miluca, usando **Terraform** con **Azure Verified Modules (AVM)**
como estándar y módulos locales solo cuando aporten abstracción específica.

## 2. Capacidad de negocio

> *"La plataforma miluca está aprovisionada en Azure con observabilidad, secrets, RBAC mínimo privilegio y CI/CD; cada feature posterior puede desplegarse encima sin tocar Terraform."*

Es **infraestructura habilitante** (no funcionalidad visible al usuario final). Su éxito se mide porque los features 2-5 (`framework-base`, `auth-oauth`, `gestion-pdfs`, `analisis-pdf-bcp-visa`) pueden construirse sin reinventar la fundación.

## 3. Inspiración y reuso

Los patrones provienen de **`examples/infra/`** (proyecto Terraform real con AVM modules + multi-environment via tfvars). Ver §12 del plan maestro para lista exhaustiva de patrones identificados.

## 4. Decisiones arquitectónicas (locked)

### 4.1 Estructura del root module — **plana, no `envs/X/main.tf`**

Un solo directorio root con todos los `.tf` files. Multi-environment via:
- **`environment/{dev,prod}.tfvars`** (valores específicos de ambiente)
- **`backend/{dev,prod}.backend.hcl`** (config de state file separada por ambiente)

Razones:
- Cero duplicación de código entre ambientes (mismo `main.tf` para dev y prod).
- Patrón usado en `examples/infra/` (proven).
- Workspaces de Terraform descartados a favor de backend config explícito.

### 4.2 Azure Verified Modules (AVM) por default

AVM es la **librería oficial Microsoft** (registry.terraform.io/Azure/*) con calidad y auditoría garantizada. Adoptamos AVM como **default**; módulo local solo cuando:
- AVM no existe para ese recurso.
- AVM es excesivo y un wrapper minimal aporta abstracción específica (como `azure-resource-group` con flag `exists`).

### 4.3 Recursos a provisionar

| Recurso | Módulo |
|---|---|
| Resource Group | Local: `./modules/azure-resource-group` (con flag `exists`) |
| User-Assigned Managed Identity | AVM `Azure/avm-res-managedidentity-userassignedidentity` |
| Log Analytics Workspace | AVM `Azure/avm-res-operationalinsights-workspace` |
| Application Insights | AVM `Azure/avm-res-insights-component` (workspace-based) |
| Key Vault | AVM `Azure/avm-res-keyvault-vault` (RBAC mode) |
| Storage Account (PDFs) | AVM `Azure/avm-res-storage-storageaccount` con container privado + lifecycle |
| Storage Account (tfstate) | **Manual bootstrap** una sola vez (fuera de Terraform) |
| Container Registry | AVM `Azure/avm-res-containerregistry-registry` |
| Container Apps Environment | AVM `Azure/avm-res-app-managedenvironment` |
| Container App (backend) | AVM `Azure/avm-res-app-containerapp` |
| Static Web App (frontend) | AVM `Azure/avm-res-web-staticsite` |
| PostgreSQL Flexible Server | AVM `Azure/avm-res-dbforpostgresql-flexibleserver` |
| Foundry Hub + Project + deployments | `azapi_resource` (no hay AVM dedicado a Foundry/AI Hub aún) |

### 4.4 Versiones pinneadas

```hcl
terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = { source = "hashicorp/azurerm",   version = "~> 4.0" }
    azapi   = { source = "azure/azapi",         version = "~> 2.4" }
    azuread = { source = "hashicorp/azuread",   version = "~> 3.0" }
    random  = { source = "hashicorp/random",    version = ">= 3.5.1, < 5.0" }
    time    = { source = "hashicorp/time",      version = "~> 0.13" }
    modtm   = { source = "azure/modtm",         version = "~> 0.3" }
  }
}
```

### 4.5 Naming convention

```
local.suffix = random_string.suffix.result            # 5 chars lowercase alphanumeric
local.prefix = "${var.project}-${var.environment}-${local.suffix}"
                # ej: "miluca-dev-a3kf2"

# Recursos:
rg-${prefix}-${location_short}                         # rg-miluca-dev-a3kf2-eus2
id-${prefix}-backend                                   # id-miluca-dev-a3kf2-backend (UAMI)
log-${prefix}                                          # log-miluca-dev-a3kf2 (Log Analytics)
appi-${prefix}                                         # appi-miluca-dev-a3kf2 (App Insights)
kv-${prefix}                                           # kv-miluca-dev-a3kf2
st-${prefix}-pdfs (sin guiones, max 24)                # stmilucadeva3kf2pdfs (Storage)
cr-${prefix}                                           # cr-miluca-dev-a3kf2 (ACR)
cae-${prefix}                                          # cae-miluca-dev-a3kf2 (Container Apps Env)
ca-${prefix}-backend                                   # ca-miluca-dev-a3kf2-backend
swa-${prefix}                                          # swa-miluca-dev-a3kf2
pg-${prefix}                                           # pg-miluca-dev-a3kf2
fnd-${prefix}                                          # fnd-miluca-dev-a3kf2 (Foundry hub)
fnd-${prefix}-proj                                     # fnd-miluca-dev-a3kf2-proj (Foundry project)
```

`random_string.suffix` se genera UNA VEZ y persiste en state, evitando reservas Azure tras delete.

### 4.6 Tagging

```hcl
local.base_tags = merge(
  {
    project     = var.project
    environment = var.environment
    managed_by  = "terraform"
    repo        = var.tags_repo
  },
  var.tags  # adicionales por ambiente
)
```

Inyectado en cada módulo via `tags = local.base_tags`.

### 4.7 Identidad y RBAC

- **Backend** corre con **User-Assigned Managed Identity** (no API keys). Roles:
  - `Storage Blob Data Contributor` sobre container PDFs.
  - `Key Vault Secrets User` sobre el Key Vault.
  - `AcrPull` sobre ACR.
  - `Cognitive Services OpenAI User` sobre Foundry Project.
  - **Postgres**: el UAMI agregado como Entra ID admin del server (passwordless).
- **Devs** en grupo Entra ID `gr-miluca-devs` con roles:
  - `Reader` en RG.
  - `Contributor` en Postgres + Foundry (solo dev).
  - `Storage Blob Data Reader` sobre Blob (debug).
- Pattern "create OR import existing" para RG: `var.resource_group_exists`.

### 4.8 Networking

- **MVP**: todos los recursos públicos con ACL apropiadas.
  - Postgres firewall rules: IP allowlist outbound del Container App + IPs developers.
  - Container App: ingress externo HTTPS-only.
  - Storage: ACL para que solo MI del backend acceda.
- **No** Private Endpoints / VNet en v0.1.0 (out of scope).
- HTTPS-only en Container App, Static Web App, Storage.
- CORS en Container App permite `https://miluca.pe`, `https://www.miluca.pe`, hostname Static Web App.

### 4.9 Foundry / Azure OpenAI

Foundry no tiene AVM dedicado completo. Usamos `azapi_resource` para:
- AI Hub workspace.
- AI Project workspace.
- Deployments `gpt-5.4` snapshot `2026-03-05` y `gpt-5.4-mini`.
- Role assignment `Cognitive Services OpenAI User` para UAMI.

Región primaria **East US 2** (gpt-5.4 GA + Postgres Flex disponible + latencia desde Lima ~85ms). Fallback **Sweden Central**.

### 4.10 Ambientes

- **`dev`** y **`prod`** en v0.1.0. `staging` diferido.
- **Backend config separado**: `backend/dev.backend.hcl`, `backend/prod.backend.hcl`.
- Init: `terraform init -backend-config=backend/dev.backend.hcl`.

### 4.11 CI/CD

Workflows GitHub Actions:
- **`.github/workflows/terraform.yml`**:
  - PR sobre `infra/**` → `terraform plan` con comentario en el PR.
  - merge a `main` → `terraform apply` con Environment Protection Rule (manual approve para `prod`).
- Auth: **GitHub OIDC + federated credential** (no service principal con secret).

### 4.12 Variables con validation fail-fast

```hcl
variable "project" {
  validation {
    condition     = can(regex("^[a-z0-9-]{2,12}$", var.project))
    error_message = "project must be 2-12 lowercase alphanumeric characters or hyphens."
  }
}
variable "environment" {
  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be one of: dev, prod."
  }
}
variable "location" {
  validation {
    condition     = can(regex("^(eastus2|swedencentral)$", var.location))
    error_message = "location must be eastus2 or swedencentral (gpt-5.4 GA regions)."
  }
}
```

### 4.13 Random suffix

```hcl
resource "random_string" "suffix" {
  length  = 5
  special = false
  upper   = false
  numeric = true
}
```

Persistido en state. Evita conflictos por reservas Azure tras delete.

### 4.14 Observabilidad

- App Insights workspace-based conectado a Log Analytics.
- Connection string almacenado en Key Vault → consumido por Container App via Key Vault reference.
- OpenTelemetry GenAI semantic conventions (lo emite MAF 1.2.2 nativamente).
- Sampling 100% en `dev`, 10% en `prod`.
- Workbook básico (creado por feature `framework-base`, no aquí).

## 5. Estructura del directorio `infra/`

```
infra/
├── README.md
├── .gitignore                    # *.tfstate, *.tfplan, .terraform/, override.tf*
├── terraform.tf                  # required_version + required_providers
├── providers.tf                  # azurerm, azapi, azuread, random, time, modtm
├── main.tf                       # locals + data.client_config + random_suffix + RG
├── variables.tf                  # variables con validation
├── outputs.tf                    # backend_url, frontend_url, postgres_fqdn, kv_uri, foundry_endpoint, identity_client_id
├── identity.tf                   # UAMI + role assignments core
├── observability.tf              # Log Analytics + App Insights
├── keyvault.tf                   # Key Vault (AVM)
├── postgres.tf                   # Postgres Flex (AVM) + Entra ID admin + extensions
├── blob.tf                       # Storage Account + container privado (AVM)
├── acr.tf                        # ACR (AVM)
├── containerapp.tf               # Container Apps Env + Container App backend (AVM)
├── staticwebapp.tf               # Static Web App (AVM)
├── foundry.tf                    # AI Hub + Project + deployments (azapi)
├── modules/
│   └── azure-resource-group/
│       ├── main.tf
│       ├── variables.tf
│       └── outputs.tf
├── environment/
│   ├── dev.tfvars
│   └── prod.tfvars
├── backend/
│   ├── dev.backend.hcl
│   └── prod.backend.hcl
└── scripts/
    ├── bootstrap-state.sh        # one-time: crea RG + Storage Account de tfstate
    └── infra-deploy.sh           # clean/plan/apply modes con --verbose
```

## 6. Fuera de alcance (explícito)

- Private Endpoints / VNet integration (v0.2.0).
- Multi-región / DR.
- AKS, Helm, kubectl providers (no aplica — Container Apps).
- WAF / Front Door.
- Backups custom de Postgres más allá del default.
- Compliance certifications (SOC2, ISO27001).
- Ambiente `staging`.

## 7. Criterios de éxito

`infra-base@0.1.0` se considera **`status: implemented`** cuando:

1. `terraform apply -var-file=environment/dev.tfvars` corre limpio en `dev` desde un repo recién clonado.
2. Backend Container App responde `200 OK` en `/health` accesible públicamente vía HTTPS (hosted como placeholder hasta `framework-base`).
3. Static Web App sirve el bundle de Angular en `https://miluca.pe` con CDN y SSL (placeholder).
4. UAMI passwordless conecta a Postgres con Entra (script `scripts/get_psql_token.sh` valida).
5. Backend lee y escribe en Blob privado vía MI (sin SAS keys).
6. Backend invoca exitosamente `gpt-5.4` y `gpt-5.4-mini` deployments en Foundry.
7. App Insights registra trazas OpenTelemetry GenAI de un request de prueba con `trace_id` correlado.
8. Pipeline CI/CD aplica cambios via PR + merge.
9. Todos los recursos cumplen política de tagging.
10. `terraform plan` después del apply muestra `0 to add, 0 to change, 0 to destroy` (idempotencia).
11. Snapshot del feature copiado a `versions/v0.1.0/` y entrada en `CHANGELOG.md`.

## 8. Riesgos

| Riesgo | Mitigación |
|---|---|
| Cuota gpt-5.4 inicial baja | Solicitar incremento al crear Foundry resource. Region fallback Sweden Central. |
| Foundry sin AVM dedicado: `azapi_resource` lifecycle complejo | Usar bloques `body` con JSON; documentar refs ARM. Smoke tests E2E. |
| AVM `app-containerapp` puede tener gaps con Container Apps API más reciente | Mantener pinneado en versión validada; usar `azapi_update_resource` para overrides puntuales. |
| Estado Terraform corrompido / pérdida | State remoto en Storage Account con versioning + soft delete activos. |
| Cambios accidentales en `prod` | Environment Protection Rule + manual approve en GitHub Actions para `prod`. |
| Costos en `prod` corriendo idle | `min_replicas=0` en Container App `prod` (cold start ~3s aceptable). Postgres Burstable. Static Web App free. Estimado: ~30 USD/mes idle. |
| Naming collision tras delete (Postgres retiene 7-14 días) | `random_string.suffix` one-time-only persistido en state. |

## 9. Estimado de costo

| Recurso | USD/mes (idle, dev) |
|---|---|
| Container App (D4 workload profile, 1 réplica min) | ~15 |
| Postgres Flex Burstable B1ms 32 GB | ~12 |
| Blob LRS Standard | ~0.20 |
| Static Web App Free | 0 |
| ACR Basic | ~5 |
| Key Vault Standard | ~0.30 |
| Foundry hub + project | 0 (paga uso) |
| OpenAI gpt-5.4 (estimado 100 análisis/mes) | ~20 |
| App Insights + Log Analytics | ~5 |
| **Total dev idle** | **~60 USD/mes** |
| **prod idle (min=0)** | **~30 USD/mes** |

## 10. Glosario

- **AVM**: Azure Verified Modules (`registry.terraform.io/Azure/avm-*`).
- **MI / UAMI**: User-Assigned Managed Identity.
- **OIDC**: OpenID Connect (federated credential GitHub → Azure).
- **RG**: Resource Group.
- **AMW**: Azure Monitor Workspace (no usado en miluca v0.1.0).
- **Entra**: Microsoft Entra ID (antes Azure AD).

## 11. Referencias

- Proyecto referencia: `examples/infra/` (Terraform multi-env con AVM).
- Plan maestro de sesión §12 (lista exhaustiva de patrones).
- AVM registry: https://aka.ms/avm.
- Skill `azure-postgres` para Entra ID passwordless.
- Skill `microsoft-foundry` para Foundry resource provisioning.
