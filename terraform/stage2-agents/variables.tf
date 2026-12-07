variable "organization_id" {
  type        = string
  description = "Claude Console Organization UUID."
}

variable "workspace_id" {
  type        = string
  description = "Workspace ID (wrkspc_...) created by Stage 1."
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

variable "agent_model" {
  type        = string
  default     = "claude-sonnet-4-6"
  description = "Pinned model identifier; upgrades go through PR review + eval suite."
}
