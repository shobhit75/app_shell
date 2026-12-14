variable "vercel_project_id" {
  description = "Existing AgentSphere Vercel project ID. This stack manages only one Preview environment variable; it does not manage or recreate the project."
  type        = string
  default     = "prj_lJptCWRWBqcfgzU5JCMblJDfXQB1"
}

variable "vercel_team_id" {
  description = "Vercel team that owns the existing AgentSphere project."
  type        = string
  default     = "team_hNCX9fyS83OZfMylj5fIEntN"
}

variable "preview_git_branch" {
  description = "Only this Preview branch receives the generated APP_AUTH_SECRET."
  type        = string
  default     = "work/agentsphere-production-readiness"
}
