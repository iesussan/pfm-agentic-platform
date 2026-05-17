# =============================================================================
# Azure Cache for Redis  (AVM)
# =============================================================================
# Standard C1 · Entra ID auth · Private Endpoint · developer IP whitelist.
# Activar con demos.redis.enabled = true; namespace_access define qué namespaces
# reciben acceso al plano de datos (Workload Identity, sin contraseñas).
# =============================================================================

module "redis" {
  count   = try(var.demos["redis"].enabled, false) ? 1 : 0
  source  = "Azure/avm-res-cache-redis/azurerm"
  version = "0.4.0"

  name                          = coalesce(var.redis_name, "redis-${local.prefix}")
  resource_group_name           = module.rg.name
  location                      = var.location
  sku_name                      = var.redis_sku_name
  capacity                      = var.redis_capacity
  minimum_tls_version           = var.redis_minimum_tls_version
  public_network_access_enabled = var.redis_public_network_access_enabled
  enable_non_ssl_port           = false
  enable_telemetry              = false
  zones                         = var.redis_zones

  redis_configuration = {
    active_directory_authentication_enabled = var.redis_azure_ad_enabled
    maxmemory_policy                        = "allkeys-lru"
  }

  # Workloads reach Redis via private IP; DNS resolves FQDN to the PE address.
  private_endpoints = {
    redis_pe = {
      subnet_resource_id            = module.vnet.subnet_ids["snet-private-endpoints"]
      private_dns_zone_resource_ids = [module.private_dns_zone["redis"].resource_id]
    }
  }

  # Developer IPs whitelisted for local tooling (redis-cli, RedisInsight).
  # Production: set public_network_access_enabled = false and empty this map.
  cache_firewall_rules = {
    for idx, ip in tolist(var.developer_ip_addresses) :
    "developer_${idx}" => {
      name     = "developer_${idx}"
      start_ip = ip
      end_ip   = ip
    }
  }

  # DataContributorWithInfo: full read/write + INFO for health checks.
  cache_access_policies = {
    data_contributor_with_info = {
      name        = "DataContributorWithInfo"
      permissions = "+@read +@write +@set +@sortedset +@list +@hash +@string +@bitmap +@hyperloglog +@geo +@stream +@pubsub +@connection +@transaction +@scripting +@slow +@fast +info allkeys"
    }
  }

  # Assignments se crean fuera del módulo (ver recurso abajo) para forzar
  # depends_on sobre cache_access_policies — el AVM v0.4.0 no lo declara internamente.
  cache_access_policy_assignments = {}

  tags = local.base_tags

  depends_on = [module.rg]
}

# Wait for Redis API to stabilize after creation — access policy endpoints
# may return connection resets or timeouts if called immediately.
resource "time_sleep" "redis_ready" {
  count           = try(var.demos["redis"].enabled, false) ? 1 : 0
  create_duration = "60s"
  depends_on      = [module.redis]
}

# Assignments separados del módulo para garantizar orden: policy → assignment.
# El AVM redis v0.4.0 usa access_policy_name como string literal (sin referencia
# implícita al recurso policy), causando race condition en apply concurrente.
resource "azurerm_redis_cache_access_policy_assignment" "namespace" {
  for_each = try(var.demos["redis"].enabled, false) ? var.demos["redis"].namespace_access : {}

  name               = each.key
  redis_cache_id     = one(module.redis[*].resource_id)
  access_policy_name = each.value
  object_id          = azurerm_user_assigned_identity.namespace[each.key].principal_id
  object_id_alias    = each.key

  timeouts {
    create = "15m"
    delete = "15m"
  }

  depends_on = [time_sleep.redis_ready]
}

# =============================================================================
# PostgreSQL Flexible Server  (AVM)
# =============================================================================
# Burstable B1ms · Entra ID-only auth (no password) · Private Endpoint.
# Activar con demos.pgsql.enabled = true; namespace_access define los UAMIs
# que se registran como AD administrators del servidor.
# =============================================================================

