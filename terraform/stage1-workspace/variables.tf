variable "organization_id" {
  type        = string
  description = "Claude Console Organization UUID (`ant auth status`)."
}

variable "environment" {
  type        = string
  default     = "sandbox"
  description = "Deployment tier (sandbox, staging, prod)."

  validation {
    condition     = contains(["sandbox", "staging", "prod"], var.environment)
    error_message = "environment must be one of: sandbox, staging, prod."
  }
}

variable "workspace_members" {
  type = map(object({
    user_id        = string
    workspace_role = string
  }))
  default     = {}
  description = "Least-privilege map of member handle to { user_id, workspace_role }."

  validation {
    condition = alltrue([
      for _, m in var.workspace_members : contains(
        ["workspace_admin", "workspace_developer", "workspace_restricted_developer", "workspace_user"],
        m.workspace_role
      )
    ])
    error_message = "workspace_role must be one of: workspace_admin, workspace_developer, workspace_restricted_developer, workspace_user."
  }
}
