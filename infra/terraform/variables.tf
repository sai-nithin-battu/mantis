variable "enable_resources" {
  description = "Create the consumption demo. Leave false until apply is approved."
  type        = bool
  default     = false
}

variable "enable_registry" {
  description = "Create a Basic registry. It is a daily charge. Leave false."
  type        = bool
  default     = false
}

variable "enable_storage" {
  description = "Create a storage account. The demo uses the container filesystem. Leave false."
  type        = bool
  default     = false
}

variable "enable_key_vault" {
  description = "Create a Key Vault. The demo does not use an API token. Leave false."
  type        = bool
  default     = false
}

variable "enable_worker" {
  description = "Create a separate worker container app. It still needs a tested database."
  type        = bool
  default     = false
}

variable "enable_postgres" {
  description = "Create Azure Database for PostgreSQL. The application has not been executed against PostgreSQL."
  type        = bool
  default     = false
}

variable "enable_monitoring" {
  description = "Create a Log Analytics workspace. This is a paid meter once data is ingested."
  type        = bool
  default     = false
}

variable "subscription_id" {
  description = "Azure subscription. Required by the provider even when no resources are created."
  type        = string
}

variable "tenant_id" {
  description = "Tenant for Key Vault. Not a secret value by itself."
  type        = string
  default     = ""
}

variable "location" {
  description = "Azure region of the resource group. The existing group stays in the region where it was created."
  type        = string
  default     = "uksouth"
}

variable "container_apps_location" {
  description = "Region for the Container Apps environment. Must be allowed by the subscription and support Consumption."
  type        = string
  default     = "germanywestcentral"
}

variable "environment" {
  description = "Name segment such as dev or prod. This is not an Azure account."
  type        = string
  default     = "v2"
}

variable "name_prefix" {
  description = "Short name prefix. Storage and registry names are derived from it."
  type        = string
  default     = "mantis"
}

variable "container_digest" {
  description = "Immutable GHCR manifest digest for ghcr.io/sai-nithin-battu/mantis. Not a tag."
  type        = string
  default     = ""

  validation {
    condition = (
      !var.enable_resources
      || can(regex("^sha256:[0-9a-f]{64}$", var.container_digest))
    )
    error_message = "Set container_digest to the GHCR sha256 digest before enable_resources is true."
  }
}

variable "budget_notification_email" {
  description = "Address for the $10 budget mail. The mail does not stop spending."
  type        = string
  default     = ""

  validation {
    condition     = !var.enable_resources || can(regex("@", var.budget_notification_email))
    error_message = "Set budget_notification_email before enable_resources is true. The alert is not a spending cap."
  }
}

variable "api_token_secret_id" {
  description = "Key Vault secret id for the shared API token. The token value is not in this file."
  type        = string
  default     = ""
}

variable "postgres_administrator" {
  description = "PostgreSQL administrator name. Unused unless enable_postgres is true."
  type        = string
  default     = "mantisadmin"
}

variable "postgres_password" {
  description = "PostgreSQL password. Do not commit a value."
  type        = string
  sensitive   = true
  default     = ""
}

variable "tags" {
  description = "Tags applied when resources are created."
  type        = map(string)
  default     = {}
}
