output "app_auth_secret" {
  description = "Generated AgentSphere Preview HMAC secret. Capture it into APP_AUTH_SECRET without echoing it; never paste it into chat or logs."
  value       = random_password.app_auth_secret.result
  sensitive   = true
}

output "environment_variable_id" {
  description = "Vercel environment variable ID managed by this stack."
  value       = vercel_project_environment_variable.app_auth_secret.id
}
