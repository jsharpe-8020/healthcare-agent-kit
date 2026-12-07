#!/usr/bin/env python3
"""Prior-Authorization SQLite State Machine with Outbox HL7-style Trace Log.

Enforces the exact transition rules modeled in PriorAuth.tla:
  - Atomic compare-and-swap (CAS) via SQLite transaction + version column
  - Idempotency keys per request_id + action
  - Every state mutation writes a trace event in the SAME DB transaction (Outbox pattern)
  - Zero raw PHI in trace envelopes (Claim-Check pattern via payload_sha256)
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class TransitionError(RuntimeError):
    """Raised when an operation violates PriorAuth.tla transition guards."""


@dataclass(frozen=True)
class RequestState:
    request_id: str
    status: str
    submissions: int
    claim_submitted: bool
    version: int


class PriorAuthEngine:
    def __init__(self, db_path: str | Path, *, producer: str = "agent:prior-auth@v1", actor: str = "iam:role/prior-auth-sandbox") -> None:
        self.db_path = str(db_path)
        self.producer = producer
        self.actor = actor
        self.conn = sqlite3.connect(self.db_path)
        self.conn.isolation_level = None  # explicit BEGIN IMMEDIATE transactions
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS prior_auth_requests (
                request_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                submissions INTEGER NOT NULL,
                claim_submitted INTEGER NOT NULL,
                version INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS idempotency_keys (
                request_id TEXT NOT NULL,
                idem_key TEXT NOT NULL,
                action TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (request_id, idem_key)
            );

            CREATE TABLE IF NOT EXISTS trace_events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL,
                correlation_id TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                event_type TEXT NOT NULL,
                producer TEXT NOT NULL,
                actor_identity TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                phi_class TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,
                before_json TEXT,
                after_json TEXT NOT NULL
            );
            """
        )

    def close(self) -> None:
        self.conn.close()

    def _now(self) -> str:
        return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    def _get(self, request_id: str) -> RequestState | None:
        row = self.conn.execute(
            "SELECT request_id, status, submissions, claim_submitted, version FROM prior_auth_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if not row:
            return None
        return RequestState(row[0], row[1], int(row[2]), bool(row[3]), int(row[4]))

    def _state_dict(self, st: RequestState | None) -> dict[str, Any] | None:
        if st is None:
            return None
        return {
            "status": st.status,
            "submissions": st.submissions,
            "claim_submitted": st.claim_submitted,
            "version": st.version,
        }

    def _record_event(
        self,
        *,
        correlation_id: str,
        idem_key: str,
        event_type: str,
        before: RequestState | None,
        after: RequestState,
        payload_meta: dict[str, Any],
    ) -> None:
        payload_hash = hashlib.sha256(json.dumps(payload_meta, sort_keys=True).encode("utf-8")).hexdigest()
        self.conn.execute(
            """
            INSERT INTO trace_events (
                event_id, correlation_id, idempotency_key, event_type,
                producer, actor_identity, occurred_at, phi_class,
                payload_sha256, before_json, after_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"evt_{uuid.uuid4().hex[:16]}",
                correlation_id,
                idem_key,
                event_type,
                self.producer,
                self.actor,
                self._now(),
                "deidentified",
                payload_hash,
                json.dumps(self._state_dict(before)) if before else None,
                json.dumps(self._state_dict(after)),
            ),
        )

    def create_draft(self, request_id: str) -> RequestState:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            existing = self._get(request_id)
            if existing is not None:
                self.conn.execute("ROLLBACK")
                raise TransitionError(f"request {request_id} already exists")
            st = RequestState(request_id, "DRAFT", 0, False, 0)
            self.conn.execute(
                "INSERT INTO prior_auth_requests VALUES (?, ?, ?, ?, ?)",
                (st.request_id, st.status, st.submissions, int(st.claim_submitted), st.version),
            )
            self._record_event(
                correlation_id=request_id,
                idem_key=f"{request_id}:create",
                event_type="Init",
                before=None,
                after=st,
                payload_meta={"action": "create_draft"},
            )
            self.conn.execute("COMMIT")
            return st
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    def submit_to_payer(self, request_id: str, idem_key: str) -> RequestState:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            st = self._get(request_id)
            if st is None:
                raise TransitionError(f"unknown request {request_id}")

            if st.status == "SUBMITTED":
                # Idempotent retry is ONLY legal while status == SUBMITTED (PriorAuth.tla).
                self._record_event(
                    correlation_id=request_id,
                    idem_key=idem_key,
                    event_type="RetrySubmitIdempotent",
                    before=st,
                    after=st,
                    payload_meta={"action": "retry_idempotent"},
                )
                self.conn.execute("COMMIT")
                return st

            if st.status != "DRAFT":
                raise TransitionError(f"cannot submit from status {st.status}")

            nxt = RequestState(request_id, "SUBMITTED", st.submissions + 1, st.claim_submitted, st.version + 1)
            cur = self.conn.execute(
                "UPDATE prior_auth_requests SET status=?, submissions=?, version=? WHERE request_id=? AND version=?",
                (nxt.status, nxt.submissions, nxt.version, request_id, st.version),
            )
            if cur.rowcount != 1:
                raise TransitionError("CAS version conflict")
            self.conn.execute(
                "INSERT INTO idempotency_keys (request_id, idem_key, action, created_at) VALUES (?, ?, ?, ?)",
                (request_id, idem_key, "SubmitToPayer", self._now()),
            )
            self._record_event(
                correlation_id=request_id,
                idem_key=idem_key,
                event_type="SubmitToPayer",
                before=st,
                after=nxt,
                payload_meta={"action": "submit_to_payer"},
            )
            self.conn.execute("COMMIT")
            return nxt
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    def decide(self, request_id: str, decision: str, idem_key: str) -> RequestState:
        if decision not in ("APPROVED", "DENIED"):
            raise TransitionError(f"invalid decision {decision}")
        event_type = "PayerApprove" if decision == "APPROVED" else "PayerDeny"
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            st = self._get(request_id)
            if st is None or st.status != "SUBMITTED":
                raise TransitionError(f"cannot {decision} from {st.status if st else None}")
            nxt = RequestState(request_id, decision, st.submissions, st.claim_submitted, st.version + 1)
            self.conn.execute(
                "UPDATE prior_auth_requests SET status=?, version=? WHERE request_id=? AND version=?",
                (nxt.status, nxt.version, request_id, st.version),
            )
            self._record_event(
                correlation_id=request_id,
                idem_key=idem_key,
                event_type=event_type,
                before=st,
                after=nxt,
                payload_meta={"decision": decision},
            )
            self.conn.execute("COMMIT")
            return nxt
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    def cancel(self, request_id: str, idem_key: str) -> RequestState:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            st = self._get(request_id)
            if st is None or st.status not in ("DRAFT", "SUBMITTED"):
                raise TransitionError(f"cannot cancel from {st.status if st else None}")
            nxt = RequestState(request_id, "CANCELLED", st.submissions, st.claim_submitted, st.version + 1)
            self.conn.execute(
                "UPDATE prior_auth_requests SET status=?, version=? WHERE request_id=? AND version=?",
                (nxt.status, nxt.version, request_id, st.version),
            )
            self._record_event(
                correlation_id=request_id,
                idem_key=idem_key,
                event_type="CancelDraftOrPending",
                before=st,
                after=nxt,
                payload_meta={"action": "cancel"},
            )
            self.conn.execute("COMMIT")
            return nxt
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    def submit_claim(self, request_id: str, idem_key: str) -> RequestState:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            st = self._get(request_id)
            if st is None or st.status != "APPROVED" or st.claim_submitted:
                raise TransitionError(
                    f"claim requires APPROVED & unsubmitted (got status={st.status if st else None}, claim={st.claim_submitted if st else None})"
                )
            nxt = RequestState(request_id, st.status, st.submissions, True, st.version + 1)
            self.conn.execute(
                "UPDATE prior_auth_requests SET claim_submitted=?, version=? WHERE request_id=? AND version=?",
                (1, nxt.version, request_id, st.version),
            )
            self._record_event(
                correlation_id=request_id,
                idem_key=idem_key,
                event_type="SubmitClaim",
                before=st,
                after=nxt,
                payload_meta={"action": "submit_claim"},
            )
            self.conn.execute("COMMIT")
            return nxt
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    def export_traces(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT seq, event_id, correlation_id, idempotency_key, event_type,
                   producer, actor_identity, occurred_at, phi_class, payload_sha256,
                   before_json, after_json
            FROM trace_events ORDER BY seq ASC
            """
        ).fetchall()
        out = []
        for r in rows:
            out.append({
                "seq": r[0],
                "event_id": r[1],
                "correlation_id": r[2],
                "idempotency_key": r[3],
                "event_type": r[4],
                "producer": r[5],
                "actor_identity": r[6],
                "occurred_at": r[7],
                "phi_class": r[8],
                "payload_sha256": r[9],
                "before": json.loads(r[10]) if r[10] else None,
                "after": json.loads(r[11]),
            })
        return out
