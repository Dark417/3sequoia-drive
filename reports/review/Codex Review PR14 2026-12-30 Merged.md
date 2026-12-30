# Codex Review PR14 2026-12-30 Merged

- PR: #14 `claude/p7-f1-pricing` (P7), merged as `83a3cc1` without a PC review (label `review-pending`).
- Range: `codex review --base e29fad5` (`83a3cc1^1`) on the merge commit, on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-30 Merged.txt`.
- Verdict: 0 P1, 1 P2.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | A reservation's payment history is cut off silently at 500 entries. The ledger reads the oldest 500 in ascending order and `Reservation.payments` calls `ListEntries` once, so after many date changes and re-authorizations the final `CAPTURE` or `VOID` may be missing and the last entry shown is still `AUTHORIZED`. `contracts/graphql/booking.graphqls:288-291` promises every entry, `contracts/proto/payment/v1/payment.proto:45-46` caps one reply at 500. Add paging to the RPC and read every page in booking, on both stacks (a contract change: the user's call). | `2python/payment_service/ledger.py:146-147` | open |