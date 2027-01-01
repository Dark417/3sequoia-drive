# Codex Review PR15 2026-12-31 Round 6

- PR: #15 `claude/p9-f1-listings` (P9), head `27e5c9c`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR15 2026-12-31 Round 6.txt`.
- Verdict: 1 P1, 0 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | The round 5 fix checks `instantBook` too early. `_changeable` reads `instantBook=true`, then the host switches it to `false` (`update_host_vehicle` allows that on a vehicle with reservations) while the licence check runs; `change_reservation_dates` still calls `changes.replace_hold`, and the new dates stay `CONFIRMED` without the host's approval. Java `BookingFetchers` has the same order. On both stacks, check the current `instantBook` when fleet writes the replacement hold (as `createReservation` already does after its hold), answer `CANNOT_CHANGE` and keep the old hold. | `2python/booking_service/schema.py:497-498` (and `BookingFetchers.java` ~282/315) | fixed (dedca62): confirmed in the code and with a red test on both stacks (the offer says `instantBook=true` at the first read and `false` at the next: the dates changed). `replace_hold` / `Changes.replaceHold` now run a check once the new hold is written; `changeReservationDates` reads the offer again there: `CANNOT_CHANGE`, the new hold is released, the old hold and the old dates stay |