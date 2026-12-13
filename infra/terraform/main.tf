# Consumption demo. enable_resources defaults to false, so a plan creates
# nothing until that variable is set. Registry, storage, Key Vault, PostgreSQL,
# the worker, and monitoring stay off. Do not apply without approval.
# State can contain resource ids. Do not commit state.
# The restricted public demo uses this configuration when enable_resources is true.
# Optional paid extras stay off. This sketch is not a working deployment of those extras,
# and it is not an enterprise production deployment.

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

locals {
  container_image = "ghcr.io/sai-nithin-battu/mantis@${var.container_digest}"
  api_hostname = (
    var.enable_resources
    ? "${var.name_prefix}-${var.environment}.${azurerm_container_app_environment.mantis[0].default_domain}"
    : ""
  )
}

resource "azurerm_resource_group" "mantis" {
  count    = var.enable_resources ? 1 : 0
  name     = "rg-${var.name_prefix}-${var.environment}"
  location = var.location
  tags     = var.tags
}

resource "azurerm_user_assigned_identity" "app" {
  count               = var.enable_resources && (var.enable_registry || var.enable_key_vault) ? 1 : 0
  name                = "${var.name_prefix}-${var.environment}-id"
  location            = azurerm_resource_group.mantis[0].location
  resource_group_name = azurerm_resource_group.mantis[0].name
  tags                = var.tags
}

resource "azurerm_container_registry" "mantis" {
  count               = var.enable_resources && var.enable_registry ? 1 : 0
  name                = replace("${var.name_prefix}${var.environment}acr", "-", "")
  resource_group_name = azurerm_resource_group.mantis[0].name
  location            = azurerm_resource_group.mantis[0].location
  sku                 = "Basic"
  admin_enabled       = false
  tags                = var.tags
}

resource "azurerm_role_assignment" "acr_pull" {
  count                = var.enable_resources && var.enable_registry ? 1 : 0
  scope                = azurerm_container_registry.mantis[0].id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.app[0].principal_id
}

resource "azurerm_storage_account" "audit" {
  count                         = var.enable_resources && var.enable_storage ? 1 : 0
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
  count                 = var.enable_resources && var.enable_storage ? 1 : 0
  name                  = "uploads"
  storage_account_name  = azurerm_storage_account.audit[0].name
  container_access_type = "private"
}

resource "azurerm_key_vault" "mantis" {
  count                      = var.enable_resources && var.enable_key_vault ? 1 : 0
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
  location                   = var.container_apps_location
  resource_group_name        = azurerm_resource_group.mantis[0].name
  log_analytics_workspace_id = var.enable_monitoring ? azurerm_log_analytics_workspace.mantis[0].id : null
  tags                       = var.tags
}

resource "azurerm_container_app" "api" {
  count                        = var.enable_resources ? 1 : 0
  name                         = "${var.name_prefix}-${var.environment}"
  container_app_environment_id = azurerm_container_app_environment.mantis[0].id
  resource_group_name          = azurerm_resource_group.mantis[0].name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = var.tags

  ingress {
    external_enabled = true
    target_port      = 8000
    transport        = "http"

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0
    max_replicas = 1

    http_scale_rule {
      name                = "http-scaler"
      concurrent_requests = "10"
    }

    container {
      name   = "api"
      image  = local.container_image
      cpu    = 0.5
      memory = "1Gi"

      startup_probe {
        transport               = "HTTP"
        port                    = 8000
        path                    = "/health"
        interval_seconds        = 5
        timeout                 = 3
        failure_count_threshold = 10
      }

      liveness_probe {
        transport               = "HTTP"
        port                    = 8000
        path                    = "/health"
        interval_seconds        = 10
        timeout                 = 3
        failure_count_threshold = 3
      }

      readiness_probe {
        transport               = "HTTP"
        port                    = 8000
        path                    = "/health"
        interval_seconds        = 10
        timeout                 = 3
        failure_count_threshold = 3
      }

      env {
        name  = "MANTIS_EXPOSURE"
        value = "demo"
      }

      env {
        name  = "MANTIS_BIND"
        value = "0.0.0.0"
      }

      env {
        name  = "MANTIS_PORT"
        value = "8000"
      }

      env {
        name  = "MANTIS_RETRIEVAL_STRATEGY"
        value = "lexical"
      }

      env {
        name  = "MANTIS_LIVE_INFERENCE"
        value = "0"
      }

      env {
        name  = "HF_HUB_OFFLINE"
        value = "1"
      }

      env {
        name  = "MANTIS_MAX_DESK_BYTES"
        value = "33554432"
      }

      env {
        name  = "LANGSMITH_TRACING"
        value = "false"
      }

      env {
        name  = "LANGCHAIN_TRACING_V2"
        value = "false"
      }

      env {
        name  = "MANTIS_ALLOWED_HOSTS"
        value = local.api_hostname
      }

      env {
        name  = "CONTAINER_APP_HOSTNAME"
        value = local.api_hostname
      }
    }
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
    min_replicas = 0
    max_replicas = 1

    container {
      name   = "worker"
      image  = local.container_image
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "MANTIS_ROLE"
        value = "worker"
      }
    }
  }
}

resource "azurerm_consumption_budget_subscription" "demo" {
  count           = var.enable_resources ? 1 : 0
  name            = "mantis-v2-10"
  subscription_id = "/subscriptions/${var.subscription_id}"
  amount          = 10
  time_grain      = "Monthly"

  time_period {
    start_date = "2026-12-01T00:00:00Z"
    end_date   = "2027-12-01T00:00:00Z"
  }

  filter {
    dimension {
      name   = "ResourceGroupName"
      values = [azurerm_resource_group.mantis[0].name]
    }
  }

  notification {
    enabled        = true
    threshold      = 50
    operator       = "GreaterThanOrEqualTo"
    threshold_type = "Actual"
    contact_emails = [var.budget_notification_email]
  }

  notification {
    enabled        = true
    threshold      = 90
    operator       = "GreaterThanOrEqualTo"
    threshold_type = "Actual"
    contact_emails = [var.budget_notification_email]
  }

  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThanOrEqualTo"
    threshold_type = "Forecasted"
    contact_emails = [var.budget_notification_email]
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
