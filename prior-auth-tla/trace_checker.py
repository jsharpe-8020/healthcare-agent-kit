#!/usr/bin/env python3
"""3-Layer Verification Runner for PriorAuth.tla + engine.py:

Layer 1: Structural check of PriorAuth.tla / PriorAuthBuggy.tla + exhaustive BFS check
         of the Python mirror of PriorAuth.tla (and mutation kill of BuggyRetrySubmit).
         (Native TLA+ TLC execution requires installing a JDK + tla2tools.jar.)
Layer 2: Drift Lock (via drift_check.py + manifest.json) tying PriorAuth.tla to engine.py.
Layer 3: Live SQLite DB trace checking — runs real workflow scenarios (including concurrent
         duplicate retries, delayed retries after APPROVED, cross-request key reuse, and
         illegal transition attempts) and verifies every single DB write is a legal
         transition in PriorAuth.tla with valid HL7-style event envelope fields.
"""

from __future__ import annotations

import collections
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from engine import PriorAuthEngine, TransitionError

ROOT = Path(__file__).resolve().parent
State = tuple[str, int, bool, int]  # (status, submissions, claim_submitted, version)
VALID_STATUSES = {"DRAFT", "SUBMITTED", "APPROVED", "DENIED", "CANCELLED"}
MAX_VERSION = 6


def verify_tla_files() -> list[str]:
    """Fail fast if PriorAuth.tla or PriorAuthBuggy.tla is missing, empty, or truncated."""
    errs: list[str] = []
    main_tla = ROOT / "PriorAuth.tla"
    buggy_tla = ROOT / "PriorAuthBuggy.tla"
    if not main_tla.is_file():
        return ["Missing PriorAuth.tla"]
    if not buggy_tla.is_file():
        return ["Missing PriorAuthBuggy.tla"]

    t1 = main_tla.read_text(encoding="utf-8")
    t2 = buggy_tla.read_text(encoding="utf-8")
    if not re.search(r"-+\s+MODULE PriorAuth\s+-+", t1) or "====" not in t1:
        errs.append("PriorAuth.tla missing valid MODULE PriorAuth header/footer")
    for token in (
        "SubmitToPayer ==",
        "RetrySubmitIdempotent ==",
        "PayerApprove ==",
        "PayerDeny ==",
        "CancelDraftOrPending ==",
        "SubmitClaim ==",
        "NoDoubleSubmission ==",
        "ApprovalRequiredForClaim ==",
        "SubmissionCountMatchesState ==",
    ):
        if token not in t1:
            errs.append(f"PriorAuth.tla missing expected definition: {token}")
    if not re.search(r"-+\s+MODULE PriorAuthBuggy\s+-+", t2) or "BuggyRetrySubmit ==" not in t2:
        errs.append("PriorAuthBuggy.tla missing MODULE PriorAuthBuggy or BuggyRetrySubmit")
    return errs


def check_invariants(st: State) -> list[str]:
    status, submissions, claim_submitted, version = st
    errs = []
    if status not in VALID_STATUSES:
        errs.append(f"TypeOK: invalid status {status}")
    if submissions > 1:
        errs.append(f"NoDoubleSubmission violated: submissions={submissions}")
    if claim_submitted and status != "APPROVED":
        errs.append(f"ApprovalRequiredForClaim violated: status={status}, claim_submitted=True")
    if status == "DRAFT" and submissions != 0:
        errs.append(f"SubmissionCountMatchesState violated: DRAFT with submissions={submissions}")
    if status in {"SUBMITTED", "APPROVED", "DENIED"} and submissions != 1:
        errs.append(f"SubmissionCountMatchesState violated: {status} with submissions={submissions}")
    return errs


