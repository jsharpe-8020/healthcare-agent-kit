# Anthropic Managed Agents as Code (HIPAA Sandbox Blueprint)

Two-stage Terraform reference using the official `anthropics/anthropic` (`~> 0.1.0`, public beta) provider.

## Why two stages

1. **Credential-scope boundary:** The provider authenticates before evaluating the execution plan. Provisioning a workspace (`anthropic_workspace`) and resources inside that brand-new workspace (`anthropic_beta_agent`, `anthropic_beta_environment`, `anthropic_beta_vault`) in a single un-aliased `terraform apply` fails because workspace-scoped tokens cannot exist before Stage 1 runs.
2. **Least-privilege separation:** Organization admins own Stage 1 (workspaces and human/service memberships). Application teams own Stage 2 (agent prompts, pinned models, environments, vaults) inside a single workspace blast radius.
3. **Destructive-archive guard:** In the beta provider, `terraform destroy` permanently archives workspaces and agents. Both stages set `lifecycle { prevent_destroy = true }` so accidental teardowns fail fast.

## Compliance question this answers

> *"Who changed which agent prompt, model version, workspace, or member permission — and when?"*

Every change enters Git as a pull request, passes `terraform fmt -check`, `terraform validate`, and `terraform plan -no-color` (see `github-workflow-plan-audit.yml`), and leaves a signed commit + plan diff before apply.

## Running locally (sandbox first)

`terraform` is not currently installed on this Mac (`command -v terraform` returned missing). Install Terraform >= 1.11, then test against a disposable sandbox organization:

```bash
# Install Terraform (choose one)
# brew install hashicorp/tap/terraform
# or download official binary from developer.hashicorp.com/terraform/install

# Stage 1: workspace + least-privilege membership
cd stage1-workspace
export ANTHROPIC_API_KEY="sk-ant-admin-..."
export TF_VAR_organization_id="00000000-0000-0000-0000-000000000000"
terraform init
terraform fmt -check
terraform validate
terraform plan

# Stage 2: managed agent inside that workspace (after issuing workspace-scoped key)
cd ../stage2-agents
export ANTHROPIC_API_KEY="sk-ant-api03-..."
export TF_VAR_workspace_id="wrkspc_0000000000000000000000"
terraform init
terraform validate
terraform plan
```

## Notes & Limits

- Provider `anthropics/anthropic` is in **public beta**; pin `.terraform.lock.hcl` in Git and review schema changes on upgrades.
- Do not enable `terraform apply` in unapproved CI runs; keep apply behind compliance/CODEOWNERS approval.
- Static HCL validation was checked with `scripts/check_kit.py`; live `terraform plan` against Anthropic API has not been run (requires sandbox API key + Terraform binary).
