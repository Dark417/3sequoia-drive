# Codex Review PR15 2026-12-29 Round 5

- PR: #15 `claude/p9-f1-listings` (P9), head `518f5bf`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR15 2026-12-29 Round 5.txt`.
- Verdict: 1 P1, 0 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | A date change skips host approval for a request-only listing. After a host accepts an `instantBook=false` request, the customer can move it with `changeReservationDates` to any other free time, even less than two hours ahead. `_changeable` only checks that the reservation is `CONFIRMED` and not started, and `replace_hold` keeps `CONFIRMED`, so the host never approves the new dates and `TOO_LATE_TO_REQUEST` is bypassed. On both stacks, either get the host's approval again for such a change, or until that flow exists make `quoteChange` and `changeReservationDates` both refuse it. | `2python/booking_service/schema.py:661-663` (and the Java counterpart) | fixed (2026-12-31, card PR15-R5-1 = A, the user): `quoteChange` and `changeReservationDates` answer `CANNOT_CHANGE` for a host booking whose vehicle is `instantBook=false` now, both stacks; red tests first (`test_a_booking_the_host_must_approve_cannot_move_to_dates_the_host_never_saw`, `aBookingTheHostMustApproveCannotMoveToDatesTheHostNeverSaw`) |