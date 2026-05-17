# infra — Resiliency Testing Platform (AKS)

Terraform root module que aprovisiona la plataforma completa de resiliency testing sobre AKS en Azure (Canada Central).

## Stack

| Recurso | Módulo / Recurso |
|---|---|
| Resource Group | `./modules/azure-resource-group` |
| Virtual Network + Subnets | `./modules/azure-virtual-networks` |
| NSG (nodepools) | AVM `azure/avm-res-network-networksecuritygroup` v0.5.1 |
| NSG (private endpoints) | AVM `azure/avm-res-network-networksecuritygroup` v0.5.1 |
| Private DNS Zones | AVM `azure/avm-res-network-privatednszone` |
| ACR | AVM `azure/avm-res-containerregistry-registry` |
| AKS | AVM `azure/avm-res-containerservice-managedcluster` |
| Azure Monitor Workspace | `azurerm_monitor_workspace` |
| Log Analytics Workspace | AVM `azure/avm-res-operationalinsights-workspace` |
| Azure Managed Grafana | `azurerm_dashboard_grafana` |
| Azure Cache for Redis | AVM `azure/avm-res-cache-redis` |
| PostgreSQL Flexible Server | AVM `azure/avm-res-dbforpostgresql-flexibleserver` |
| Workload Identity (UAMI + FedCred) | `azurerm_user_assigned_identity` + `azurerm_federated_identity_credential` |
| OTEL Collector | Helm `open-telemetry/opentelemetry-collector` (contrib distribution) |

---

## Observability Pipeline

k6 chaos tests export metrics via OTLP/gRPC to an OpenTelemetry Collector deployed
in the `chaos-mesh` namespace. The collector converts them to Prometheus format and
exposes a `/metrics` endpoint. Azure Managed Prometheus (`ama-metrics` DaemonSet)
scrapes that endpoint via a PodMonitor and remote-writes to the Azure Monitor
Workspace (AMW). Azure Managed Grafana queries AMW to visualize the results.

```
k6 Job ──OTLP/gRPC:4317──► OTEL Collector ◄──scrape:9102── ama-metrics ──remote-write──► AMW ──► Grafana
```

## Uso rápido

```bash
cd chaos-engineering-framework/infra

terraform init
terraform plan  -var-file=environment/dev.tfvars
terraform apply -var-file=environment/dev.tfvars
```

---

## Modelo de configuración

La configuración se divide en dos bloques con responsabilidades distintas: `kubernetes_namespaces` y `demos`.

### `kubernetes_namespaces` — Identidad y observabilidad

Define **quién existe** en el clúster: qué namespaces se crean, qué ServiceAccount se asocia a cada uno, y qué permisos Azure RBAC recibe su identidad (UAMI) para publicar métricas.

```json
"kubernetes_namespaces": {
  "spring-app-default": {
    "service_account_name": "spring-app-default",
    "role_assignments": [
      { "scope_key": "dcr_prometheus", "role_definition_name": "Monitoring Metrics Publisher" },
      { "scope_key": "amw",            "role_definition_name": "Monitoring Metrics Publisher" }
    ]
  }
}
```

Por cada entrada Terraform crea:

1. **Namespace K8s** con label `azure.workload.identity/use: "true"`
2. **UAMI** (`azurerm_user_assigned_identity`) — la identidad Azure del namespace
3. **Federated Identity Credential** — vincula el UAMI al ServiceAccount vía OIDC (sin secretos)
4. **Role assignments** — permisos Azure RBAC sobre los scopes indicados por `scope_key`

Los `scope_key` válidos son las claves del local `namespace_scope_map` en `main.tf`:

| `scope_key` | Recurso ARM |
|---|---|
| `amw` | Azure Monitor Workspace |
| `dcr_prometheus` | Data Collection Rule (Prometheus) |
| `redis` | Azure Cache for Redis _(solo si `demos.redis.enabled = true`)_ |

> **Regla:** `kubernetes_namespaces` no sabe nada de Redis, PostgreSQL o MSSQL.
> Solo define la identidad y los permisos de control plane (Azure RBAC).

---

### `demos` — Feature flags de recursos Azure

Define **qué servicios Azure se aprovisionan** y **qué namespaces tienen acceso a su plano de datos**.
Cada clave activa o desactiva un módulo Azure completo con un solo `enabled: true/false`.

```json
"demos": {
  "redis": {
    "enabled": true,
    "namespace_access": {
      "spring-app-default": "DataContributorWithInfo",
      "spring-app-tuned":   "DataContributorWithInfo"
    }
  },
  "pgsql": {
    "enabled": true,
    "namespace_access": {
      "spring-app-default": "resiliency_app_readwrite",
      "spring-app-tuned":   "resiliency_app_readwrite"
    }
  },
  "mssql": {
    "enabled": false,
    "namespace_access": {
      "spring-app-default": "resiliency_app_readwrite",
      "spring-app-tuned":   "resiliency_app_readwrite"
    }
  }
}
```

