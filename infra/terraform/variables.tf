variable "enable_resources" {
  description = "Create Azure resources. Leave false. This file has not been applied."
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
  description = "Azure region."
  type        = string
  default     = "uksouth"
}

variable "environment" {
  description = "Name segment such as dev or prod. This is not an Azure account."
  type        = string
  default     = "dev"
}

variable "name_prefix" {
  description = "Short name prefix. Storage and registry names are derived from it."
  type        = string
  default     = "mantis"
}

variable "container_image" {
  description = "Image reference. No image has been published from this repository."
  type        = string
  default     = "mantis:unreleased"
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
