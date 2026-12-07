# Prior-Auth Formal Verification & Live SQLite Trace Checker

Three-layer verification prototype for healthcare prior-authorization and claim workflows (inspired by TLA+ / TLC drift locks and live DB trace replay):

1. **Layer 1 (Exhaustive Model Check + Mutation Proof):** `PriorAuth.tla` models `DRAFT -> SUBMITTED -> APPROVED/DENIED/CANCELLED -> SubmitClaim` with invariants `NoDoubleSubmission`, `ApprovalRequiredForClaim`, and `SubmissionCountMatchesState`. `PriorAuthBuggy.tla` introduces a concurrent retry race (`BuggyRetrySubmit`) that MUST fail with a counterexample.
2. **Layer 2 (Drift Lock):** `manifest.json` pins SHA-256 hashes of `PriorAuth.tla`, `PriorAuth.cfg`, `PriorAuthBuggy.tla`, and `engine.py`. `drift_check.py` fails CI if `engine.py` changes without spec re-verification.
3. **Layer 3 (Live SQLite Trace Replay):** `engine.py` executes atomic compare-and-swap transitions in SQLite and writes an HL7-style Outbox trace row (`correlation_id`, `idempotency_key`, `producer`, `actor_identity`, `phi_class`, `payload_sha256`) inside the same DB transaction. `trace_checker.py` replays every real DB write against the spec and runs a negative tamper oracle to prove illegal writes are caught.

## Run locally

```bash
python3 drift_check.py
python3 trace_checker.py
```

## Optional: Run with official TLA+ TLC (requires JDK + tla2tools.jar)

```bash
# Install OpenJDK/Temurin (macOS /usr/bin/java is a stub until a JDK is installed)
# Download tla2tools.jar from github.com/tlaplus/tlaplus/releases, then:
java -cp tla2tools.jar tlc2.TLC -config PriorAuth.cfg PriorAuth.tla
```
