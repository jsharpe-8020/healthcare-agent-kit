terraform {
  required_version = ">= 1.11"

  required_providers {
    anthropic = {
      source  = "anthropics/anthropic"
      version = "~> 0.1.0"
    }
  }
}

# Admin-scoped provider for organization-level workspaces and memberships.
# Authenticate via ANTHROPIC_API_KEY (admin key) or `ant auth login --profile admin`
# (never commit keys or prompt for them in chat).
provider "anthropic" {
  alias           = "admin"
  organization_id = var.organization_id
}

resource "anthropic_workspace" "clinical_ops" {
  provider            = anthropic.admin
  name                = "${var.environment}-clinical-ops"
  deletion_protection = true

  data_residency = {
    workspace_geo          = "us"
    allowed_inference_geos = ["us"]
    default_inference_geo  = "us"
  }

  # Extra Terraform guard alongside provider deletion_protection = true.
  lifecycle {
    prevent_destroy = true
  }
}

resource "anthropic_workspace_member" "operators" {
  for_each       = var.workspace_members
  provider       = anthropic.admin
  workspace_id   = anthropic_workspace.clinical_ops.id
  user_id        = each.value.user_id
  workspace_role = each.value.workspace_role
}