module "pgsql" {
  count   = try(var.demos["pgsql"].enabled, false) ? 1 : 0
  source  = "Azure/avm-res-dbforpostgresql-flexibleserver/azurerm"
  version = "0.2.1"

  name                = coalesce(var.pgsql_name, "pgsql-${local.prefix}")
  resource_group_name = module.rg.name
  location            = var.location
  server_version      = var.pgsql_server_version

  sku_name   = var.pgsql_sku_name
  storage_mb = var.pgsql_storage_mb

  backup_retention_days        = 7
  geo_redundant_backup_enabled = false
  auto_grow_enabled            = true
  zone                         = "2"

  high_availability = null

  # Entra ID-only: password_auth_enabled = false elimina la necesidad de
  # administrator_login / administrator_password. Los pods usan OIDC token
  # exchange vía Workload Identity Federation; no hay secretos en el state.
  authentication = {
    active_directory_auth_enabled = true
    password_auth_enabled         = false
    tenant_id                     = data.azurerm_client_config.current.tenant_id
  }

  # Dos grupos de AD administrators:
  #   terraform_provisioner → identidad que ejecuta Terraform (SP en CI/CD, User en local).
  #     Permite conectar con psql/DBeaver directamente sin scripts adicionales.
  #   namespace UAMIs → los pods autentican vía Workload Identity Federation como admins.
  # Ajustar pgsql_admin_principal_type = "User" cuando se provisiona con az login.
  ad_administrator = merge(
    {
      terraform_provisioner = {
        tenant_id      = data.azurerm_client_config.current.tenant_id
        object_id      = data.azurerm_client_config.current.object_id
        principal_name = "terraform-provisioner"
        principal_type = var.pgsql_admin_principal_type
      }
    },
    {
      for ns_key, _ in try(var.demos["pgsql"].namespace_access, {}) :
      replace(ns_key, "-", "_") => {
        tenant_id      = data.azurerm_client_config.current.tenant_id
        object_id      = azurerm_user_assigned_identity.namespace[ns_key].principal_id
        principal_name = "uami-${local.prefix}-${ns_key}"
        principal_type = "ServicePrincipal"
      }
    }
  )

  # Developer IPs whitelisted for local tooling (psql, DBeaver).
  # Production: set public_network_access_enabled = false and empty this map.
  public_network_access_enabled = true
  firewall_rules = {
    for idx, ip in tolist(var.developer_ip_addresses) :
    "developer_${idx}" => {
      name             = "developer_${idx}"
      start_ip_address = ip
      end_ip_address   = ip
    }
  }

  # PostGIS + UUID extensions enabled at server level.
  server_configuration = {
    azure_extensions = {
      name   = "azure.extensions"
      config = "POSTGIS,POSTGIS_TOPOLOGY,UUID-OSSP"
    }
  }

  databases = {
    resiliencydb = {
      name      = var.pgsql_database_name
      charset   = "UTF8"
      collation = "en_US.utf8"
    }
  }

  # Workloads reach PostgreSQL via private IP; DNS resolves FQDN to the PE address.
  private_endpoints = {
    pgsql_pe = {
      subnet_resource_id            = module.vnet.subnet_ids["snet-private-endpoints"]
      private_dns_zone_resource_ids = [module.private_dns_zone["pgsql"].resource_id]
    }
  }

  enable_telemetry = false
  tags             = local.base_tags

  depends_on = [module.rg]
}



# =============================================================================
# Azure SQL Server (MSSQL)  (AVM)
# =============================================================================
# Standard S0 · Entra ID-only auth · Private Endpoint.
# Activar con demos.mssql.enabled = true; namespace_access es informativo (los
# UAMIs se agregan como members del Entra ID Group que es admin del servidor).
#
# Multi-admin pattern: Azure SQL solo permite UN admin Entra ID por servidor.
# Workaround: un Entra ID Group es admin, los UAMIs son members del group.
#   terraform_provisioner → identidad que ejecuta Terraform (queda en el group).
#   namespace UAMIs       → cada uno se agrega como member; heredan poderes admin.
# Esto permite múltiples co-administradores reales (crear DBs, users, GRANT, etc.).
# =============================================================================