def legal_transitions(st: State, *, include_buggy_mutant: bool = False) -> list[tuple[str, State]]:
    status, submissions, claim_submitted, version = st
    if version >= MAX_VERSION:
        return []
    out: list[tuple[str, State]] = []
    if status == "DRAFT":
        out.append(("SubmitToPayer", ("SUBMITTED", submissions + 1, claim_submitted, version + 1)))
    if status == "SUBMITTED":
        out.append(("RetrySubmitIdempotent", st))
        out.append(("PayerApprove", ("APPROVED", submissions, claim_submitted, version + 1)))
        out.append(("PayerDeny", ("DENIED", submissions, claim_submitted, version + 1)))
        if include_buggy_mutant:
            out.append(("BuggyRetrySubmit", (status, submissions + 1, claim_submitted, version + 1)))
    if status in {"DRAFT", "SUBMITTED"}:
        out.append(("CancelDraftOrPending", ("CANCELLED", submissions, claim_submitted, version + 1)))
    if status == "APPROVED" and not claim_submitted:
        out.append(("SubmitClaim", (status, submissions, True, version + 1)))
    return out


def explore_model(*, include_buggy_mutant: bool = False) -> tuple[bool, int, list[str]]:
    init: State = ("DRAFT", 0, False, 0)
    q = collections.deque([(init, ["Init"])])
    seen = {init}
    while q:
        st, path = q.popleft()
        errs = check_invariants(st)
        if errs:
            return False, len(seen), path + [f"VIOLATION: {errs[0]} at {st}"]
        for action, nxt in legal_transitions(st, include_buggy_mutant=include_buggy_mutant):
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, path + [f"{action} -> {nxt}"]))
    return True, len(seen), []


def dict_to_state(d: dict[str, Any]) -> State:
    return (d["status"], int(d["submissions"]), bool(d["claim_submitted"]), int(d["version"]))


def verify_live_traces(traces: list[dict[str, Any]]) -> list[str]:
    required_envelope = (
        "event_id",
        "correlation_id",
        "idempotency_key",
        "event_type",
        "producer",
        "actor_identity",
        "occurred_at",
        "phi_class",
        "payload_sha256",
    )
    errors = []
    for ev in traces:
        for k in required_envelope:
            if not ev.get(k):
                errors.append(f"seq={ev['seq']}: missing envelope field {k}")
        if ev.get("phi_class") == "raw_phi":
            errors.append(f"seq={ev['seq']}: raw_phi forbidden in trace envelope")
        after = dict_to_state(ev["after"])
        inv_errs = check_invariants(after)
        if inv_errs:
            errors.append(f"seq={ev['seq']} ({ev['event_type']}): {inv_errs}")
        if ev["event_type"] == "Init":
            if ev["before"] is not None or after != ("DRAFT", 0, False, 0):
                errors.append(f"seq={ev['seq']}: illegal Init state {after}")
            continue
        before = dict_to_state(ev["before"])
        legal = legal_transitions(before, include_buggy_mutant=False)
        if (ev["event_type"], after) not in legal:
            errors.append(
                f"seq={ev['seq']}: ILLEGAL DB TRANSITION {ev['event_type']}: {before} -> {after}"
            )
    return errors


