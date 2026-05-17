---
feature: infra-base
artifact: tasks
version: 0.1.0
status: approved
depends_on:
  - spec@0.1.0
  - plan@0.1.0
---

# Tasks — `infra-base@0.1.0`

> Lista accionable. Marcar progreso: `[ ]` pendiente, `[~]` en progreso, `[x]` hecho.

## Bootstrap manual (una sola vez)

- [ ] **B1** — Confirmar suscripción Azure y región primaria (East US 2; fallback Sweden Central).
- [ ] **B2** — Crear grupos Entra ID: `gr-miluca-devs`, `gr-miluca-prod-approvers`.
- [ ] **B3** — Crear `rg-miluca-iac-state` (region East US 2).
- [ ] **B4** — Crear Storage Account `stmilucaiacstate` (LRS, versioning + soft delete + public access disabled, RBAC mode).
- [ ] **B5** — Crear container `tfstate`.
- [ ] **B6** — Asignar `Storage Blob Data Contributor` sobre `stmilucaiacstate` a `gr-miluca-devs`.
- [ ] **B7** — Crear Service Principal `sp-miluca-iac` con federated credentials GitHub OIDC (main + PR + dev/prod environments).
- [ ] **B8** — Asignar `Contributor` sobre suscripción + `User Access Administrator` sobre `rg-miluca-{env}-*` a `sp-miluca-iac`.
- [ ] **B9** — `infra/scripts/bootstrap-state.sh` (idempotente, documenta cada paso).

## Layout del repo

- [ ] **L1** — Crear `infra/{modules,environment,backend,scripts,docs}` + `.gitignore` (`*.tfstate`, `*.tfplan`, `.terraform/`, override files).
- [ ] **L2** — `infra/README.md` con quickstart (init, plan, apply, smoke validations).
- [ ] **L3** — `infra/terraform.tf` con `required_version >= 1.9` + `required_providers` (azurerm 4.0, azapi 2.4, azuread 3.0, random, time, modtm).

## Configuración base

- [ ] **C1** — `infra/variables.tf`: variables globales con `validation` (project regex, environment in [dev,prod], location in [eastus2, swedencentral], location_short regex).
- [ ] **C2** — `infra/variables.tf`: variables de cada recurso (postgres_sku, container_app_min/max_replicas, foundry_models, etc.).
- [ ] **C3** — `infra/providers.tf`: `azurerm`, `azapi`, `azuread` providers + `features {}`.
- [ ] **C4** — `infra/main.tf`: `data.azurerm_client_config.current` + `random_string.suffix` + locals (`prefix`, `base_tags`).
- [ ] **C5** — `infra/outputs.tf`: backend_url, frontend_url, postgres_fqdn, kv_uri, foundry_endpoint, blob_account_url, container_pdfs, identity_client_id, identity_principal_id.
- [ ] **C6** — `infra/environment/dev.tfvars` (con valores reales de subscription + project=miluca + environment=dev + tags + developer_ips).
- [ ] **C7** — `infra/environment/prod.tfvars` espejo de dev con `min_replicas=0` + tags `environment=prod` + developer_ips=[].
- [ ] **C8** — `infra/backend/dev.backend.hcl` y `prod.backend.hcl` apuntando a `stmilucaiacstate/tfstate/{env}.tfstate`.

## Módulo local

- [ ] **M1** — `infra/modules/azure-resource-group/{main,variables,outputs}.tf` (port adaptado de `examples/infra/`).

## Recursos Azure (uno por archivo)

- [ ] **R1** — `infra/main.tf`: invocar `module "rg"` (local con flag `exists`) → `rg-${prefix}-${location_short}`.
- [ ] **R2** — `infra/identity.tf`: AVM `Azure/avm-res-managedidentity-userassignedidentity` → UAMI `id-${prefix}-backend`.
- [ ] **R3** — `infra/observability.tf`: AVM `operationalinsights-workspace` (Log Analytics) + AVM `insights-component` (App Insights workspace-based) + connection string en KV.
- [ ] **R4** — `infra/keyvault.tf`: AVM `keyvault-vault` (RBAC mode) + role assignments: `Key Vault Secrets User` a UAMI; `Key Vault Administrator` a `gr-miluca-devs`.
- [ ] **R5** — `infra/acr.tf`: AVM `containerregistry-registry` (Basic SKU) + role `AcrPull` a UAMI.
- [ ] **R6** — `infra/postgres.tf`: AVM `dbforpostgresql-flexibleserver` (Burstable B1ms, 32GB, server-level Entra admin = `gr-miluca-devs`, extension `pg_trgm` para búsqueda fuzzy de comercios) + firewall rules.
- [ ] **R7** — `infra/blob.tf`: AVM `storage-storageaccount` (Standard LRS, container `pdfs` privado, lifecycle Hot→Cool 90d→Archive 365d) + role `Storage Blob Data Contributor` a UAMI.
- [ ] **R8** — `infra/foundry.tf`: `azapi_resource` para AI Hub + AI Project + deployments `gpt-5.4@2026-03-05` y `gpt-5.4-mini` + role `Cognitive Services OpenAI User` a UAMI.
- [ ] **R9** — `infra/containerapp.tf`: AVM `app-managedenvironment` + AVM `app-containerapp` (backend, ingress externo HTTPS, identity = UAMI, env vars from Key Vault refs, scale rules min/max replicas).
- [ ] **R10** — `infra/staticwebapp.tf`: AVM `web-staticsite` (Free tier dev, Standard prod) + custom domain `miluca.pe` y `www.miluca.pe`.

