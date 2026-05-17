# =============================================================================
# Variables — miluca infra-base
# =============================================================================

# -----------------------------------------------------------------------------
# Global identity
# -----------------------------------------------------------------------------

variable "subscription_id" {
  description = "Azure Subscription ID where all resources are deployed."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be a valid GUID."
  }
}

variable "project" {
  description = "Short project identifier. Used as prefix in all resource names (lowercase, no spaces)."
  type        = string
  default     = "miluca"

  validation {
    condition     = can(regex("^[a-z0-9-]{2,12}$", var.project))
    error_message = "project must be 2-12 lowercase alphanumeric characters or hyphens."
  }
}

variable "environment" {
  description = "Deployment environment. Controls naming and may gate certain features."
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be one of: dev, prod."
  }
}

variable "location" {
  description = "Primary Azure region. Restricted to regions where gpt-5.4 deployments are available."
  type        = string

  validation {
    condition     = contains(["eastus2", "swedencentral"], var.location)
    error_message = "location must be eastus2 or swedencentral (gpt-5.4 GA regions in 2026)."
  }
}

variable "location_short" {
  description = "Short code appended to resource names to identify the region (e.g., eus2, swc)."
  type        = string

  validation {
    condition     = can(regex("^[a-z]{2,6}$", var.location_short))
    error_message = "location_short must be 2-6 lowercase letters."
  }
}

# -----------------------------------------------------------------------------
# Tagging
# -----------------------------------------------------------------------------

variable "tags" {
  description = "Additional tags merged onto every resource. Base tags (project, environment, managed_by, repo) are always applied."
  type        = map(string)
  default     = {}
}

variable "tags_repo" {
  description = "Repository URL or name tagged on resources for traceability."
  type        = string
  default     = "https://github.com/jesussan/miluca"
}

# -----------------------------------------------------------------------------
# Resource Group (idempotency flag)
# -----------------------------------------------------------------------------

variable "resource_group_exists" {
  description = "If true, import the existing RG instead of creating it. Useful when the RG was provisioned out-of-band."
  type        = bool
  default     = false
}

# -----------------------------------------------------------------------------
# Entra ID groups for RBAC
# -----------------------------------------------------------------------------

variable "devs_group_object_id" {
  description = "Entra ID Group object_id for `gr-miluca-devs`. Created during bootstrap-state.sh; passed in via tfvars."
  type        = string
}

# -----------------------------------------------------------------------------
# Developer access (allowlist for Postgres firewall + ACR)
# -----------------------------------------------------------------------------

variable "developer_ip_addresses" {
  description = "Public IPv4 addresses (without /32) allowed to reach Postgres + ACR for development. Empty list disables developer access (e.g. in prod)."
  type        = list(string)
  default     = []

  validation {
    condition = alltrue([
      for ip in var.developer_ip_addresses :
      can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}$", ip))
    ])
    error_message = "Each developer_ip_addresses entry must be a plain IPv4 (no CIDR)."
  }
}

# -----------------------------------------------------------------------------
# Postgres
# -----------------------------------------------------------------------------

variable "postgres_sku_name" {
  description = "Postgres Flex Server SKU. Default Burstable B1ms for dev."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "postgres_storage_mb" {
  description = "Postgres storage in MB."
  type        = number
  default     = 32768
}

variable "postgres_version" {
  description = "Postgres major version."
  type        = string
  default     = "17"
}

variable "postgres_database_name" {
  description = "Initial database created on the server."
  type        = string
  default     = "miluca"
}

# -----------------------------------------------------------------------------
# Container App (backend)
# -----------------------------------------------------------------------------

variable "container_app_min_replicas" {
  description = "Minimum replicas for the backend Container App. Set to 0 in prod to scale-to-zero (cold start ~3s)."
  type        = number
  default     = 1
}

variable "container_app_max_replicas" {
  description = "Maximum replicas for the backend Container App."
  type        = number
  default     = 3
}

variable "container_app_image" {
  description = "Initial image for the backend Container App. Replaced by CI/CD post-deploy."
  type        = string
  default     = "mcr.microsoft.com/azuredocs/aci-helloworld:latest"
}

# -----------------------------------------------------------------------------
# Foundry / Azure OpenAI
# -----------------------------------------------------------------------------

variable "foundry_models" {
  description = "Map of Foundry model deployments. Keys are deployment names, values include model details."
  type = map(object({
    model_name    = string
    model_version = string
    sku_name      = string
    sku_capacity  = number
  }))
  default = {
    "gpt-5.4" = {
      model_name    = "gpt-5.4"
      model_version = "2026-03-05"
      sku_name      = "Standard"
      sku_capacity  = 50
    }
    "gpt-5.4-mini" = {
      model_name    = "gpt-5.4-mini"
      model_version = "2026-03-05"
      sku_name      = "Standard"
      sku_capacity  = 100
    }
  }
}

# -----------------------------------------------------------------------------
# Static Web App
# -----------------------------------------------------------------------------

variable "static_web_app_sku" {
  description = "Static Web App SKU: Free for dev, Standard for prod (custom domain SLA + auth)."
  type        = string
  default     = "Free"

  validation {
    condition     = contains(["Free", "Standard"], var.static_web_app_sku)
    error_message = "static_web_app_sku must be Free or Standard."
  }
}

variable "static_web_app_custom_domain" {
  description = "Custom domain for Static Web App. Empty string disables custom domain binding."
  type        = string
  default     = ""
}

# -----------------------------------------------------------------------------
# Blob Storage (PDFs)
# -----------------------------------------------------------------------------

variable "blob_pdfs_container_name" {
  description = "Name of the private Blob container for PDFs."
  type        = string
  default     = "pdfs"
}
