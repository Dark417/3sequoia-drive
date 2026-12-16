# Self Check P7 2026-12-16

> Reviewer: Claude Code cloud session (the same vendor as the author, so a self-check, not a review). Head 9ae8567 and the docs after it, base e29fad5.
> Read against P7 Plan sections 2, 3, 4 and 7: `booking` (hold, authorization, row, undo, pending, orphans, no-show), `fleet` (one-way holds), `payment` on both stacks, and the pages of `ui-web`.
> Not covered: the discount (P7-F2, written after this check). Not read line by line: `1java` configuration and the probes other than `crash_booking.py`.
> Result: 0 P1, 0 P2, 4 P3 (3 and 4 added in run 10).

| # | Sev | Finding | File | Status |
|---|---|---|---|---|
| 1 | P3 | `mark_no_shows` promises that everything it marked is released before it answers. When ReleaseHold failed, `asyncio.gather` passed the error on at once and the Void of the same reservation went on alone: Staff got the answer too early, and a stopping service could close its database under that call. No money was lost: `payment_pending` stayed set and the job tries again. `1java` waits for both (`Undo.atOnce`). | `2python/booking_service/no_show.py` | fixed; `test_a_no_show_waits_for_payment_also_when_fleet_fails`, red before |
| 2 | P3 | My trips, "Price and payment" open: new dates at the same price (the same number of days) get a new authorization and the old one is released, but the open list kept the old steps, because it was loaded again only when the status or the total changed. | `ui-web/src/TripsPage.tsx` | fixed: loaded again when the dates change; `tests/e2e/trip-details.spec.ts`, red before |
| 3 | P3 | Found in run 10, not new with the discount: cancelling a no-show round while `pending.settle` closes its database connection can wait for ever. `aiosqlite` 0.22.1 (with SQLAlchemy 2.1.10): the worker thread has ended, the cancelled `close()` queues another stop and waits for its answer. Seen twice in the unit test `test_a_release_cut_off_by_the_stop_is_an_error_line` (one hang in 40 runs alone; the whole test run hangs then). In the service it needs a stop that cuts off a round (after `STOP_SECONDS`): booking would not exit by itself; no data is lost, the pending flags stay. | `2python/booking_service/no_show.py` | open. Ways: do not cancel `settle`, it ends by itself within about 4 s (recommended, the stop takes that much longer), or wait for a fix in `aiosqlite` |
| 4 | P3 | `test_the_calls_of_one_booking_share_one_deadline` compared a float without tolerance: red once on Windows in CI (4.000000000000057 <= 4). | `2python/tests/unit/test_booking_schema.py` | fixed |
