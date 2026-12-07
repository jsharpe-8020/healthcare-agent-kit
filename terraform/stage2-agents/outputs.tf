output "environment_id" {
  value       = anthropic_beta_environment.prior_auth_sandbox.id
  description = "Managed Agent execution environment ID."
}

output "vault_id" {
  value       = anthropic_beta_vault.prior_auth_vault.id
  description = "Managed Agent secrets vault ID."
}

output "agent_id" {
  value       = anthropic_beta_agent.prior_auth_triage.id
  description = "Provisioned Managed Agent ID."
}
