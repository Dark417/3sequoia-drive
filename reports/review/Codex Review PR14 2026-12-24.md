# Codex Review PR14 2026-12-24

- PR: #14 `claude/p7-f1-pricing` (P7), head `b426391`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-24.txt`.
- Verdict: 1 P1 → label `needs-fixes`.
- Fixes (cloud, 2026-12-24 20:15): finding 1 fixed; label `needs-review` again.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | Background settle retry always restarts from the lowest `Reservation.id`. With payment timing out (3 s each), the first 10 rows use up the 30 s budget every round, so later one-way returns whose `MoveVehicle` would succeed keep their open-ended hold forever and the vehicle cannot be rented again. Rotate the scan start across rounds, or schedule fleet and payment retries separately. Java `Reservations` uses the same fixed order: fix both stacks the same way (AGENTS.md section 5, contract parity). | `2python/booking_service/pending.py:80-85` (and the Java `Reservations` equivalent) | fixed (Fix #14: finding 1): confirmed with red tests on both stacks (12 voids that time out ahead of 2 that work, rounds with time for about 4: the 2 were never settled); each round now begins after the reservation the last round began last and goes round to the lowest ids (`pending.Place`, `Pending.after` + `Reservations.pending(after)`) |
