# Codex Review PR14 2026-12-29 Round 5

- PR: #14 `claude/p7-f1-pricing` (P7), head `e10a6a8`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-29 Round 5.txt`.
- Verdict: 0 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | A Capture without an authorization can reuse a key that an early Void already closed. `Void(K, R)` first writes only `K:void`; `_clashes` accepts that row as K's own derived row, and `capture` checks only the passed `authorization_key`, so a later `Capture(K, R)` with no authorization still writes `K:charge`. A retry of the original `Void` then fails with `ALREADY_EXISTS` (`_charged_under`), breaking the Void idempotency promise in `payment.proto`. Before the first Capture write, refuse an `idempotency_key` that a Void already closed; same in Java `Ledger.capture` for parity. | `2python/payment_service/ledger.py:99-102` (and `1java/payment-service/src/main/java/com/sequoiadrive/payment/Ledger.java`) | fixed (confirmed by red tests in `test_ledger.py` and `LedgerTest`) |