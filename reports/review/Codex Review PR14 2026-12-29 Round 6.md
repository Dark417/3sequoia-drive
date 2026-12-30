# Codex Review PR14 2026-12-29 Round 6

- PR: #14 `claude/p7-f1-pricing` (P7), head `9a0859f`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-29 Round 6.txt`.
- Verdict: 0 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | A caller key can still collide with another Capture's derived CHARGE key. `Capture("K:charge", R, 100)` with no authorization writes only `K:charge:charge`; a later `Capture("K", R, 100)`, also with no authorization, passes the check and writes `K:charge`. A retry of the first request then reads both CHARGE rows, sees that `K:charge` is not the expected CAPTURE, and returns `ALREADY_EXISTS`, breaking the Capture idempotency promise in `payment.proto`. Before writing a derived key, also check that no caller already used it as its own key; same in Java `Ledger.capture` for parity. | `2python/payment_service/ledger.py:99-100` (and `1java/payment-service/src/main/java/com/sequoiadrive/payment/Ledger.java`) | fixed: confirmed by red tests on both stacks (`test_a_derived_key_is_never_a_key_a_caller_used`, `aDerivedKeyIsNeverAKeyACallerUsed`); before writing `<key>:charge` (Capture) or `<key>:void` (Void) the ledger refuses one a caller already used as its own key (a row, a Capture without an authorization, a Void) |
