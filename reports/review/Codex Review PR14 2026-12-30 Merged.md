# Codex Review PR14 2026-12-30 Merged

- PR: #14 `claude/p7-f1-pricing` (P7), merged as `83a3cc1` without a PC review (label `review-pending`).
- Range: `codex review --base e29fad5` (`83a3cc1^1`) on the merge commit, on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-30 Merged.txt`.
- Verdict: 0 P1, 1 P2.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | A reservation's payment history is cut off silently at 500 entries. The ledger reads the oldest 500 in ascending order and `Reservation.payments` calls `ListEntries` once, so after many date changes and re-authorizations the final `CAPTURE` or `VOID` may be missing and the last entry shown is still `AUTHORIZED`. `contracts/graphql/booking.graphqls:288-291` promises every entry, `contracts/proto/payment/v1/payment.proto:45-46` caps one reply at 500. Add paging to the RPC and read every page in booking, on both stacks (a contract change: the user's call). | `2python/payment_service/ledger.py:146-147` | needs the user (card PR14-R8-1, INBOX 2026-12-30 14:10) |
## Verification (cloud, 2026-12-30 15:00)

- 1: confirmed in the code, both stacks. `ledger.py:174` (`.order_by(LedgerEntry.id).limit(ENTRIES_AT_MOST)`, 500) and `Ledger.java:219` (`setMaxResults(ENTRIES_AT_MOST)`, 500); `ListEntriesRequest` has no `page_token`; booking calls `ListEntries` once (`schema.py`, `PaymentClient.java:103`). No rule limits date changes, and each change writes an `AUTHORIZE` and a `VOID` (two rows with an amount), so about 250 changes reach the cap. Not fixed: the fix needs an add-only field in `contracts/proto/payment/v1/payment.proto`, the user's call (card PR14-R8-1).
