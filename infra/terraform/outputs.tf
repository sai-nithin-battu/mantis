output "container_image" {
  description = "Public GHCR image pinned by digest. Empty until container_digest is set."
  value       = var.container_digest == "" ? null : local.container_image
}

output "resource_group_name" {
  description = "Resource group name, or null when resources are disabled."
  value       = try(azurerm_resource_group.mantis[0].name, null)
}

output "container_apps_location" {
  description = "Region of the Container Apps environment, or null when resources are disabled."
  value       = try(azurerm_container_app_environment.mantis[0].location, null)
}

output "api_fqdn" {
  description = "Public hostname of the API container app, or null when resources are disabled."
  value       = try(azurerm_container_app.api[0].ingress[0].fqdn, null)
}

output "registry_login_server" {
  description = "Registry host. Not a credential."
  value       = try(azurerm_container_registry.mantis[0].login_server, null)
}

output "api_identity_id" {
  description = "User-assigned identity resource id."
  value       = try(azurerm_user_assigned_identity.app[0].id, null)
}

output "key_vault_name" {
  description = "Key Vault name. Secret values are not outputs."
  value       = try(azurerm_key_vault.mantis[0].name, null)
}
