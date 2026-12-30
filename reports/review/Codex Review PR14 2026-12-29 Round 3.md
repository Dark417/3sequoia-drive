# Codex Review PR14 2026-12-29 Round 3

- PR: #14 `claude/p7-f1-pricing` (P7), head `e9d440e`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-29 Round 3.txt`.
- Verdict: 0 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | A Capture without an authorization (a reservation from before P7) writes only `K:charge` and never claims the request's own key `K`. After that Capture, `Authorize` with the same `K` for another reservation still succeeds, while `contracts/proto/payment/v1/payment.proto` (header, ALREADY_EXISTS) says a key used before with another reservation is refused. Record the original key in the same transaction, fix Java `Ledger.capture` the same way, and add a contract test that reuses a key across operations. | `2python/payment_service/ledger.py:86-88` (and `1java/payment-service/src/main/java/com/sequoiadrive/payment/Ledger.java`) | fixed (Fix #14: round 3 finding 1): confirmed with a red test on each stack; Authorize and Void now refuse a key whose `<key>:charge` row is there (ALREADY_EXISTS). No new row: the ledger layout stays as the contract says |
