output "workspace_id" {
  description = "Created workspace ID (wrkspc_...) used to scope Stage 2 Managed Agent credentials."
  value       = anthropic_workspace.clinical_ops.id
}

output "workspace_created_at" {
  description = "RFC 3339 workspace creation timestamp for compliance audit logs."
  value       = anthropic_workspace.clinical_ops.created_at
}
