# Codex Review PR14 2026-12-29 Round 4

- PR: #14 `claude/p7-f1-pricing` (P7), head `07f1a8c`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-29 Round 4.txt`.
- Verdict: 0 P1, 2 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | A caller key can collide with a derived key. `Authorize("K:void", A)` then `Authorize("K", B)` both succeed; `Void("K", B)` then writes `K:void`, which A already holds: the unique constraint fails, B's authorization can never be voided, and a retry does not recover. Check derived-key conflicts before accepting a key, and map an existing conflict in `Void` to a clear gRPC error. Same in Java `Ledger.java:133`. | `2python/payment_service/ledger.py:113-114` (and `1java/payment-service/src/main/java/com/sequoiadrive/payment/Ledger.java:133`) | open |
| 2 | P2 | A Capture retry check matches rows without checking key and kind. After a Capture with `K` and no authorization, only `K:charge` exists. A new Capture with request key `K:charge` (same reservation and amount) is taken as a successful retry, though its own CHARGE key would be `K:charge:charge`. Tell the original CAPTURE from the derived CHARGE by key; return the earlier answer only when row kind and position match, else `ALREADY_EXISTS`. | `2python/payment_service/ledger.py:78-82` (Java the same, for parity) | open |