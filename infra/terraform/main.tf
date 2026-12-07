# Azure sketch for a later deployment. Nothing here has been applied.
# enable_resources defaults to false, so a plan creates no resources until
# that variable is set. Terraform was not installed in the environment that
# `terraform fmt -check`, `terraform init -backend=false`, and
# `terraform validate` passed with Terraform 1.9.8 and azurerm 3.117.1.
# No Azure credentials were used and terraform apply was not run.
# This sketch is not a working deployment. The application has no Azure Blob
# adapter. A local PostgreSQL test is not this Azure server.
#
# State can contain resource ids and secret references. Keep the state file
# in locked remote storage before any real plan. Do not commit state.

terraform {
  required_version = ">= 1.5.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.117"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}

resource "azurerm_resource_group" "mantis" {
  count    = var.enable_resources ? 1 : 0
  name     = "${var.name_prefix}-${var.environment}-rg"
  location = var.location
  tags     = var.tags
}

resource "azurerm_user_assigned_identity" "app" {
  count               = var.enable_resources ? 1 : 0
  name                = "${var.name_prefix}-${var.environment}-id"
  location            = azurerm_resource_group.mantis[0].location
  resource_group_name = azurerm_resource_group.mantis[0].name
  tags                = var.tags
}

resource "azurerm_container_registry" "mantis" {
  count               = var.enable_resources ? 1 : 0
  name                = replace("${var.name_prefix}${var.environment}acr", "-", "")
  resource_group_name = azurerm_resource_group.mantis[0].name
  location            = azurerm_resource_group.mantis[0].location
  sku                 = "Basic"
  admin_enabled       = false
  tags                = var.tags
}

resource "azurerm_role_assignment" "acr_pull" {
  count                = var.enable_resources ? 1 : 0
  scope                = azurerm_container_registry.mantis[0].id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.app[0].principal_id
}

resource "azurerm_storage_account" "audit" {
  count                         = var.enable_resources ? 1 : 0
  name                          = substr(replace("${var.name_prefix}${var.environment}audit", "-", ""), 0, 24)
  resource_group_name           = azurerm_resource_group.mantis[0].name
  location                      = azurerm_resource_group.mantis[0].location
  account_tier                  = "Standard"
  account_replication_type      = "LRS"
  min_tls_version               = "TLS1_2"
  public_network_access_enabled = false
  tags                          = var.tags
}

resource "azurerm_storage_container" "uploads" {
  count                 = var.enable_resources ? 1 : 0
  name                  = "uploads"
  storage_account_name  = azurerm_storage_account.audit[0].name
  container_access_type = "private"
}

resource "azurerm_key_vault" "mantis" {
  count                      = var.enable_resources ? 1 : 0
  name                       = substr("${var.name_prefix}-${var.environment}-kv", 0, 24)
  location                   = azurerm_resource_group.mantis[0].location
  resource_group_name        = azurerm_resource_group.mantis[0].name
  tenant_id                  = var.tenant_id
  sku_name                   = "standard"
  enable_rbac_authorization  = true
  purge_protection_enabled   = true
  soft_delete_retention_days = 7
  tags                       = var.tags
}

resource "azurerm_log_analytics_workspace" "mantis" {
  count               = var.enable_resources && var.enable_monitoring ? 1 : 0
  name                = "${var.name_prefix}-${var.environment}-logs"
  location            = azurerm_resource_group.mantis[0].location
  resource_group_name = azurerm_resource_group.mantis[0].name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = var.tags
}

resource "azurerm_container_app_environment" "mantis" {
  count                      = var.enable_resources ? 1 : 0
  name                       = "${var.name_prefix}-${var.environment}-env"
  location                   = azurerm_resource_group.mantis[0].location
  resource_group_name        = azurerm_resource_group.mantis[0].name
  log_analytics_workspace_id = var.enable_monitoring ? azurerm_log_analytics_workspace.mantis[0].id : null
  tags                       = var.tags
}

resource "azurerm_container_app" "api" {
  count                        = var.enable_resources ? 1 : 0
  name                         = "${var.name_prefix}-${var.environment}-api"
  container_app_environment_id = azurerm_container_app_environment.mantis[0].id
  resource_group_name          = azurerm_resource_group.mantis[0].name
  revision_mode                = "Single"
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.app[0].id]
  }

  ingress {
    external_enabled = false
    target_port      = 8000
    transport        = "http"

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "api"
      image  = var.container_image
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "MANTIS_EXPOSURE"
        value = "network"
      }

      env {
        name  = "MANTIS_BIND"
        value = "0.0.0.0"
      }

      env {
        name        = "MANTIS_API_TOKEN"
        secret_name = "api-token"
      }
    }
  }

  secret {
    name                = "api-token"
    key_vault_secret_id = var.api_token_secret_id
    identity            = azurerm_user_assigned_identity.app[0].id
  }
}

resource "azurerm_container_app" "worker" {
  count                        = var.enable_resources && var.enable_worker ? 1 : 0
  name                         = "${var.name_prefix}-${var.environment}-worker"
  container_app_environment_id = azurerm_container_app_environment.mantis[0].id
  resource_group_name          = azurerm_resource_group.mantis[0].name
  revision_mode                = "Single"
  tags                         = var.tags

  template {
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "worker"
      image  = var.container_image
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "MANTIS_ROLE"
        value = "worker"
      }
    }
  }
}

resource "azurerm_postgresql_flexible_server" "mantis" {
  count                  = var.enable_resources && var.enable_postgres ? 1 : 0
  name                   = "${var.name_prefix}-${var.environment}-pg"
  resource_group_name    = azurerm_resource_group.mantis[0].name
  location               = azurerm_resource_group.mantis[0].location
  version                = "16"
  administrator_login    = var.postgres_administrator
  administrator_password = var.postgres_password
  sku_name               = "B_Standard_B1ms"
  storage_mb             = 32768
  zone                   = "1"
  tags                   = var.tags
}
