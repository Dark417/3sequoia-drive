# Codex Review PR15 2026-12-29

- PR: #15 `claude/p9-f1-listings` (P9), head `1c3f7e6`, base `origin/main`. First round.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR15 2026-12-29.txt`.
- Verdict: 1 P1 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | Race between reading the offer and creating the hold. If the host turns `instantBook` from true to false after `_vehicle_offer` returns and before `create_hold` writes, `update_host_vehicle` accepts the change, `create_hold` checks only `location_id`, and `_book` still uses the stale `offer.instant_book` to create a `CONFIRMED` reservation, skipping host approval. Check the offer version or `instantBook` in the same fleet transaction that writes the hold; refuse the stale offer and recheck the booking rules when it changed. Java (`1java`) likely needs the same check for parity. | `2python/booking_service/schema.py:597-603` | fixed (Fix #15: finding 1): confirmed with red tests on both stacks. For a host vehicle createReservation reads the offer again after CreateHold and books on that one: the host rules run again (TOO_LATE_TO_REQUEST releases the hold), and instantBook off gives a PENDING request. A host change from before the hold counts; one after it is too late for this booking. No contract change |
