# Codex Review PR14 2026-12-24

- PR: #14 `claude/p7-f1-pricing` (P7), head `b426391`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-24.txt`.
- Verdict: 1 P1 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | Background settle retry always restarts from the lowest `Reservation.id`. With payment timing out (3 s each), the first 10 rows use up the 30 s budget every round, so later one-way returns whose `MoveVehicle` would succeed keep their open-ended hold forever and the vehicle cannot be rented again. Rotate the scan start across rounds, or schedule fleet and payment retries separately. Java `Reservations` uses the same fixed order: fix both stacks the same way (AGENTS.md section 5, contract parity). | `2python/booking_service/pending.py:80-85` (and the Java `Reservations` equivalent) | open |
