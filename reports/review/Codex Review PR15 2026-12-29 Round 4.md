# Codex Review PR15 2026-12-29 Round 4

- PR: #15 `claude/p9-f1-listings` (P9), head `900969e`, base `origin/main` (the range includes the merged P7 branch).
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR15 2026-12-29 Round 4.txt`.
- Verdict: 0 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | `_host_changes` reads the clock before opening the session, so a request that waits for a connection or the SQLite write lock can still accept or decline a `PENDING` reservation after `expiresAt`, or cancel a `CONFIRMED` one after `pickupAt`; the status predicate does not stop it if the expiry job or pick-up has not run yet. Take the write lock first, then read the clock and use that time in the conditional update (check the Java side for the same order). | `2python/booking_service/schema.py:815-819` | fixed: confirmed by red tests on both stacks (`test_a_host_answer_that_waited_for_the_write_lock_reads_the_time_after_it`, `aHostAnswerThatWaitedForTheWriteLockReadsTheTimeAfterIt`; accept, decline, host cancel); the clock is read after the lock in `_host_changes` and `Reservations.hostChanges` |
