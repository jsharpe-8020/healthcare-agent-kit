# Enterprise Healthcare Agent Control-Plane Brief

*Verified against Terraform Registry and AWS re:Invent documentation. Reference architecture brief for enterprise healthcare AI agent deployments.*

---

## 1. AWS Agent Stack vs. Anthropic Managed Agents + Terraform

Many healthcare systems already run under an AWS BAA. Knowing both control planes — and where each is GA vs. Preview/Beta — lets an architect design around real compliance constraints instead of vendor slides.

| Control-Plane Layer | AWS Stack (re:Invent announcements) | Status (2026-12) | Anthropic Stack | Status (2026-12) | Healthcare / HIPAA Design Note |
|---|---|---|---|---|---|
| **Runtime & Isolation** | **Amazon Bedrock AgentCore** (Runtime, Gateway, Agent Registry, session-level cost/trace, quick-quarantine) | GA / Expanding | **Claude Managed Agents** (`anthropic_beta_environment`, `anthropic_beta_agent`) | Public Beta | Isolate PHI workloads per tenant/workspace; require quick-quarantine / kill switch. |
| **Non-Human Identity** | **AWS IAM for Agents** (verifiable agent identities mapped to IAM roles across EKS / AgentCore) | Preview | **Workspaces + scoped API keys + Vaults** (`anthropic_workspace`, `anthropic_beta_vault`) | Beta | Never share a human or org-wide API key across agents; scope credentials per workflow. |
| **Un-Rewritable Guardrails** | **AWS Greenlight** (automated reasoning outside agent harness; deny-by-default pre-execution checks) | Preview | **External code/policy gates + locked evals + Terraform PR review** | Pattern / Beta | Prompts are advisory; PHI exfiltration and external submission bans must live outside the LLM. |
| **Infrastructure as Code** | CloudFormation / CDK / AWS Terraform Provider | GA | **`anthropics/anthropic` Terraform Provider** (`~> 0.1.0`) | Public Beta | Split Stage 1 (org workspaces/members) from Stage 2 (agents/vaults); guard `prevent_destroy`. |
| **Enterprise Data Graph** | **AWS Context** (shared business glossary/graph over S3, Glue, Redshift, Aurora, DynamoDB, Salesforce, Confluence) | GA | MCP / Context connectors + custom domain registries | GA | Solves metric-definition drift (e.g., clinical vs. revenue-cycle definitions of "discharged"). |
| **Model & Formal Checks** | **Amazon Ergo** (open-weights coding/agent model, ZDR) + **Project C2** (automated reasoning bug finder) | Announced / Preview | Claude models + custom TLA+/TLC / Lean / mutation checks | Available | Treat AWS sponsored claims carefully; verify HIPAA eligibility per region/service before committing. |

### Executive Summary (30 seconds)
> *"In regulated healthcare, prompts aren't a control plane. Whether a hospital runs on AWS (AgentCore + IAM for Agents + Greenlight) or Anthropic (Managed Agents + Terraform workspaces/vaults), three invariants stay the same: every agent gets a scoped non-human identity, every config or prompt change passes a reviewed `plan` diff in Git, and every irreversible action — like submitting a prior auth or touching PHI — is gated outside the model."*

---

## 2. Event-Driven Agent Architecture with HL7-Grade Traceability

**Positioning line:** *"Event-driven agent architecture with HL7-grade traceability."*

Multi-agent workflows turn into an un-auditable black box within six months unless producers, consumers, and event contracts are explicit (David Boyne / Enterprise Integration Patterns). Healthcare engineers already solved this with **HL7 v2** (`ADT^A01` admits, `ORU^R01` results, `MSH-10` Message Control IDs, interface engines for pub/sub & translation, and dead-letter queues).

### Direct Mapping: HL7 v2 -> Multi-Agent Traceability

| HL7 v2 Concept | Multi-Agent Equivalent | Why Compliance Cares |
|---|---|---|
| `MSH-10` Message Control ID | `correlation_id` + `idempotency_key` | Prevents duplicate prior-auth or claim submissions on retry. |
| `MSH-3/4` Sending App/Facility | `producer` + `actor_identity` (IAM / workspace ID) | Proves which agent version or human triggered each state transition. |
| `EVN` / `MSH-9` (`ADT^A01`) | Named domain `event_type` (`prior_auth.packet.drafted`) | Eliminates vague `"agent_ran"` logs; powers catalog & schema evolution. |
| Interface Engine Routing / DLQ | Pub/Sub router + Dead-Letter Queue + Replay | Failed payer calls or malformed EHR payloads never silently vanish. |
| `ACK` (`AA`/`AE`/`AR`) | Typed acceptance/rejection receipt + trace replay | Confirms downstream state matches the formal workflow specification. |

### Minimum Standard Event Envelope (JSONL / Postgres / EventCatalog)

