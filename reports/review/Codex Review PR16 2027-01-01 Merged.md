# Codex Review PR16 2027-01-01 Merged

- PR: #16 `claude/p10-f1-reviews` (P10), merged to `main` as `3b2c0f9` without a PC review (`review-pending`).
- Reviewer: Codex CLI (`codex review --base aef0d4a`, the merge's first parent), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/codex-pr16-merged-20270101.txt` (git-ignored, on the PC only).
- Verdict: 0 P1, 1 P2, 1 P3. Findings go to the current lane (PR #17, `claude/p8-f1-postgres`).

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | Query a host's reservations per ledger page. `host_earnings` collects every page first and then puts all reservation ids into one `IN`; SQLite's default limit is 32,766 SQL parameters, so a host with 32,766 distinct reservations (plus `host_id`) makes the whole earnings query fail. Query per page of at most 500 rows as payment-service returns them, merge, then sort. (AGENTS.md section 9, Runtime: cost grows with data size.) | `2python/booking_service/schema.py:984` | fixed (confirmed: with 33,000 ids `2python` answered `too many SQL variables`; `1java` built the same single statement. Both stacks now read booking's rows once per ledger page of at most 500; tests `test_a_host_with_more_reservations_than_one_statement_takes_still_sees_the_earnings` and `theEarningsOfAHostAreReadPerLedgerPage`) |
| 2 | P3 | Do not show a hidden review as waiting for the other side. After an Admin hides a review, `myReview` still returns it with `public` false and `reviews` no longer lists it; even when both sides wrote or the 14 days are over, the author sees the "waiting for the other side" hint, though the review will never be public. Show that hint only inside the double-blind period while the other side has not written; otherwise a hint that promises nothing. | `ui-web/src/Reviews.tsx:104-106` | open |