# Self Check P7 2026-12-16

> Reviewer: Claude Code cloud session (the same vendor as the author, so a self-check, not a review). Head 9ae8567 and the docs after it, base e29fad5.
> Read against P7 Plan sections 2, 3, 4 and 7: `booking` (hold, authorization, row, undo, pending, orphans, no-show), `fleet` (one-way holds), `payment` on both stacks, and the pages of `ui-web`.
> Not covered: the discount (P7-F2, not written). Not read line by line: `1java` configuration and the probes other than `crash_booking.py`.
> Result: 0 P1, 0 P2, 2 P3.

| # | Sev | Finding | File | Status |
|---|---|---|---|---|
| 1 | P3 | `mark_no_shows` promises that everything it marked is released before it answers. When ReleaseHold failed, `asyncio.gather` passed the error on at once and the Void of the same reservation went on alone: Staff got the answer too early, and a stopping service could close its database under that call. No money was lost: `payment_pending` stayed set and the job tries again. `1java` waits for both (`Undo.atOnce`). | `2python/booking_service/no_show.py` | fixed; `test_a_no_show_waits_for_payment_also_when_fleet_fails`, red before |
| 2 | P3 | My trips, "Price and payment" open: new dates at the same price (the same number of days) get a new authorization and the old one is released, but the open list kept the old steps, because it was loaded again only when the status or the total changed. | `ui-web/src/TripsPage.tsx` | fixed: loaded again when the dates change; `tests/e2e/trip-details.spec.ts`, red before |