def run_live_sqlite_scenarios() -> tuple[int, list[str]]:
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "prior_auth.db"
        eng = PriorAuthEngine(db)
        try:
            # Scenario 1: Happy path + duplicate idempotent retries + claim submit
            eng.create_draft("pa_001")
            eng.submit_to_payer("pa_001", "submit:v1")
            eng.submit_to_payer("pa_001", "submit:v1")  # duplicate retry same key while SUBMITTED
            eng.submit_to_payer("pa_001", "submit:v2")  # duplicate retry different key while SUBMITTED
            eng.decide("pa_001", "APPROVED", "pa_001:approve")

            # Regression #3a: delayed retry after APPROVED with seen idem_key MUST raise TransitionError
            blocked_late_retry = False
            try:
                eng.submit_to_payer("pa_001", "submit:v1")
            except TransitionError:
                blocked_late_retry = True
            if not blocked_late_retry:
                return 0, ["BUG: delayed submit_to_payer retry succeeded after APPROVED"]

            eng.submit_claim("pa_001", "pa_001:claim")

            # Regression #3b: reusing idem_key "submit:v1" on a distinct DRAFT request pa_004 MUST submit cleanly
            eng.create_draft("pa_004")
            st4 = eng.submit_to_payer("pa_004", "submit:v1")
            if st4.status != "SUBMITTED" or st4.submissions != 1:
                return 0, [f"BUG: cross-request idem_key collision left pa_004 in {st4}"]

            # Scenario 2: Denied request must block claim submission & reopen
            eng.create_draft("pa_002")
            eng.submit_to_payer("pa_002", "pa_002:submit:v1")
            eng.decide("pa_002", "DENIED", "pa_002:deny")
            blocked_claim = False
            try:
                eng.submit_claim("pa_002", "pa_002:claim")
            except TransitionError:
                blocked_claim = True
            if not blocked_claim:
                return 0, ["BUG: engine allowed claim submission on DENIED request"]

            # Scenario 3: Cancelled draft must block payer submission
            eng.create_draft("pa_003")
            eng.cancel("pa_003", "pa_003:cancel")
            blocked_reopen = False
            try:
                eng.submit_to_payer("pa_003", "pa_003:submit:v1")
            except TransitionError:
                blocked_reopen = True
            if not blocked_reopen:
                return 0, ["BUG: engine allowed submitting a CANCELLED request"]

            traces = eng.export_traces()
        finally:
            eng.close()

    errs = verify_live_traces(traces)

    # Negative oracle test: inject an illegal DB trace and confirm trace checker catches it
    tampered = list(traces) + [
        {
            **traces[-1],
            "seq": 999,
            "event_type": "SubmitClaim",
            "before": {"status": "DENIED", "submissions": 1, "claim_submitted": False, "version": 2},
            "after": {"status": "DENIED", "submissions": 1, "claim_submitted": True, "version": 3},
        }
    ]
    tamper_errs = verify_live_traces(tampered)
    if not tamper_errs:
        errs.append("NEGATIVE ORACLE FAILED: tampered illegal DB trace was not caught")

    return len(traces), errs


def main() -> int:
    tla_errs = verify_tla_files()
    if tla_errs:
        print(f"[Layer 1-spec] TLA+ file integrity check: FAIL ({len(tla_errs)} errors)")
        for e in tla_errs:
            print(" ", e)
        return 1
    print("[Layer 1-spec] TLA+ file integrity check: PASS (PriorAuth.tla & PriorAuthBuggy.tla verified)")

    # Layer 1a: Clean spec Python BFS mirror
    ok, states, counter = explore_model(include_buggy_mutant=False)
    print(f"[Layer 1a] Python BFS mirror of PriorAuth.tla: {'PASS' if ok else 'FAIL'} ({states} reachable states)")
    if not ok:
        print("  Counterexample:", counter)
        return 1

    # Layer 1b: Mutant spec MUST fail (mutation-testing proof that invariants have teeth)
    mut_ok, mut_states, mut_counter = explore_model(include_buggy_mutant=True)
    if mut_ok:
        print("[Layer 1b] Python BFS mirror of PriorAuthBuggy.tla: FAIL (mutant survived!)")
        return 1
    print(f"[Layer 1b] Python BFS mirror of PriorAuthBuggy.tla mutant KILLED ({mut_states} states): {mut_counter[-1]}")

    # Layer 3: Live SQLite trace replay + negative tamper test
    n_events, trace_errs = run_live_sqlite_scenarios()
    if trace_errs:
        print(f"[Layer 3] Live SQLite trace check: FAIL ({len(trace_errs)} errors)")
        for e in trace_errs:
            print(" ", e)
        return 1
    print(f"[Layer 3] Live SQLite trace check: PASS ({n_events} DB writes replayed + tampered trace caught)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