# Entra ID Group que actuará como admin de Azure SQL.
# Los miembros heredan permisos de SQL admin (crear DBs, users, GRANT, etc.).
resource "azuread_group" "mssql_admins" {
  count = try(var.demos["mssql"].enabled, false) ? 1 : 0

  display_name     = "sql-admins-${local.prefix}"
  description      = "Members are SQL Server admins (terraform_provisioner + namespace UAMIs). Managed by Terraform."
  security_enabled = true
  owners           = [data.azurerm_client_config.current.object_id]
}

# Identidad que ejecuta Terraform → member del group (admin SQL).
# Permite conectar con sqlcmd/SSMS directamente sin scripts adicionales.
resource "azuread_group_member" "mssql_admin_provisioner" {
  count = try(var.demos["mssql"].enabled, false) ? 1 : 0

  group_object_id  = azuread_group.mssql_admins[0].object_id
  member_object_id = data.azurerm_client_config.current.object_id
}

# Namespace UAMIs → members del group (cada uno con poderes admin sobre SQL).
# Cumple Q4: workload identity puede administrar mssql (CREATE DATABASE, USER, etc.).
resource "azuread_group_member" "mssql_admin_namespace" {
  for_each = try(var.demos["mssql"].enabled, false) ? var.demos["mssql"].namespace_access : {}

  group_object_id  = azuread_group.mssql_admins[0].object_id
  member_object_id = azurerm_user_assigned_identity.namespace[each.key].principal_id
}

module "mssql" {
  count   = try(var.demos["mssql"].enabled, false) ? 1 : 0
  source  = "Azure/avm-res-sql-server/azurerm"
  version = "0.2.1"

  name                = coalesce(var.mssql_name, "mssql-${local.prefix}")
  resource_group_name = module.rg.name
  location            = var.location
  server_version      = "12.0"

  # Entra ID-only auth: azuread_authentication_only = true bloquea SQL Auth.
  # Solo el Entra ID Group "mssql_admins" (y sus members) puede acceder al servidor.
  # No se generan ni almacenan passwords en el state.
  azuread_administrator = {
    login_username              = azuread_group.mssql_admins[0].display_name
    object_id                   = azuread_group.mssql_admins[0].object_id
    tenant_id                   = data.azurerm_client_config.current.tenant_id
    azuread_authentication_only = true
  }

  # Public access kept for developer connectivity; AKS uses private endpoint.
  public_network_access_enabled = true

  firewall_rules = {
    for idx, ip in tolist(var.developer_ip_addresses) :
    "developer_${idx}" => {
      name             = "developer_${idx}"
      start_ip_address = ip
      end_ip_address   = ip
    }
  }

  databases = {
    resiliencydb = {
      name                        = var.mssql_database_name
      sku_name                    = var.mssql_database_sku
      max_size_gb                 = var.mssql_database_max_size_gb
      zone_redundant              = var.mssql_database_zone_redundant
      short_term_retention_policy = {
        retention_days           = 7
        backup_interval_in_hours = 12
      }
    }
  }

  # Workloads reach SQL Server via private IP; DNS resolves FQDN to the PE address.
  private_endpoints = {
    sql_pe = {
      subresource_name              = "sqlServer"
      subnet_resource_id            = module.vnet.subnet_ids["snet-private-endpoints"]
      private_dns_zone_resource_ids = [module.private_dns_zone["mssql"].resource_id]
    }
  }

  enable_telemetry = false
  tags             = local.base_tags

  depends_on = [
    module.rg,
    azuread_group_member.mssql_admin_provisioner,
  ]
}