#### Semántica del campo `namespace_access`

El significado del **valor** del map varía por servicio porque cada uno tiene un modelo de autorización distinto:

| Demo | `enabled = true` crea… | Valor de `namespace_access` | Quién lo aplica |
|---|---|---|---|
| `redis` | `module.redis[0]` | Nombre de la **Redis access policy** (e.g. `DataContributorWithInfo`) | **Terraform** — `azurerm_redis_cache_access_policy_assignment` |
| `pgsql` | `module.pgsql[0]` | Nombre del **rol PostgreSQL** a GRANT-ear (e.g. `resiliency_app_readwrite`) | **Script post-provisioning** — `GRANT ROLE TO <uami>` |
| `mssql` | _(futuro)_ | Nombre del **rol SQL Server** a GRANT-ear | **Script post-provisioning** — `ALTER ROLE ... ADD MEMBER` |

> **¿Por qué la diferencia?**
> Redis expone un modelo de acceso ARM (policy objects), que Terraform puede gestionar directamente.
> PostgreSQL y MSSQL delegan los permisos granulares a SQL `GRANT` dentro de la base de datos;
> Terraform solo registra el UAMI como Entra ID administrator del servidor.

---

## Relación entre `kubernetes_namespaces` y `demos`

El mismo UAMI generado por `kubernetes_namespaces` es el que recibe acceso de plano de datos a través de `demos`.

```
kubernetes_namespaces["spring-app-default"]
        │
        ├─ crea ──► UAMI  (azurerm_user_assigned_identity)
        │             │
        │             ├─ FederatedCredential → K8s ServiceAccount "spring-app-default"
        │             │
        │             └─ UAMI.principal_id ──────────────────────────────────────────┐
        │                                                                             │
        └─ role_assignments                                                           │
              ├─ Monitoring Metrics Publisher → AMW                                  │
              └─ Monitoring Metrics Publisher → DCR Prometheus                       │
                                                                                     ▼
demos["redis"].namespace_access["spring-app-default"] = "DataContributorWithInfo"
        │
        └─ crea ──► azurerm_redis_cache_access_policy_assignment
                      object_id = UAMI.principal_id  ◄─────────────────────────────┘
                      access_policy_name = "DataContributorWithInfo"
```

**Separación de responsabilidades:**

| Variable | Responde a | Recursos Terraform |
|---|---|---|
| `kubernetes_namespaces` | ¿Quién existe y puede publicar métricas? | Namespace, UAMI, FedCred, RBAC assignments |
| `demos` | ¿Qué servicio Azure está activo y quién accede? | Módulo del servicio + data-plane access |

Agregar un namespace nuevo solo requiere una entrada en `kubernetes_namespaces`.
Darle acceso a Redis requiere agregar su clave en `demos.redis.namespace_access`.
Ambos cambios son **independientes** entre sí.

---

## Activar / desactivar un demo

### Activar Redis (ya activo en dev)

```json
"demos": {
  "redis": {
    "enabled": true,
    "namespace_access": {
      "spring-app-default": "DataContributorWithInfo"
    }
  }
}
```

### Activar PostgreSQL

```json
"demos": {
  "pgsql": {
    "enabled": true,
    "namespace_access": {
      "spring-app-default": "resiliency_app_readwrite"
    }
  }
}
```

Después del apply, ejecutar el script de post-provisioning para crear el rol en la DB:

```sql
-- Conectar como Entra ID admin (UAMI del namespace)
CREATE ROLE resiliency_app_readwrite;
GRANT CONNECT ON DATABASE resiliencydb TO resiliency_app_readwrite;
GRANT USAGE  ON SCHEMA public           TO resiliency_app_readwrite;
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA public        TO resiliency_app_readwrite;
```

### Desactivar un demo

```json
"demos": {
  "redis": { "enabled": false, "namespace_access": {} }
}
```

`terraform apply` destruye el módulo. El `namespace_access` vacío es opcional pero evita warnings.

---

## Networking & NSGs

La infraestructura implementa una estrategia de **2 NSGs** sobre 3 subnets, alineada con los requisitos de Azure Standard LB + Istio ingress:

```
VNet 192.168.0.0/16
 ├─ snet-aks-system       /24  ──► NSG nodepool (3 reglas explícitas)
 ├─ snet-aks-workload     /24  ──► NSG nodepool (compartido)
 └─ snet-private-endpoints /24 ──► NSG PE (zero-trust: 2 reglas)
```

### NSG nodepool — reglas explícitas

| Prioridad | Nombre | Origen → Destino | Justificación |
|-----------|--------|-------------------|---------------|
| 100 | allow-istio-gateway-inbound | Internet → NodePort 30000-32767 | LB DNAT envía tráfico con IP cliente; DenyAllInBound lo bloquea |
| 110 | allow-aks-apiserver-kubelet | AzureCloud → 443,10250 | Control plane está fuera del VNet (no cubierto por AllowVnetInBound) |
| 120 | allow-aks-tunnel | AzureCloud → 9000 | Túnel de comandos kubectl exec/logs |

