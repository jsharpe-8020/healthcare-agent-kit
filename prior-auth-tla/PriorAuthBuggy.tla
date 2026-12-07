------------------------ MODULE PriorAuthBuggy ------------------------
EXTENDS PriorAuth

(*
  Deliberately broken mutant spec (mutation testing for formal specs):
  A concurrent retry submits to the payer a second time without checking
  the idempotency guard. TLC / trace_checker MUST fail with a counterexample
  violating NoDoubleSubmission.
*)

BuggyRetrySubmit ==
    /\ status = "SUBMITTED"
    /\ submissions' = submissions + 1
    /\ UNCHANGED <<status, claim_submitted>>
    /\ version' = version + 1

BuggyNext == Next \/ BuggyRetrySubmit
BuggySpec == Init /\ [][BuggyNext]_vars
========================================================================
