# Healthcare Agent Control-Plane Kit

Reference implementation for deploying regulated healthcare AI agents with verifiable state-transition safety, HL7-grade traceability, and two-stage Infrastructure as Code.

Zero PHI, zero third-party Python dependencies (pure Python 3.9+ stdlib), and runnable locally in seconds.

## Quickstart

```bash
git clone https://github.com/jsharpe-8020/healthcare-agent-kit.git
cd healthcare-agent-kit

# Run all 4 verification gates (Terraform HCL check, Drift Lock, tamper oracle, TLA+/SQLite replay)
python3 scripts/check_kit.py
```

## What Is Inside

| Directory | Purpose |
|---|---|
| `prior-auth-tla/` | 3-layer formal verification prototype: `PriorAuth.tla` + mutated `PriorAuthBuggy.tla` race condition, SHA-256 `drift_check.py` manifest lock, atomic SQLite CAS state engine with transactional Outbox (`engine.py`), and live DB trace replay + negative tamper oracle (`trace_checker.py`). |
| `terraform/` | Two-stage `anthropics/anthropic` (`~> 0.1.0`) Terraform blueprint splitting org-admin workspaces (`stage1-workspace`) from workspace-scoped Managed Agents, isolated no-egress environments, and vaults (`stage2-agents`), plus a PR-only GitHub Actions plan-audit workflow. |
| `docs/control-plane-brief.md` | Enterprise healthcare agent control-plane brief comparing AWS Bedrock AgentCore/IAM/Greenlight with Anthropic Managed Agents/Terraform, plus an HL7 v2-to-multi-agent traceability mapping. |
| `scripts/check_kit.py` | Self-contained verification runner checking Terraform HCL invariants, Drift Lock integrity, negative tamper detection, and live SQLite trace verification. |

## Verification Layers (`prior-auth-tla/`)

1. **Exhaustive spec + mutation proof:** `PriorAuth.tla` models `DRAFT -> SUBMITTED -> APPROVED/DENIED/CANCELLED -> SubmitClaim` with `NoDoubleSubmission`, `ApprovalRequiredForClaim`, and `SubmissionCountMatchesState`. `PriorAuthBuggy.tla` injects a concurrent retry race that fails with a counterexample.
2. **CI Drift Lock:** `manifest.json` pins SHA-256 hashes of the TLA+ spec, config, buggy spec, and `engine.py`. Modifying engine logic without re-verifying the spec fails `drift_check.py` with exit code 1.
3. **Live SQLite trace replay:** Every atomic compare-and-swap transition in `engine.py` writes an HL7-style Outbox row (`correlation_id`, `idempotency_key`, `producer`, `actor_identity`, `phi_class`, `payload_sha256`) in the same transaction. `trace_checker.py` replays live writes against the formal spec and runs a negative tamper oracle.

## Automated CI

GitHub Actions (`.github/workflows/verify-kit.yml`) runs `python3 scripts/check_kit.py` across Python 3.10 and 3.12 on every push and pull request.

## License

MIT. See [LICENSE](LICENSE).
