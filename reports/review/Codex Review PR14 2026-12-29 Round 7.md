# Codex Review PR14 2026-12-29 Round 7

- PR: #14 `claude/p7-f1-pricing` (P7), head `64bbdfb`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-29 Round 7.txt`.
- Verdict: 0 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | The hourly orphan clean-up starts from an empty `page` every round, on both stacks. When enough older authorizations are still in use by reservations, scanning them uses up the 60 s budget of each round, and orphan authorizations after them are never voided. Example: 500 per page and about 2 s per page (RPC + query) means the first ~15,000 in-use rows use up the budget. Keep the scan position across rounds, like `Place` in `pending.py`, and start from the beginning again after the end (AGENTS.md section 9, Runtime: work that grows with data size). | `2python/booking_service/orphans.py:58-61` (and `1java/booking-service/src/main/java/com/sequoiadrive/booking/Orphans.java:77`) | fixed: the position is kept across rounds (`orphans.Page`, `Orphans.voidPage`); red first: `test_the_next_round_goes_on_where_the_last_one_stopped`, `PaymentsTest.theNextRoundGoesOnWhereTheLastOneStopped` |