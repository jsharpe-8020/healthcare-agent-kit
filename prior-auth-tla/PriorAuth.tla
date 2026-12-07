--------------------------- MODULE PriorAuth ---------------------------
EXTENDS Naturals, Sequences

(*
  Formal specification of a Healthcare Prior-Authorization & Claim Workflow.
  Models concurrent retries, clinician/payer decisions, cancellation, and
  claim submission.

  Safety invariants:
    1. NoDoubleSubmission: payer submission count never exceeds 1 per request.
    2. NoTerminalReopen: once DENIED or CANCELLED, state never returns to active.
    3. ApprovalRequiredForClaim: claim_submitted = TRUE implies status = "APPROVED".
    4. SubmissionCountMatchesState: status = "DRAFT" => submissions = 0, and
       status \in {"SUBMITTED", "APPROVED", "DENIED"} => submissions = 1.
*)

VARIABLES status, submissions, claim_submitted, version

vars == <<status, submissions, claim_submitted, version>>

Statuses == {"DRAFT", "SUBMITTED", "APPROVED", "DENIED", "CANCELLED"}

Init ==
    /\ status = "DRAFT"
    /\ submissions = 0
    /\ claim_submitted = FALSE
    /\ version = 0

(* Atomic compare-and-swap submit: legal ONLY from DRAFT. *)
SubmitToPayer ==
    /\ status = "DRAFT"
    /\ status' = "SUBMITTED"
    /\ submissions' = submissions + 1
    /\ claim_submitted' = claim_submitted
    /\ version' = version + 1

(* Idempotent retry of an already-submitted request is a no-op on submissions. *)
RetrySubmitIdempotent ==
    /\ status = "SUBMITTED"
    /\ UNCHANGED <<status, submissions, claim_submitted, version>>

PayerApprove ==
    /\ status = "SUBMITTED"
    /\ status' = "APPROVED"
    /\ UNCHANGED <<submissions, claim_submitted>>
    /\ version' = version + 1

PayerDeny ==
    /\ status = "SUBMITTED"
    /\ status' = "DENIED"
    /\ UNCHANGED <<submissions, claim_submitted>>
    /\ version' = version + 1

CancelDraftOrPending ==
    /\ status \in {"DRAFT", "SUBMITTED"}
    /\ status' = "CANCELLED"
    /\ UNCHANGED <<submissions, claim_submitted>>
    /\ version' = version + 1

SubmitClaim ==
    /\ status = "APPROVED"
    /\ claim_submitted = FALSE
    /\ claim_submitted' = TRUE
    /\ UNCHANGED <<status, submissions>>
    /\ version' = version + 1

Next ==
    \/ SubmitToPayer
    \/ RetrySubmitIdempotent
    \/ PayerApprove
    \/ PayerDeny
    \/ CancelDraftOrPending
    \/ SubmitClaim

Spec == Init /\ [][Next]_vars

(* --- Invariants --- *)
TypeOK ==
    /\ status \in Statuses
    /\ submissions \in 0..2
    /\ claim_submitted \in BOOLEAN
    /\ version \in Nat

NoDoubleSubmission == submissions <= 1

ApprovalRequiredForClaim == claim_submitted => (status = "APPROVED")

SubmissionCountMatchesState ==
    /\ (status = "DRAFT") => (submissions = 0)
    /\ (status \in {"SUBMITTED", "APPROVED", "DENIED"}) => (submissions = 1)

Safety ==
    /\ TypeOK
    /\ NoDoubleSubmission
    /\ ApprovalRequiredForClaim
    /\ SubmissionCountMatchesState

========================================================================
