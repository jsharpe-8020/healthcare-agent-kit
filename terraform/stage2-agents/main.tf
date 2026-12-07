terraform {
  required_version = ">= 1.11"

  required_providers {
    anthropic = {
      source  = "anthropics/anthropic"
      version = "~> 0.1.0"
    }
  }
}

# Stage 2 runs with a workspace-scoped credential (ANTHROPIC_API_KEY or `ant` profile)
# pinned to the workspace_id created in Stage 1. Splitting stages avoids single-apply
# credential scope coupling between org admin actions and workspace-scoped Managed Agents.
provider "anthropic" {
  organization_id = var.organization_id
  workspace_id    = var.workspace_id
}

resource "anthropic_beta_environment" "prior_auth_sandbox" {
  name                = "${var.environment}-prior-auth-runtime"
  description         = "Isolated execution environment for prior-auth triage agents (no outbound hosts in sandbox)."
  deletion_protection = true

  config = {
    cloud = {
      networking = {
        limited = {
          allow_package_managers = false
          allowed_hosts          = []
        }
      }
    }
  }
}

resource "anthropic_beta_vault" "prior_auth_vault" {
  display_name        = "${var.environment}-prior-auth-vault"
  deletion_protection = true
  metadata = {
    environment = var.environment
    workflow    = "prior-auth-triage"
  }
}

resource "anthropic_beta_agent" "prior_auth_triage" {
  name                = "${var.environment}-prior-auth-triage"
  description         = "Verifies payer policy criteria and drafts prior-auth packets; never submits to payer portals without clinician approval."
  deletion_protection = true

  model = {
    id = var.agent_model
  }

  system = <<-EOT
    You triage prior-authorization packets against payer clinical policy checklists.
    Hard rules enforced outside this prompt (also validated by runtime policy gates):
    1. Never transmit raw PHI outside approved VPC endpoints.
    2. Never submit a claim or authorization directly; emit a structured draft with source citations and correlation_id.
    3. Escalate ambiguous medical-necessity criteria to a licensed reviewer.
  EOT

  metadata = {
    environment = var.environment
    owner       = "clinical-ops"
  }

  lifecycle {
    prevent_destroy = true
  }
}