### NSG private endpoints — zero-trust

| Prioridad | Nombre | Origen → Destino | Justificación |
|-----------|--------|-------------------|---------------|
| 100 | allow-nodepool-to-pe | Nodepool CIDRs → 443,6380 | Solo pods de AKS acceden a ACR y Redis |
| 4000 | deny-all-other-inbound | * → * | Denegación explícita pre-DenyAllInBound |

> **Nota:** Azure Standard LB ejecuta DNAT *antes* de evaluar NSG en la subnet backend. Por eso el NSG de nodepools permite el rango NodePort (30000-32767), no los puertos del frontend (80/443).
>
> Dos NSGs participan en tráfico AKS: el custom (en subnet) + el AKS-managed (en NIC del MC_ RG). Ambos deben permitir el tráfico (lógica AND).

---

## Notas de diseño

- **Random suffix**: todos los recursos llevan un sufijo aleatorio de 5 caracteres (`local.suffix`) generado una vez y almacenado en el state. Evita conflictos de nombres en Azure durante recreaciones (PostgreSQL, Redis y AKS reservan nombres varios días tras su eliminación).
- **Workload Identity Federation**: los pods autentican con Entra ID vía OIDC token exchange. No hay secretos ni contraseñas en el state.
- **Private DNS Zones**: se crean por cada entrada en `private_dns_zones` del tfvars, independientemente de si el servicio está habilitado. El DNS zone de PostgreSQL existe aunque `demos.pgsql.enabled = false`.
- **Redis race condition (AVM v0.4.0)**: el módulo no declara dependencia interna entre `cache_access_policy` y `cache_access_policy_assignment`. Los assignments se crean como recursos externos (`azurerm_redis_cache_access_policy_assignment.namespace`) con `depends_on = [module.redis]` para garantizar el orden.

---

## Grafana Dashboards

v0.7.0 deploys 6 chaos resiliency dashboards into Azure Managed Grafana declaratively via Terraform.

### Prerequisites

- `az login` active session with **Grafana Admin** role on the AMG instance
- Azure Managed Grafana already provisioned (part of `observability.tf`)
- Azure Monitor Workspace with k6 metrics flowing

### Resources deployed

| Resource | Name | Purpose |
|----------|------|---------|
| `grafana_folder` | Chaos Resiliency | Organizes all chaos dashboards |
| `grafana_data_source` | Chaos Resiliency Prometheus | Explicit Prometheus datasource pointing to AMW (UID: `chaos-prometheus`, `is_default = true`) |
| `grafana_dashboard` × 6 | chaos-flow-summary, chaos-resiliency-{pgsql,redis,eventhub,mssql,reactor} | Loaded as-is from `../dashboard/*.json` |

### Variables

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `grafana_dashboards_enabled` | `bool` | `true` | Set to `false` to skip dashboard provisioning entirely |
| `grafana_folder_name` | `string` | `"Chaos Resiliency"` | Folder name in Grafana UI |

### Disabling dashboards

```hcl
grafana_dashboards_enabled = false
```

This skips creation of the folder, datasource, and all 6 dashboards.

### Authentication

The `grafana` provider reads the `GRAFANA_AUTH` environment variable automatically as a bearer token.
The `infra-deploy.sh` script obtains this token before running `terraform plan/apply`:

```bash
export GRAFANA_AUTH=$(az account get-access-token \
    --resource https://grafana.azure.com \
    --query accessToken -o tsv)
```

### Two-phase bootstrap (new environment only)

When provisioning a **brand new** environment where Azure Managed Grafana does not yet exist,
the `grafana` provider cannot initialize (the URL is unknown). Use this manual procedure:

```bash
# Phase 1: Create Grafana instance + RBAC
export GRAFANA_AUTH=""
terraform apply \
  -target=azurerm_dashboard_grafana.this \
  -target=azurerm_role_assignment.grafana_admin \
  -var-file=environment/dev.tfvars

# Phase 2: Obtain token (now that Grafana exists)
export GRAFANA_AUTH=$(az account get-access-token \
    --resource https://grafana.azure.com \
    --query accessToken -o tsv)

# Phase 3: Full apply (deploys dashboards)
terraform apply -var-file=environment/dev.tfvars
```

For **existing environments** (Grafana already in state), a single `terraform apply` suffices.

### Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `403 Forbidden` on grafana resources | RBAC propagation delay after bootstrap | Wait ~60s, refresh token, retry |
| `GRAFANA_AUTH` empty warning | `az login` session expired or not present | Run `az login` then retry |
| Dashboard shows "No data" | k6 metrics not yet flowing to AMW | Run a resiliency test first |
| Datasource test fails | AMG Managed Identity lacks `Monitoring Data Reader` on AMW | Verify `azurerm_role_assignment.amg_monitoring_reader` |