```json
{
  "event_id": "evt_01J...",
  "correlation_id": "pa_20261205_88412",
  "idempotency_key": "pa_20261205_88412:submit:v1",
  "event_type": "prior_auth.submission.requested",
  "schema_version": "1.0.0",
  "producer": "agent:prior-auth-triage@sha-7824187",
  "actor_identity": "iam:role/prior-auth-agent-sandbox",
  "occurred_at": "2026-12-05T20:15:00Z",
  "phi_class": "deidentified",
  "payload_sha256": "e3b0c44298fc1c149afbf4c8996fb924..."
}
```

**Rule:** Never put raw PHI in the event envelope or logs. Store payloads in encrypted tenant storage and pass a **Claim-Check** reference (`payload_ref` + `payload_sha256`).

---

## 3. Systems & Agent Engineering Vocabulary Cheat Sheet

*Core distributed-systems, event-driven architecture, formal verification, and eval engineering terms for regulated agent deployments.*

### Correctness & Concurrency
1. **Idempotency** — Running the same action twice produces the same state as once (critical for claim submissions, prior-auth retries, and webhook delivery).
2. **Invariant** — A rule that must hold in *every* reachable state (e.g., "no claim is submitted without an approved prior auth").
3. **Atomicity (Compare-and-Swap / CAS)** — A state check and state write succeed or fail together, preventing TOCTOU double-submit races.
4. **Linearizability** — Concurrent operations appear to take effect instantaneously in a single real-time order.
5. **Liveness vs. Safety** — Safety: *nothing bad ever happens* (no double-charge). Liveness: *something good eventually happens* (no stuck pending prior auth).
6. **Deadlock / Livelock Freedom** — Agents waiting on locks or retrying each other never freeze forever.
7. **Eventual Consistency** — Replicas/caches converge asynchronously; never make a billing or clinical gating decision from a stale read without version checks.
8. **Determinism** — Same inputs + seed/version produce identical decisions; isolate non-deterministic LLM calls behind deterministic validators.

### Verification, Testing & Evals
9. **Seam** — The public boundary where behavior is tested without reaching into private internals (Matt Pocock).
10. **Vertical Slice (Tracer Bullet)** — One seam, one failing test, one minimal implementation — never write all tests horizontally up front.
11. **Tautological Test** — An assertion that recomputes expected values the same way as the code (passes by construction; worthless).
12. **Mutation Testing (Kill Receipt)** — Deliberately break code or a spec and confirm tests catch it; surviving mutants expose weak assertions.
13. **Property-Based Testing** — Generate hundreds of random/adversarial inputs and assert invariants hold across all of them.
14. **Golden / Snapshot Test** — Freeze known-good outputs (e.g., HL7->FHIR transform) and fail on unintended drift.
15. **Locked Eval / Locked Folds** — Freeze the test harness, metric, and validation split *before* the agent iterates so the agent cannot grade its own homework.
16. **Ablation / Blind Review** — Remove one prompt rule, tool, or skill and measure pass rates blind; cut anything that doesn't beat baseline.
17. **Drift Lock** — CI manifest tying formal specs/ADRs to exact source files so code cannot change without updating or re-verifying the spec.
18. **Live Trace Checking** — Record real database writes during tests and verify every step is legal under a formal spec (TLA+/TLC).

### Event-Driven & Enterprise Integration (HL7 / EIP)
19. **Event Storming** — Mapping domain events, commands, and aggregates with clinicians/operators *before* writing code.
20. **Claim-Check Pattern** — Pass a pointer + hash in events while keeping heavy or sensitive PHI payloads in encrypted storage.
21. **Outbox Pattern** — Write the business row and the outgoing event in the *same* database transaction so DB state and event stream never diverge.
22. **Dead-Letter Queue (DLQ)** — Quarantine unprocessable messages with full context for inspection and safe replay.
23. **Message Translator / Anti-Corruption Layer (ACL)** — Isolate messy legacy EHR/HL7 schemas from clean internal agent domain models.
24. **Schema Evolution (Backward/Forward Compatibility)** — Additive optional fields + explicit `schema_version` so producers and consumers deploy independently.

### Safe Shipping & Operations
25. **Feature Flag & Kill Switch** — Decouple code deploy from traffic activation; shut off a misbehaving agent in seconds without redeploying.
26. **Bisecting Regressions** — Binary-search commits/prompt versions against a deterministic eval to pinpoint the exact breaking change.
27. **Telemetry & Correlation ID** — End-to-end trace linking UI click -> agent prompt -> tool call -> DB write -> payer ACK.
28. **Canary / Shadow Mode** — Run an agent on live events in read-only shadow mode and grade its drafts against human decisions before enabling writes.

### High-Signal UX (for Demo & Clinical Tools)
29. **Recognition Over Recall** — Show payer criteria, inline evidence, and explicit action choices instead of forcing clinicians to remember codes.
30. **Debounce / Throttle & Optimistic Locking** — Prevent accidental double-clicks from firing duplicate submissions; show clear loading, empty, and error states.
