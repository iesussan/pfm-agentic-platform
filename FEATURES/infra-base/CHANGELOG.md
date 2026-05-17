# Changelog — `infra-base`

Sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Semantic Versioning](https://semver.org/lang/es/).

## [Unreleased]

## [0.1.0] — DRAFT

### Added — Plataforma base Azure con Terraform + AVM
- **Estructura plana** en `infra/`: root flat con `*.tf` files + multi-environment via `environment/{dev,prod}.tfvars` + backend config separado por env (`backend/{dev,prod}.backend.hcl`). Patrón portado de `examples/infra/`.
- **Azure Verified Modules (AVM)** como default para todos los recursos donde existe módulo oficial: managed-identity, log-analytics, app-insights, key-vault, storage-account, container-registry, app-managedenvironment, app-containerapp, web-staticsite, postgresql-flexibleserver.
- **Módulo local** `azure-resource-group` con flag `exists` para patrón "create OR import existing" (portado de `examples/infra/modules/`).
- **Foundry** vía `azapi_resource` (AI Hub + Project + deployments `gpt-5.4@2026-03-05` y `gpt-5.4-mini`).
- **Random suffix** one-time-only persistido en state para evitar reservas Azure tras delete.
- **Naming**: `${project}-${environment}-${suffix}` + `location_short`.
- **Tagging**: `local.base_tags` con `project`, `environment`, `managed_by`, `repo` + extras por env.
- **Identidad**: User-Assigned Managed Identity `id-${prefix}-backend` con roles mínimos (`Storage Blob Data Contributor`, `Key Vault Secrets User`, `AcrPull`, `Cognitive Services OpenAI User`, Postgres Entra admin).
- **CI/CD GitHub Actions** con federated credentials OIDC: `terraform.yml` con `plan` en PR + `apply` en main (auto dev / manual approve prod via GitHub Environments).
- **Scripts**: `bootstrap-state.sh` (one-time setup), `infra-deploy.sh` (clean/plan/apply con `--verbose`), `get_psql_token.sh`, `smoke/{postgres,blob,foundry}.py`.
- **Variables con `validation { condition / error_message }`** fail-fast para project, environment, location, location_short, etc.
- **`.gitignore`** específico Terraform (`*.tfstate`, `*.tfplan`, `.terraform/`, override files).
- **Sin Private Endpoints / VNet** (diferido a v0.2.0): recursos públicos con ACL (Postgres firewall + ACR ip rules + Container App HTTPS-only).

### Decisions
- **Estructura plana** sobre `envs/{dev,prod}/main.tf` separados — patrón validado en `examples/infra/`.
- **Backend config por env** sobre Terraform Workspaces — explícito > implícito.
- **AVM por default** sobre módulos custom — calidad/auditoría garantizada.
- **State remoto** desde el primer apply (Storage Account `stmilucaiacstate` + container `tfstate`).
- **Federated credential GitHub OIDC** sobre Service Principal con secret — sin secrets en CI.
- **Región primaria East US 2** (gpt-5.4 GA + Postgres Flex + latencia ~85ms desde Lima); fallback Sweden Central.
- **Sin AKS, sin Helm, sin kubectl, sin Grafana** — Container Apps vs el stack del ejemplo de referencia.

### Out of scope (Fase 2 o más)
- Private Endpoints / VNet integration.
- Multi-región / Disaster Recovery.
- WAF / Front Door.
- Compliance certifications (SOC2, ISO27001).
- Ambiente `staging`.
- Backups custom Postgres > default 7d.

### Cost estimate
- `dev` idle: ~60 USD/mes (Container App D4, Postgres B1ms, ACR Basic, App Insights low ingestion, OpenAI ~100 análisis/mes).
- `prod` idle: ~30 USD/mes con `min_replicas=0` Container App.

### References
- Proyecto referencia: `examples/infra/` (Terraform multi-env con AVM).
- Plan maestro de sesión §12 (lista exhaustiva de patrones).
- AVM registry: https://aka.ms/avm.
- Skill `azure-postgres` para Entra ID passwordless en Postgres.
- Skill `microsoft-foundry` para Foundry resource provisioning.

[Unreleased]: ../../compare/infra-base/v0.1.0...HEAD
[0.1.0]: ../../tree/infra-base/v0.1.0
