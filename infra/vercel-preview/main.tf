terraform {
  required_version = ">= 1.11.0"

  # Keep the state (which includes the generated random_password result)
  # outside the tracked tree. The repository already ignores .secrets/.
  backend "local" {
    path = "../../.secrets/agentsphere-preview.tfstate"
  }

  required_providers {
    random = {
      source  = "hashicorp/random"
      version = "= 3.9.1"
    }
    vercel = {
      source  = "vercel/vercel"
      version = "= 5.31.0"
    }
  }
}

provider "vercel" {
  # Authentication is supplied through VERCEL_API_TOKEN in the local process.
  team = var.vercel_team_id
}

resource "random_password" "app_auth_secret" {
  length  = 64
  special = false
  upper   = true
  lower   = true
  numeric = true
}

resource "vercel_project_environment_variable" "app_auth_secret" {
  project_id = var.vercel_project_id
  key        = "APP_AUTH_SECRET"

  # Write-only: the Vercel provider does not persist this value in its
  # environment-variable resource state. The random_password resource does
  # retain it in the local Terraform state so the Preview smoke test can use
  # the exact same secret.
  value_wo         = random_password.app_auth_secret.result
  value_wo_version = 1

  target     = ["preview"]
  git_branch = var.preview_git_branch
  sensitive  = true
  comment    = "Terraform-managed, branch-scoped AgentSphere Preview HMAC secret. Never use in Production."
}