## CI/CD

- [ ] **G1** — `.github/workflows/terraform.yml`:
  - `on: pull_request paths infra/**` → plan + comment.
  - `on: push main paths infra/**` → apply dev (auto) + apply prod (manual approve via Environment).
- [ ] **G2** — Configurar GitHub Environments `dev` (auto-apply) y `prod` (manual approve required).
- [ ] **G3** — Configurar variables/secrets en GitHub: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` (federated credentials, no secrets).

## Scripts

- [ ] **S1** — `infra/scripts/bootstrap-state.sh` (idempotente, ejecutable manualmente).
- [ ] **S2** — `infra/scripts/infra-deploy.sh` con modos `clean/plan/apply` + `--verbose` (port adaptado de `examples/infra/`, sin Grafana auth).
- [ ] **S3** — `infra/scripts/get_psql_token.sh` (port adaptado para token Entra ID hacia Postgres).
- [ ] **S4** — `infra/scripts/smoke/foundry.py` (Python: llama a gpt-5.4-mini con MI auth y verifica respuesta).
- [ ] **S5** — `infra/scripts/smoke/blob.py` (Python: upload + read PDF dummy con MI).
- [ ] **S6** — `infra/scripts/smoke/postgres.py` (Python: SELECT 1 con token Entra).

## Tagging y políticas

- [ ] **P1** — `local.base_tags` aplicado a todos los recursos vía `tags = local.base_tags`.
- [ ] **P2** — Validar con `az resource list --tag project=miluca` que todos llevan tags.

## Documentación

- [ ] **D1** — `infra/README.md` con quickstart completo (init, plan, apply, smoke).
- [ ] **D2** — `infra/architecture.md` con diagrama Mermaid + rationale de decisiones AVM/local + naming + tags.
- [ ] **D3** — `infra/runbook.md` con procedimientos: rotar secrets, ampliar quota Foundry, reiniciar Container App revision, restaurar Postgres point-in-time, recuperar tfstate corrupto.

## Validación

- [ ] **V1** — `terraform init -backend-config=backend/dev.backend.hcl` exitoso.
- [ ] **V2** — `terraform plan -var-file=environment/dev.tfvars` sin errores.
- [ ] **V3** — `terraform apply` corre limpio, todos los recursos creados.
- [ ] **V4** — Backend Container App responde 200 OK en `/health` (placeholder `nginx:alpine` o similar hasta que llegue framework-base).
- [ ] **V5** — Static Web App sirve placeholder en `https://miluca.pe`.
- [ ] **V6** — `bash scripts/smoke/postgres.py` pasa.
- [ ] **V7** — `bash scripts/smoke/blob.py` pasa.
- [ ] **V8** — `bash scripts/smoke/foundry.py` pasa.
- [ ] **V9** — App Insights muestra trazas con `trace_id` correlado.
- [ ] **V10** — `terraform plan` segunda corrida = `0 to add, 0 to change, 0 to destroy`.
- [ ] **V11** — Pipeline GitHub Actions: PR comenta plan; merge a main → apply dev exitoso; manual approve dispara apply prod.

## Cierre de versión

- [ ] **CV1** — Marcar `spec.md`, `plan.md`, `tasks.md` como `status: implemented`.
- [ ] **CV2** — Snapshot a `FEATURES/infra-base/versions/v0.1.0/`.
- [ ] **CV3** — Entrada `[0.1.0]` en `CHANGELOG.md`.
- [ ] **CV4** — Tag git `infra-base/v0.1.0`.

## Definition of Done

`infra-base@0.1.0` se cierra cuando:
1. Todos los items B*, L*, C*, M*, R*, G*, S*, P*, D*, V*, CV* en `[x]`.
2. Los 11 criterios del spec §7 verificados.
3. PR mergeado y deploy `dev` accesible.
4. Costo en `dev` validado contra Azure Cost Management tras 7 días (~60 USD/mes).
