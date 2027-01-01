# Work History

> What happened, one entry per session, newest on top. Where things stand now: `.agents/state/PROGRESS.md`.
>
> Entry format:
> ## YYYY-MM-DD · <tool> on <device> · <branch>
> - Done: <tasks and what they changed>
> - Decisions: <one line each, or "see docs/decisions.md">
> - Next: <next task>


## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 08:55 to 10:05) · claude/p8-f1-postgres
- Done: the two findings of the PC review of the merged PR #16 (inbox 2027-01-01 08:15), each confirmed with a red test first. Finding 1 (e08569b): `hostEarnings` put every reservation id of the host into one `IN` (with 33,000 ids `2python` answered `too many SQL variables`); both stacks now read booking's rows once per ledger page of at most 500 and sort at the end. Finding 2 (ca07c90): a review an Admin hid no longer says it waits for the other side (`reviewWaits` in `ui-web/src/format.ts`; the new text "Your review is not shown."). Report marked, inbox entry closed.
- Decisions: the wording and the rule of the second hint (row in `docs/decisions.md`; not yet seen by the user). No contract change.
- Next: nothing on this lane is free of a card: P8-F2-T3 and T4 wait for card P8-L3, P8-F1-T10 for card P8-L1 (both the user's).

## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 04:55 to 05:35) · claude/p8-f1-postgres
- Done: PR #16 (P10) merged into `main` at 3b2c0f9 without a PC review (`needs-review` for 90 minutes, CI green; labelled `review-pending`); `origin/main` merged into this lane, base of PR #17 changed to `main`. P8-F2-T1 (c8ac209: one `2python/Dockerfile`, `scripts/image_check.py`, CI job `images`, `GRPC_HOST`), P8-F2-T2 (13c82ee: `1java/Dockerfile` from the boot jars, `GRPC_HOST` in `LoopbackGrpcServer`). P8-F2-T3, graphql-gateway half (d68aff0, WIP). P8-F2-T4 built ahead as WIP (59d9e1f: `infra/local/images.compose.yaml`, `scripts/image_stack.py`, CI job `stack from images`; the smoke test passes on both stacks from images on Postgres and Redis). CI on 59d9e1f: 11 of 11 green.
- Decisions: see docs/decisions.md (one Dockerfile per stack, base images, `GRPC_HOST`, the supergraph composed at start, the stack as one compose project with a `local-cache` container). Card P8-L3 (static file server of `ui-web`) waits for the user: a new dependency.
- Next: after `P8-L3`: the `ui-web` image (rest of P8-F2-T3), its container in the stack (P8-F2-T4). After `P8-L1`: P8-F1-T10. Nothing else on this lane is free of a card.

## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 02:55) · claude/p8-f1-postgres
- Done: after Fix #16 round 3 on the P10 lane (entry below or above, same run): P8-F1-T8 (d56aab0: `1java` counts rate limits and login attempts in Redis with the shared Lua script, fails open), P8-F1-T9 (CI job `postgres + redis` for both stacks on service containers, green on PR #17), the base lane merged in (0d8b64a) because PR #17 conflicted with it and got no CI runs.
- Decisions: card P8-L2 = A by default (CI on Postgres runs `phase P3` until P8-L1 is answered); the Redis client of `1java` is built by hand in two copies (rows in `docs/decisions.md`).
- Next: P8-F2-T1 to T4 (images); P8-F1-T10 waits for card P8-L1 (user).

## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 01:55 to 03:45) · claude/p8-f1-postgres
- Done: P8-F1-T4 finished (2python: a catalogue change locks its vehicle or the rate's location first; `lock_timeout` 5 s; booking's jobs needed no change; the five probes 3 runs each green on Postgres). P8-F1-T5 (1java starts and answers on Postgres: `PostgresSwitch` by the JDBC URL, `SqlErrors` for what the two databases say in their own words). P8-F1-T6 (1java takes the same locks as 2python; the five probes 3 runs each green with `STACK=java DB=postgres`). The stale inbox entry for PR #15 (merged 06:04 UTC) is closed. No orchestrated subagents in this run: the session did the tasks itself.
- Decisions: see docs/decisions.md (lock wait 5 s; database by URL and untyped text parameters in 1java; the same locks in 1java).
- Next: P8-F1-T8 (1java `RedisCounterStore`), then T9 and P8-F2; PR #16 is `needs-fixes` (round 3) and comes first for a free session; card P8-L1 is the user's.

## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 00:09 to 01:47, second half) · claude/p8-f1-postgres
- Done: P8-F1-T3 (the four 2python services start and answer on Postgres; `BigId`; the seed sets the identity sequences); P8-F1-T7 (`RedisCounterStore`, one Lua script in `infra/redis/`, api-gateway and user-service count there); P8-F1-T4 as WIP (fleet holds, payment ledger and booking hand-overs queue their writers on Postgres; every concurrency test of P1, P5, P6, P7, P8, P9 green on Postgres). The first half is the entry below; its "Next" is overtaken.
- Decisions: see docs/decisions.md (row lock per vehicle, advisory lock per payment key, Redis clock and keys).
- Next: the rest of P8-F1-T4 (`catalogue.py`, booking jobs, lock-wait limit, the five probes on Postgres), then P8-F1-T5; card P8-L1 is the user's.

## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 00:09) · claude/p8-f1-postgres
- Done: P8-F0-T1 (planner: 15 tasks for P8-F1 and P8-F2, conventions in `docs/Tasks.md` 13.1, 12 locked tests in `tests/acceptance/P8`, the three constraint tests tried on a scratch Postgres 16); P8-F1-T1 (Flyway migrations for user, fleet, booking, payment; `scripts/migrate.py`; a column comparison with SQLite); P8-F1-T2 (`DB=postgres` in `dev.py`, `verify.py` and the probes; `infra/local/compose.yaml`). Inbox entries of 2027-01-01 00:10 and 2026-12-31 22:17 closed.
- Decisions: see docs/decisions.md (P8 conventions, `order_id` generated, partial constraint, column types, `dev.py` databases). Card P8-L1 waits for the user.
- Next: P8-F1-T3 (2python on Postgres), then T4 (concurrency, hard); PR #16 may be merged on green from 06:38 UTC by a session on its lane.
## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 02:55) · claude/p10-f1-reviews
- Done: Fix #16 round 3, both findings (the UI dropped fleet's data when booking could not answer the rating fields): 83a266e (`gql()` takes the fields a page can do without; `BrowsePage`), 5afa951 (`DetailPage`). Reproduced first with booking-service stopped; red tests first (unit and browser). Phase P10 green on both stacks; report marked, inbox entry closed, PR #16 labelled `needs-review`.
- Decisions: the optional fields are named by the page, per query (row in `docs/decisions.md`).
- Next: PC review of PR #16 round 4, then the merge by `AGENTS.md` section 8; then the P8 lane merges `origin/main` in and PR #17 gets the base `main`.

## 2027-01-01 · Claude Code cloud session (Linux container, scheduled continue, 00:55) · claude/p10-f1-reviews
- Done: Fix #16 round 2, both P2 findings (one review query per reservation per field): Python 377072f (`reviews.of_reservations`, loader `_reservation_reviews`), Java 0149c2f (`Reviews.ofReservations`, `ReviewsLoader`); a counting test first on each stack (16 queries, now 1). Phase P10 green on both stacks, parity 417 steps with 0 different; report marked, inbox entry closed, PR #16 labelled `needs-review`.
- Decisions: the loader's cache is dropped by `submitReview` and `hideReview` (row in `docs/decisions.md`).
- Next: PR #16: `reviewed`, or 60 minutes of `needs-review` with no review and CI green → merge, label `review-pending`; then the P8 lane merges `origin/main` in and PR #17 gets base `main`.

## 2026-12-31 · Claude Code cloud session (Linux container, scheduled continue, 22:55) · claude/p10-f1-reviews
- Done: merged `claude/p9-f1-listings` in (a8ea3cb: Fix #15 round 6 finding 1, done by this session on that lane); Fix #16 finding 1 (P2): the review form counts code points as the contract does (`reviewTextFits`), no native `maxLength`; phase P10 green on both stacks; PR #16 labelled `needs-review`.
- Decisions: the form checks before the call and shows the `INVALID_REVIEW` text; the API stays the judge.
- Next: merge PR #15, then PR #16 (reviewed, or 60 minutes without a review and green CI); cards N1 to N3 are the user's.

## 2026-12-31 · cloud session (scheduled continue, 21:04) · claude/p10-f1-reviews
- Done: P10-L1 (the return releases the fleet hold; a one-way hold after `MoveVehicle`; both stacks), so P10-F1-T1 to P10-F3-T2 pass and are ticked; `Fix #14: ListEntries pages` (card PR14-R8-1 = A: add-only paging in `payment.proto`, booking reads every page; report marked fixed); the P9 lane with its Fix #15 merged in; P10-F6-T1 (39 P10 steps in `parity.py`, ledger check with 1000 random amounts, phase P10 green on both stacks with the browser). P10: READY (self-check). PR #16 labelled `needs-review`. Proposal `docs/proposals/After P10 Plan.md` (cards N1 to N3; no code).
- Decisions: see docs/decisions.md (P10 returns, the how).
- Next: PC review of PR #15 (round 6) and PR #16; merge #15, then #16 (base to `main`), tag `p9-done` and `p10-done` (PC); the user answers cards N1 to N3.

## 2026-12-30 · cloud session (scheduled continue, 14:55) · claude/p10-f1-reviews
- Done: INBOX 14:10 (Codex review of merged PR #14): finding 1 (payment history capped at 500) confirmed on both stacks; marked `needs the user` in the report; card PR14-R8-1 written. No code changed: every remaining task is blocked on a card.
- Decisions: none (card PR14-R8-1 is the user's).
- Next: user answers P10-L1, P10-L2, PR14-R8-1, PR15-R5-1, PR14-R2-2; then P10-L1 in both stacks, F1 to F3 pass, Fix #14 paging, Fix #15 round 5, P10-F6-T1.

## 2026-12-30 · cloud session (scheduled continue, 11:55) · claude/p10-f1-reviews
- Done: java twins P10-F1-T2 (reviews), F2-T2 (Vehicle ratings, one GROUP BY via a DGS DataLoader, pages), F3-T2 (guest rating) written as WIP; P10 API tests on java now match python (16 of 22, the same 6 red on cards P10-L1, P10-L2). `STACK=java verify.py` green; java P9 API + browser and P10 browser green.
- Decisions: see docs/decisions.md (P10 reviews in 1java, P10 ratings in 1java).
- Next: user answers P10-L1, P10-L2, PR15-R5-1, PR14-R2-2; then P10-L1 in both stacks, F1 to F3 pass on both, P10-F6-T1 phase exit.

## 2026-12-30 · cloud session (scheduled continue, 09:55) · claude/p10-f1-reviews
- Done: P10-F4-T1 and F4-T2 (HOST_EARNING and PLATFORM_FEE written with the capture, ListHostEarnings, hostEarnings; both stacks), P10-F5-T1 and F5-T2 (ui-web reviews, ratings, earnings page); P10-F2-T1 and F3-T1 written (WIP, blocked on card P10-L1). Phase P9 green on both stacks with the new pages.
- Decisions: see docs/decisions.md (ratings loader, guest rating, ledger host_id, java placeholders until F1-T2 / F2-T2).
- Next: user answers P10-L1 (holds back F1 to F3), P10-L2, PR15-R5-1, PR14-R2-2; then P10-L1 work, F1-T1 / F2-T1 / F3-T1 pass, java twins, phase exit.

## 2026-12-30 · cloud session (scheduled continue, 08:55) · claude/p10-f1-reviews
- Done: P10-F0-T1 passes (java phase P9 green after warming Gradle); P10-F1-T1 2python reviews written (WIP), 7 F1 tests green, phase P9 still green on python.
- Decisions: see docs/decisions.md (P10 reviews in 2python); cards P10-L1 and P10-L2 in INBOX for the user.
- Next: user answers P10-L1, P10-L2, PR15-R5-1, PR14-R2-2; then P10-F1-T1 done, P10-F2-T1, P10-F1-T2.

## 2026-12-30 · cloud session (scheduled continue, 06:55) · claude/p10-f1-reviews
- Done: PR #14 (P7) merged on green after 60 min without a review (review-pending); P9 lane on main, PR #15 reopened and based on main; new lane claude/p10-f1-reviews (PR #16, stacked on P9): P10-F0-T1 contracts, 2python stubs, locked tests/acceptance/P10, testids, verify.py browser filter. Python phase P9 green; java phase P9 stopped at the known P3 burst flake.
- Decisions: see docs/decisions.md (P10 contract details, share base, ledger rows, verify.py filter).
- Next: java phase P9 rerun, then P10-F0-T1 passes; user answers PR15-R5-1, PR14-R2-2 and checks the P10 contract.
## 2026-12-31 · Claude Code cloud session (Linux container, scheduled continue, 22:55) · claude/p9-f1-listings
- Done: Fix #15 round 6 finding 1 (P1): `changeReservationDates` reads `instantBook` again once the replacement hold is written; `false` then answers `CANNOT_CHANGE`, releases the new hold and keeps the old one. Both stacks, red tests first (dedca62); phase P9 green on both stacks; PR #15 labelled `needs-review`.
- Decisions: the second read sits in `replace_hold` as an optional check after the hold (`docs/decisions.md`).
- Next: PR #15 review round 7 or merge after 60 minutes; merge this lane into `claude/p10-f1-reviews`, then `Fix #16` finding 1 there.

## 2026-12-31 · Claude Code cloud session (Linux container, scheduled continue, 21:05) · claude/p9-f1-listings
- Done: Fix #15 round 5 finding 1 (P1, card PR15-R5-1 = A): a host booking of an `instantBook=false` vehicle cannot change its dates (`CANNOT_CHANGE` from `quoteChange` and `changeReservationDates`), both stacks, red tests first; phase P9 green on both stacks; PR #15 labelled `needs-review`.
- Decisions: the check reads the vehicle's offer as it is now, only for rows with a host (`docs/decisions.md`).
- Next: review or the 60-minute merge of PR #15; the P10 lane (another session) merges this lane in.

## 2026-12-30 · cloud session (scheduled continue, 06:55) · claude/p9-f1-listings
- Done: merged claude/p7-f1-pricing (Fix #14 round 7) into the P9 lane, phase P9 green on both stacks; PR #15 round 5 P1 confirmed in the code, card PR15-R5-1 written in INBOX, report marked "needs the user".
- Decisions: none (the round 5 fix is the user's call).
- Next: user answers PR15-R5-1 and PR14-R2-2; PC review of PR #14.

## 2026-12-30 04:40 · cloud session (scheduled continue) · Fix #15 round 4
- Done: merged origin/claude/p7-f1-pricing (Fix #14 round 5) into the P9 lane; Fix #15 round 4 finding 1 (host answers read the clock after the write lock), both stacks, phase P9 green on both.
- Decisions: python takes the lock with an unchanged write of the row; java reads the clock inside the IMMEDIATE transaction (`docs/decisions.md`).
- Next: PC review of PR #14 and #15; then merge order #14, then #15 (base to main); P10 after the phase gate.

## 2026-12-30 · Claude Code cloud session (Linux container, scheduled continue, 00:55) · claude/p9-f1-listings
- Done: merged Fix #14 round 4 into this lane; Fix #15 round 2 findings 1 (P1, private pick-up point as a company drop-off) and 2 (P2, Admin updateVehicle on a host vehicle), both stacks, red tests first; phase P9 green on both stacks, parity.py OK
- Decisions: see docs/decisions.md (2026-12-30, host pick-up points; company fleet vs host vehicles)
- Next: PC review of PR #14 and PR #15; card PR14-R2-2 for the user; P10 after PR #14 merges

## 2026-12-30 · Claude Code cloud session (Linux container, scheduled continue, 23:50) · claude/p9-f1-listings
- Done: Fix #15 finding 1 (P1): a host booking reads the offer again after the hold, both stacks, red tests each; merged the P7 lane (Fix #14 round 3) in; phase P9 green on both stacks (java without the P3 burst test); PR #15 labelled needs-review.
- Decisions: the hold is the booking's moment; re-read instead of an offer version in the proto (docs/decisions.md).
- Next: PC review of PR #14 and #15; card PR14-R2-2.

## 2026-12-26 · Claude Code cloud session (Linux container, scheduled continue, 18:55 run) · claude/p9-f1-listings
- Done: P9-F7-T1 (WIP): 58 P9 steps in `scripts/probes/parity.py` (`host_steps`, expiresAt as a time placeholder, host and owner ids as user placeholders); both stacks answer alike (377 steps). Two steps first tested the wrong code (INVALID_OPTION, RENTAL_TOO_LONG) and were fixed so they hit NOT_FOR_HOST_VEHICLES and TOO_LATE_TO_REQUEST
- Decisions: the host steps use days near today, because the contract refuses days more than 366 days ahead (card P9-D1 is open)
- Next: answers to cards P9-D1, P9-D2, PR14-R2-1; every other task is blocked on them

## 2026-12-25 · Claude Code cloud session (Linux container, scheduled continue, 11:55 run) · claude/p9-f1-listings
- Done: P9-F2-T2 WIP: java blockDates / unblockDates like 2python (OWNER_BLOCK holds per day, DATES_BOOKED with extensions.dates, the contract's 366-day rule); fleet-service tests green, P9 api STACK=java 27/31 (red only on cards P9-D1 and P9-D2).
- Decisions: none new (same hold key and checks as 2python).
- Next: cards P9-D1, P9-D2, PR14-R2-1 (user); then the planner commits and ticks in Progress "Next".

## 2026-12-25 · Claude Code cloud session (Linux container, scheduled continue, 08:55 run) · claude/p9-f1-listings
- Done: WIP P9-F2-T1: python blockDates and unblockDates (OWNER_BLOCK holds, one key per vehicle and day, under BEGIN IMMEDIATE; DATES_BOOKED lists the booked days); P9 api 28 of 31
- Decisions: implement the contract as it stands (366 days ahead) until card P9-D1 is answered; found that START in the locked P9 tests is 10:00Z while two calendar tests count from midnight (added to card P9-D1)
- Next: wait for cards P9-D1, P9-D2, PR14-R2-1


## 2026-12-25 · Claude Code cloud session (Linux container, scheduled continue, 06:55 run) · claude/p7-f1-pricing, claude/p9-f1-listings
- Done: Fix #14 (6087191): two CI-only flaky unit tests named in PR #15 comments: `test_no_show.py` second markNoShows runs with the usual MARK_SECONDS; `BalancingTest` bad-URL test checks twice (cold JDK client vs the 1 s HEALTH_TIMEOUT). Merged the P7 lane into the P9 lane
- Decisions: none (tests only; production timeouts unchanged)
- Next: wait for cards P9-D1, P9-D2, PR14-R2-1 (all recommended A)

## 2026-12-25 · Claude Code cloud session (Linux container, scheduled continue, 00:55 run) · claude/p9-f1-listings
- Done: java P9 caught up with 2python: P9-F1-T2 listing (fleet host operations, H-<id> places, user displayName and phone over gRPC, booking host) as WIP, blocked on D1; P9-F3-T2 (class rates and class offers skip host vehicles, email private); P9-F5-T2 (host hands over, pickupAddress); P9-F4-T2 (PENDING requests, expiresAt, host rules, hostReservations); P9-F4-T4 (accept, decline, expiry job, host cancel) as WIP, blocked on D2. STACK=java P9 21 of 31 green (the rest = cards D1 and D2), acceptance P5 to P7 java green.
- Decisions: java listing before P9-F1-T1 is ticked (docs/decisions.md); FleetClient treats a company vehicle as instant-book even when fleet leaves the flag unset.
- Next: answers of P9-D1, P9-D2 and PR14-R2-1; then P9-F2-T1, P9-F2-T2, the ticks of F1-T1/T2 and F4-T3/T4, P9-F7-T1.

## 2026-12-25 · Claude Code cloud session (Linux container, scheduled continue, 23:55 run) · claude/p9-f1-listings
- Done: P9-F4-T1 (2python requests: PENDING with hold and authorization, expiresAt, OWN_VEHICLE, NOT_FOR_HOST_VEHICLES, TOO_LATE_TO_REQUEST, guest withdraws, hostReservations; orphans count PENDING as live); P9-F4-T3 code (accept, decline, host cancel, expiry in the every-minute job) as WIP, blocked; P9-F6-T1 (ui-web #/host) and P9-F6-T2 (owner filter, whose vehicle, waiting for the host, pick-up address). verify.py phase P7 green (with browser tests), the 4 P9 browser tests green.
- Decisions: P9-F4-T3 before java P9-F4-T2; the expiry shares the no-show job (docs/decisions.md). Card P9-D2 for the user: the locked accept-against-cancel test depends on how close the two requests arrive (red in 2 of 4 runs; both outcomes legal).
- Next: answers of P9-D1, P9-D2 and PR14-R2-1; then P9-F1-T1, P9-F2-T1, tick P9-F4-T3; java P9 from P9-F1-T2. Stopped: every remaining task is blocked or waits for a blocked one (java needs java listing, P9-F1-T2, which waits for P9-F1-T1).

## 2026-12-24 · Claude Code cloud session (Linux container, scheduled continue, 22:55 run) · claude/p9-f1-listings
- Done: P9-F1-T1 built in 2python (fleet host vehicles, user phone over gRPC and displayName, booking keeps the host), 6 of 7 listing tests green, committed as WIP and blocked; P9-F3-T1 (class rates and class offers skip host vehicles, User.email FORBIDDEN to others) and P9-F5-T1 (only the host hands over and takes back a host's vehicle; Reservation.pickupAddress) done, their tests green. verify.py phase P7 green (python) after each.
- Decisions: host places as their own `H-<id>` locations (docs/decisions.md); card P9-D1 for the user: the contract's 366-day limit contradicts the locked tests' 2041 days.
- Next: card P9-D1, then P9-F1-T1 and P9-F2-T1; else P9-F4-T1; java P9-F1-T2 after F1-T1.

## 2026-12-24 · Claude Code cloud session (Linux container, scheduled continue, 19:55 run) · claude/p7-f1-pricing, claude/p9-f1-listings
- Done: Fix #14 finding 1 (settle job rotates its start, both stacks, 0657f83); Fix #14 round 2 finding 2 (ui-web Reserve waits for a quote of the current choices, 5cf46cd); P9-F0-T1 written: contracts, 2python stubs, tests/acceptance/P9, testids (WIP 5f2366f, 6f4d823).
- Decisions: settle job order; four P9 contract rows (docs/decisions.md).
- Next: PR #14 round 2 finding 1 (another session's start mark 20:58); java phase P7 check for P9-F0-T1; then P9-F1-T1.
## 2026-12-29 · Claude Code cloud session (Linux container, scheduled continue, manual fire 23:36) · claude/p9-f1-listings
- Done: merged the P7 lane (Fix #14 finding 1). Cards P9-D1/D2 = A built: blockDates takes any day from today on, at most 366 days a call, both stacks; ticked P9-F1-T1/T2, P9-F2-T1/T2, P9-F4-T3/T4. P9-F7-T1: parity OK, accept_vs_decline probe green on both stacks. P9 READY (self-check); PR #15 needs-review.
- Decisions: the 366-day limit counts distinct days (docs/decisions.md).
- Next: PC review of PR #14 and #15; P10 after PR #14 merges (phase gate).
## 2026-12-30 · cloud session (scheduled continue, 06:52) · claude/p7-f1-pricing + claude/p9-f1-listings
- Done: Fix #14 round 7 finding 1 (the hourly authorization clean-up keeps its page across rounds), both stacks, red tests first, phase P7 green on both.
- Decisions: see docs/decisions.md (PR #14 round 7); PR #15 round 5 P1 confirmed in the code and carded (PR15-R5-1), not fixed: a product choice.
- Next: PC review of PR #14; user answers PR15-R5-1 and PR14-R2-2.

## 2026-12-30 05:20 · cloud session (scheduled continue) · claude/p7-f1-pricing
- Done: Fix #14 round 6 finding 1 (a derived ledger key is never one a caller used), both stacks, phase P7 green on both.
- Decisions: `_used` / `used` also guards the `:void` twin of the reported `:charge` case (`docs/decisions.md`).
- Next: merge this lane into claude/p9-f1-listings; PC review of PR #14 and #15.

## 2026-12-30 · Claude Code cloud session (Linux container, scheduled continue, 02:55) · claude/p7-f1-pricing + claude/p9-f1-listings
- Done: Fix #14 round 5 finding 1 (P2: a Capture without an authorization reused a key an early Void closed), both stacks, red tests first, phase P7 green on both stacks (7947ec1); PR #14 labelled needs-review. Fix #15 round 3 findings 1 and 2 (P2, Trips page: a cancelled host trip kept the private address; no Cancel for PENDING), red e2e tests first, phase P9 green (python) (15f982c, 900969e); PR #15 labelled needs-review. Then another session took the P9 lane (Fix #15 round 4, in progress): its merge of this lane made mine redundant, so mine was dropped unpushed
- Decisions: see docs/decisions.md (2026-12-30, PR #14 round 5 and PR #15 round 3)
- Next: PC review of PR #14; card PR14-R2-2 for the user; P10 after PR #14 merges

## 2026-12-30 · Claude Code cloud session (Linux container, scheduled continue, 00:55) · claude/p7-f1-pricing
- Done: Fix #14 round 4 findings 1 and 2 (P2, derived ledger keys `<key>:void` / `<key>:charge` could be taken by a caller key), both stacks, red tests first; P7 phase check green on both stacks. parity.py not run (Maven 429 kept Java from building for the first 40 minutes)
- Decisions: see docs/decisions.md (2026-12-30, payment ledger, derived keys)
- Next: PC review of PR #14; card PR14-R2-2 for the user; P10 after PR #14 merges

## 2026-12-30 · Claude Code cloud session (Linux container, scheduled continue, 23:50) · claude/p7-f1-pricing
- Done: Fix #14 round 3 finding 1 (P2): a charge-only Capture now claims its key; Authorize and Void with it are ALREADY_EXISTS, both stacks, red test each; phase P7 API green on both stacks (java without the known P3 burst test); PR #14 labelled needs-review. P9 lane left alone (another session, in progress).
- Decisions: claim the key through the existing `<key>:charge` row, no new row (docs/decisions.md).
- Next: PC review of PR #14; card PR14-R2-2.

## 2026-12-29 · Claude Code cloud session (Linux container, scheduled continue, 22:42) · claude/p7-f1-pricing
- Done: Fix #14 round 2 finding 1 after PR14-R2-1 = A: an early one-way pick-up waits for every CONFIRMED booking of the vehicle before it, on both stacks, with a red test each; contract header line; report marked; PR #14 labelled needs-review. P9 lane left alone (another session).
- Decisions: the check is in booking (the hand-over UPDATE), not in fleet: fleet keeps the holds of returned reservations, and a hold from now refused a locked P7 test. Maintenance is unchecked: card PR14-R2-2.
- Next: PC review of PR #14; card PR14-R2-2.

## 2026-12-24 · Claude Code cloud session (Linux container, scheduled continue, 20:55) · claude/p7-f1-pricing
- Done: Codex PR #14 round 2: finding 1 (P1, an early one-way pick-up strands another booking) confirmed on both stacks and turned into card PR14-R2-1. Finding 2 fixed here too, with a red e2e test and verify.py plus phase P7 green, but a parallel session pushed the same fix first (5cf46cd); this copy was dropped.
- Decisions: finding 1 changes the contract (pickUp gets a refusal it does not have): card PR14-R2-1 for the user.
- Done (claude/p9-f1-listings): merged the P7 lane in; warmed Gradle through Maven Central 429s; `STACK=java verify.py phase P7` green on the 3rd try (the P3 burst test is CPU-bound; every other step green in each run), so P9-F0-T1 ticked (task board 120/147).
- Next: card PR14-R2-1 once answered; P9-F1-T1 (2python listing) on claude/p9-f1-listings.

## 2026-12-24 · Claude Code cloud session (Linux container, scheduled continue, evening) · claude/p7-f1-pricing
- Done: Codex PR #14 finding 1 (P1) confirmed with red tests on both stacks and fixed (Fix #14: finding 1): the pending job's rounds rotate their start, so reservations behind calls that keep timing out are settled too. verify.py green on both stacks; PR #14 needs-review again.
- Decisions: settle job order, in docs/decisions.md.
- Next: merge PR #14 (reviewed, or 60 minutes without a review), then P9-F0-T1 on claude/p9-f1-listings.

## 2026-12-24 · Claude Code cloud session (Linux container, scheduled continue) · claude/p7-f1-pricing
- Done: card PR13-4 = A on both stacks (Fix #13: finding 4, dbc9302: a retried CreateClassHold answers its first rate and fee, two new nullable columns); P7-F2-T1, P7-F2-T2 and P7-F7-T1 ticked after verify.py phase P7 on both stacks, parity.py and the crash probe on both stacks. P7 is complete; PR #14 labelled needs-review.
- Decisions: PR13-4 = A (user), in docs/decisions.md.
- Also: opened the stacked lane claude/p9-f1-listings, draft PR #15 (base claude/p7-f1-pricing); P9-F0-T1 not started (run limit).
- Next: merge PR #14 (reviewed, or 60 minutes without a review), then P9-F0-T1.

## 2026-12-16 · Claude Code cloud session (Linux container, scheduled continue, run 12) · claude/p7-f1-pricing
- Done: the Codex findings on the merged PR #13 (round 2): 1, 2, 3 confirmed as fixed by P7; 5 (class offers follow the filters) and 6 (the change probe can fail) fixed with red tests first; 4 reproduced. Phase P7 on both stacks green but for the known 30-day case.
- Decisions: with a seats or transmission filter no class is offered (docs/decisions.md). Finding 4 needs a new column: card PR13-4, open.
- Blocked: P7-F2-T1, P7-F2-T2, P7-F7-T1, so P9 and P10: the number in the locked P1 test; not edited, because auto mode had refused it.
- Next: that number, phase P7 on both stacks, tick the three tasks, label PR #14 `needs-review`, then P9.

## 2026-12-16 · Claude Code cloud session (Linux container, scheduled continue, run 11) · claude/p7-f1-pricing
- Done: self-check finding 3: booking-service (2python) could hang when it stops; cause found, reproduced and fixed with tests that were red before. No finding of the self-check is open now.
- Decisions: a stop cancels no job (docs/decisions.md).
- Blocked: P7-F2-T1, P7-F2-T2, P7-F7-T1, so P9 and P10: the number in the locked P1 test; not edited, because auto mode had refused it.
- Next: that number, phase P7 on both stacks, tick the three tasks, label PR #14 `needs-review`, then P9.

## 2026-12-16 · Claude Code cloud session (Linux container, scheduled continue, run 10) · claude/p7-f1-pricing
- Done: the weekly and monthly discount on both stacks with shared vectors (P7-F2 code), the vector generator repaired, a float comparison in a unit test fixed; unit, e2e and acceptance P0 to P7 on both stacks, parity. A rare hang when a no-show round is cancelled: finding 3 of the self-check, open.
- Decisions: write the discount before the locked P1 test is changed: that one test is red meanwhile, and one number turns everything green.
- Blocked: P7-F2-T1, P7-F2-T2, P7-F7-T1, so P9 and P10: the number in the locked P1 test; not edited, because auto mode had refused it.
- Next: that number, phase P7 on both stacks, tick the three tasks, label PR #14 `needs-review`, then P9.

## 2026-12-16 · Claude Code cloud session (Linux container, scheduled continue, run 9) · claude/p7-f1-pricing
- Done: self-check of the finished P7 code on both stacks and in ui-web, 2 P3 found and fixed with a red test first (cef2950, 21e896e); full checks on both stacks; measured why the P3 burst test is red in the cloud (about 60 requests/s, the limit is 100).
- Decisions: none.
- Blocked: P7-F2 (and with it P7-F7, P9, P10): the one number in the locked P1 test (card P7-C1) is not changed yet; this session did not try the edit again, because auto mode had refused it.
- Next: that number, P7-F2-T1, P7-F2-T2, phase P7 on both stacks, P7-F7-T1, label PR #14 `needs-review`.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue, run 8) · claude/p7-f1-pricing
- Done: merged PR #13 by the user's rule (label 87 minutes old, no review, CI green), label `review-pending`. P7 on both stacks and in ui-web except the discount: line items, airport fee, options, one-way rentals, payments along the reservation, the two jobs, `PRICE_CHANGED`, the pages; parity steps and a crash probe. Found and fixed: under load sqlite-jdbc broke pooled connections of every Java service (`common/SqliteDriver`).
- Decisions: see docs/decisions.md (SQLite transactions, time limits, pending work, no card on old reservations).
- Blocked: P7-F2 (and with it P7-F7, P9, P10): the session was refused the edit of the locked P1 test that card P7-C1 = A needs.
- Next: that one number, P7-F2-T1, P7-F2-T2, phase P7 on both stacks, P7-F7-T1, label PR #14 `needs-review`.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue, run 7) · claude/p6-f1-fleet
- Done: the PC reviews of PR #13 and of PR #12 (round 5). Fixed, each with a test: an old maintenance id never ends a new maintenance; deadlines of a date change start at the request and the pick-up time is checked again under the write lock; a time the customer did not edit stays the same instant; the COMMIT is inside the booking deadline; a refused COMMIT is rolled back (its pooled connection kept the transaction, the next user wrote it); Java fleet writes no hold for a caller that gave up; the parity probe needs a real no-show.
- Decisions: agent: see docs/decisions.md (SQLite commit, maintenance id). For the user: cards P6-C1 and P7-C1 in docs/Tasks.md 8.4.
- Not by the rules: while waiting for the review this session drafted P7 code in a scratch clone, although docs/Tasks.md 10 says no P7 code before the P6 merge. Nothing of it is on GitHub; it went to the user as a git bundle and needs its own review before use.
- Later in the run (inbox 19:50): cards P6-C1 and P7-C1 = A; the user allows stacking, so lane `claude/p7-f1-pricing` starts on top of P6 with the parts of the draft that stand alone (contracts, P7 tests, payment-service skeleton and ledger), as WIP.
- Next: PC review and merge of PR #13, tag p6-done; finish P7-F0-T1 on `claude/p7-f1-pricing`.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue, run 6) · claude/p6-f1-fleet
- Done: merged PR #12 by the user's rule (label 65 minutes old, no review, CI green), label `review-pending`. All of P6 on both stacks: contracts and locked tests, Admin vehicles, locations, class rates, maintenance, search sort and filters, date changes, booking by class with a swap at pick-up, the hourly clean-up of orphan holds, `#/admin` and the customer pages, parity steps, two probes. From the inbox of 17:15: `VEHICLE_NOT_RETURNED`, the locked tests no longer collide on random dates, and the tasks of P7, P9 and P10. Self-check by a separate agent: no S1, its two confirmed findings fixed.
- Decisions: user (via defaults, inbox 17:15): P7, P9 and P10 approved, P8 not; two P5 cards A. Agent: a random hold key per attempt, the confirmation code on the hold, 8 s limit for changes (docs/decisions.md).
- Next: PC review of PR #13 (and of PR #12), merge, tag p6-done, then P7-F0-T1 on `claude/p7-f1-pricing`.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue, run 5) · claude/p5-f1-roles
- Done: PC reviews of 12:26, 13:26 and 14:26 of PR #12. Fixed, each with a test: one deadline for the calls of `createReservation`; `markNoShows` bounded from the wait for a connection to the last release, with an index; the counter page survives a display service that is down and drops the old result on a new search; Java `updateProfile` answers what it wrote; `verify.py` fixes the grace period; no reservation is committed after 9 s; Java checks the staff search email first; test stacks promote Staff whatever `APP_ENV` says; the pick-up probe uses two accounts. The user's review and merge rule is in AGENTS.md. `verify.py phase P5` green on both stacks, parity 148 steps with 0 differences.
- Decisions: user: who merges (AGENTS.md section 8). Agent: the limits above (docs/decisions.md). Card for the user: a vehicle whose previous rental is not returned.
- Next: review round 5 on the PC, merge of PR #12, tag p5-done, P6-F0-T1 on a new lane.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue, run 4) · claude/p5-f1-roles
- Done: the rest of review finding 5: a lone surrogate in a `confirmationCode` or `vehicleId` is an unknown one on 2python, and the not-found messages are the same text as 1java (found by 7 new parity steps). `verify.py phase P5` green on both stacks, parity 148 steps with 0 differences. Proposals for P7, P8, P9 and P10 (no code, no tasks).
- Decisions: none. The inbox rule "a cloud session merges by itself" was not followed and not written into AGENTS.md: it contradicts the scheduled task; card in the inbox.
- Next: user: merge rule, PC review and merge of PR #12, finding 4 card, P7 to P10 cards. Then P6-F0-T1 on a new lane from main.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue, run 3) · claude/p5-f1-roles
- Done: Codex review round 1 of PR #12: findings 1, 2, 3 and 5 fixed, each with a test that was red before; finding 4 is a decision card (locked test). P5-F1-T2 (`enum Role`, `User.role`) on both stacks. P6: 9 decision rows, 25 tasks, no code. `verify.py phase P5` green on both stacks, parity 141 steps with 0 differences, concurrent pick-up 50 of 50 on both.
- Decisions: user, through the inbox: P6 plan as proposed (D1 to D8 all A), P5-F1-T2 = A. Agent: `markNoShows` is bounded without a batch RPC.
- Next: user: finding 4 card, PC review and merge of PR #12. Then P6-F0-T1 on a new lane from main.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue, run 2) · claude/p5-f1-roles
- Done: no approved task was left, so the full check (`verify.py phase P5`, green on python and java, burst test included) and the proposal `docs/proposals/P6 Plan.md` (8 features, 8 decision cards). The first Java run stopped on a Maven Central 429 while downloading; the rerun was green. No code changed.
- Decisions: none; P6 cards D1 to D8 wait for the user.
- Next: user: P6 Plan cards, card P5-F1-T2, PC review and merge of PR #12.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue) · claude/p5-f1-roles
- Done: inbox item 4 (Java edge reused connections Node had just closed: 502 for a bystander; now dropped after 4 s idle). P5 on both stacks: P5-F1-T1, F2-T1 to T4, F3-T1 and T2, F4-T1 and T2, F5-T1 and T2, F6-T1 and T2, F7-T1 (profile, roles, licence check, pick-up, return, late fee, no-show, account and counter pages). `verify.py phase P5` green on both, parity 139 steps with 0 differences, concurrent pick-up 50 of 50 on both. Self-check: READY (self-check), no S1 or S2, its 4 S3 findings fixed.
- Decisions: see docs/decisions.md (2026-12-15, five agent or planner rows).
- Next: user: card P5-F1-T2, PC review of this lane and PR #2 round 6. No approved task is left.

## 2026-12-15 · Claude Code cloud session (Linux container, scheduled continue) · phase/P3
- Done: Codex review round 5 for PR #2, all 5 fixed: parity probe fails on steps that were not run; SQLite url parsing (memory only from the URI query, drive letters only on Windows); Argon2 limit test with a real hash, sees both calls queue; monotonic clock in the rate limit probe. Two probe mistakes found while running them, also fixed: `createdAt` numbered per reservation (false parity difference), burst clock stopped before waiting for the bystander. Python phase P3 green; Java green except the burst test (client CPU-bound here, measured).
- Decisions: P5 licence card A by the user (docs/decisions.md, 2026-12-15).
- Next: user: PC review round 6, one Java phase P3 run on the PC, merge PR #2. Then P5-F1-T1 on a new lane from main.

## 2026-12-14 · Claude Code on PC (x-voyager, Windows 11) · phase/P3
- Done: the PC verify run PR #2 needed. `STACK=java UI_PORT=5174 python scripts/verify.py phase P3` → VERIFY OK (burst test included). Two Windows-only failures fixed on the way, both "Fix #2": `ConcurrencyTest` caps HTTP requests in flight at 64 (400 simultaneous connects overflowed the accept backlog, Windows refuses where Linux queues); `.gitattributes` pins `contracts/** text eol=lf` (CRLF checkout put `\r` in the served DateTime description).
- Decisions: Jarvis Decide `261214-2238-p3-verify-port-8080` → A: the agent stopped `onboarding-desk` on port 8080 and did not restart it.
- Next: PC review round 4 and merge of PR #2; then P5-F1-T1 on a new lane.

## 2026-12-14 · Claude Code cloud session (Linux container, scheduled continue) · phase/P3
- Done: Codex review round 3 for PR #2, all 9 fixed: Java counter client admission + failure snapshot in one step (both copies); Argon2 hash/verify share one limit of half the heap; `_entities` integer id; SQLite `file:` URIs in all three DataSourceConfigs (`common` `SqliteFiles`); parity probe (opaque tokens + login-token step, refuses SEQUOIA_REUSE, steps without a token not run); rate-limit probe (id from register, judged by send time, latency on its own). Inbox item 2 (origin check) was already in 13499cb. P5 tasks written from the approved plan (Tasks.md section 7, 14 tasks in tasks.json, board 56/70).
- Decisions: see docs/decisions.md (2026-12-14, review round 3 agent row; P5 cards q0, D1 to D7).
- Next: user: PC review round 4 and merge of PR #2; licence-on-file card. Then P5-F1-T1 on a new lane from main.

## 2026-12-14 · Claude Code cloud session (user reply) · phase/P3
- Done: user chose card A for the P3 origin finding: planner commit adds the origin check to `tests/acceptance/P3/edge.acceptance.spec.ts`; review report marked fixed; python `verify.py phase P3` green.
- Decisions: see docs/decisions.md (2026-12-14, P3 acceptance, card A).
- Next: user: P5 plan approval, PR #2 PC review and merge.

## 2026-12-14 · Claude Code cloud session (Linux container, scheduled continue) · phase/P3 (P4 run 4)
- Done: inbox 01:08 (user's card P4-F4-T6 answer A): `TokenCheck` (PyJWT pre-check on raw JSON + jjwt `Jwts.SIG.HS256` signature) in common and api-gateway; gateway verifier and `Tokens.verify` use it; 136/136 edge token vectors on both.
- Decisions: see docs/decisions.md (2026-12-14, Java tokens, card A).
- Next: user: P3 origin finding, P5 plan approval, PR #2 review; one PC run of `STACK=java verify.py phase P3` (burst test is CPU-bound in a 2-CPU container).

## 2026-12-14 · Claude Code cloud session (Linux container, scheduled continue) · phase/P3 (P4 run 3)
- Done: Codex review round 2 of PR #2: 7 findings fixed (temp SQLite in verify, stale counter success, Java health probe deadline, HS256-only user tokens, locale-proof DateTime, XFF probe per STACK, rate-limit probe bystander), 1 marked needs user (locked test). P4: `P4-F3-T2` Java user-service, `P4-F2-T4` (phase P1 green 3 times), `P4-F3-T3` booking per signed-in customer, `P4-F4-T5` edge counts in local-cache, `P4-F5-T1` parity probe (77 steps, 0 differences), `P4-F5-T2` phase exit with a self-check evaluator (findings 3, 4, 6 fixed). Both stacks: `verify.py phase P3` green. P5 proposal written.
- Decisions: see `docs/decisions.md` (headers from DGS request data; Tokens and Bearer in common; local-cache client in common plus a gateway copy; store default local_cache; InvalidDatesErrors). `P4-F4-T6` blocked: jjwt differs from PyJWT on about 25 of 137 token vectors, also in common's Tokens; card in Progress.
- Next: the user: card P4-F4-T6, the P3 origin finding, approve the P5 proposal, PC review and merge of PR #2.


## 2026-12-13 · Claude Code cloud session (Linux container) · phase/P3 (P4 run 1)
- Done: P4 Java, 13 of 19 tasks, one commit each, every check re-run by the orchestrator: `P4-F1-T1` wrapper and toolchain, `P4-F1-T2` Gradle skeleton and `STACK=java` in `dev.py` / `verify.py`, `P4-F5-T3` CI (4 jobs green on `fd6c839`), `P4-F1-T3` proto codegen, DGS on the contracts, common DateTime / ids / errors with vectors, `P4-F1-T4` fleet-service (`phase P0` green under `STACK=java`), `P4-F2-T1` fleet gRPC holds on SQLite IMMEDIATE, `P4-F2-T2` booking core with 607 quote vectors, `P4-F2-T3` booking GraphQL and fleet client, `P4-F4-T1` local-cache, `P4-F4-T2` gateway core, `P4-F4-T3` router, balancer, health checks, `P4-F4-T4` rate-limit core, `P4-F3-T1` Argon2id and tokens, both directions against Python. Task board 49/55. Stopped at the 2-hour run limit.
- Decisions: see `docs/decisions.md`. `P4-F2-T4` moved behind `P4-F3-T2` (the P1 fixtures register a customer); under `STACK=java` only `tests/e2e` is off until `P4-F4-T5`.
- Next: `P4-F3-T2`, then `P4-F2-T4`, `P4-F3-T3`, `P4-F4-T5`, `P4-F5-T1`, `P4-F5-T2`.


## 2026-12-13 · Claude chat (planning session, cloud container) · phase/P3 (second entry)
- Done: P4 plan version 2 (18 tasks) from the research review: preflight first, contracts and common code before services, SQLite IMMEDIATE write path, cross-stack hash and token vectors, gateway split in four, parity probe, test guard in every task.
- Decisions: none taken; D0 (Spring Boot line), D2 (two dependencies), D3 (CI) added for the user next to D1.
- Next: `P4-F1-T1`.


## 2026-12-13 · Claude chat (planning session, cloud container) · phase/P3
- Done: planned P4 Java as 5 features and 11 tasks (`docs/Tasks.md` section 6, `.agents/state/tasks.json`); added the inbox (`.agents/state/INBOX.md`, rule in `.agents/rules/session-start.md`) and the "what to work on" order; fixed `scripts/session-start.sh` under dash, added the behind-origin hint and the inbox print.
- Decisions: task IDs are three-level from P4 (`P4-F1-T1`); P4 runs on the P3 lane while PR #2 waits for review; D1 (Java hash and JWT libraries) is the user's, see `docs/Tasks.md` 6.2.
- Next: `P4-F1-T1`.


## 2026-12-13 · Claude Code cloud session (Linux container) · phase/P3
- Done: worked the 8 findings of `reports/review/Codex Review P3.md` (PR #2), one commit each, all confirmed and fixed. P1: login counter key is a hash, so a 254-character email fits `local-cache` keys; `api-gateway` starts with `--no-proxy-headers`, checked by `probes/xff_spoof.py` in `verify.py phase P3`. P2: sweep threshold fixed per sweep; counter calls queue in the store, re-check the cool-down, one probe after it; non-ASCII header values not forwarded; failover check refuses a reused replica B; unreadable policy file retried; failover recovery counts only an in-time 200. `verify.py phase P3` `VERIFY OK` at `89e577a` (400 unit, 30 UI unit, 48 + 11 e2e, P0 16 + 6, P1 31 + 11, P2 56 + 10, P3 27 + 2). PR #2 label set to `needs-review`.
- Decisions: see docs/decisions.md (login key hash; store queue of 10; non-ASCII headers dropped, not a 400).
- Next: on the PC, `review-code` PR #2 again (or `@codex review`), merge, tag `p3-done`; then P4.

## 2026-12-11 · Claude chat on PC · phase/P3

- Done: pushed local `main` (P0 to P2) and `phase/P3`; opened PR #2 (needs-review). Handoff format from the base template: Progress is a stack of state snapshots, decisions moved to `docs/decisions.md` (9 rows), chat log committed, AGENTS.md section 8 (trunk-based sessions) added, `scripts/session-start.sh` and the push-check hook added.
- Decisions: see `docs/decisions.md` (2026-12-11 row).
- Next: review and merge PR #2, then P4.

## 2026-12-11 (P3 edge built, playtest and evaluation passed, READY for the user)

- Built P3-1 to P3-6 on `phase/P3`: rate limit core and `local-cache` (9089), `api-gateway` (9080: route matcher, round-robin balancer over two `graphql-gateway` replicas, edge token check, 429), login limit of 10 per email per 60 s, UI behind the edge, failover step in `verify.py phase P3`, probes `rate_limit.py` and `latency.py`.
- Playtest round 1 FAIL (S2: a dead `local-cache` made every request 1 s slower), fixed by P3-7 (5 s cool-down) with four S3 fixed by P3-8. Playtest round 2 PASS at `85268a5`.
- Evaluator round 1 FAIL (S2 E1: one user on 300 connections beat the limit and caused 503 for others; cause was one shared `httpx` pool), fixed by P3-9 (three pools; a pool wait is not a cache failure; `tests/e2e/test_many_connections.py`). Evaluator round 2 PASS at `d97d0cf`: `verify.py phase P3` `VERIFY OK` (387 unit, 30 UI unit, 48 + 11 e2e, P0 16 + 6, P1 31 + 11, P2 56 + 10, P3 27 + 2).
- Open S3 and the user's decisions (fail open, idempotent booking, anonymous bucket, `/healthz`) are in `PROGRESS.md`; reports in `reports/eval/P3.md` and `reports/playtest/261211-0209/`.
- Not pushed, not merged. Next: the user's 10 minutes with the `READY` block, retro confirmation (three proposals in `PROGRESS.md`), merge `phase/P3` into `main`, plan P4 (`1java`).

## 2026-12-10 (P1 closed and merged locally, P2 accounts built, playtest and evaluation passed)

- P1: fixed the S3 left after eval round 2 (P1-12, P1-13); `dev.py` refuses a port that already answers; three retro rules written; merged `phase/P1` into local `main` (no push).
- User decisions through Jarvis Decide: `argon2-cffi` + `PyJWT` for P2; merge locally and start P2; rental days stay real hours across clock changes.
- P2 design (`docs/Design Doc.md` 4.8), contract `user.graphqls`, acceptance tests `tests/acceptance/P2/`; built P2-1 to P2-6 on `phase/P2`: `sequoia_common/auth.py`, `user-service` (9082), gateway header forwarding, UI login and register, booking scoped to the signed-in customer, probes with accounts (I6, I7, `cross_account.py`).
- Playtest round 1 FAIL (S2: Log out off-screen at 375 px), fixed by P2-7 and P2-8 with six S3. Playtest round 2 PASS; evaluator round 1 PASS at `41ebf87` (`verify.py phase P2` `VERIFY OK`: 263 unit, 27 UI unit, 44 + 6 e2e, P0 16 + 6, P1 31 + 11, P2 56 + 10).
- Port 5173 was held by another project's Vite; `UI_PORT` added, runs used 5174.
- Next: fix the nine S3 from the evaluator; the user's 10 minutes with P1 and P2 (`READY` in `PROGRESS.md`); then merge `phase/P2` and plan P3 (api-gateway).

## 2026-12-10 (P1 booking built, playtest and evaluation passed, READY for the user)

- Built P1-1 to P1-7 on `phase/P1` with implementer subagents: hold table with `BEGIN IMMEDIATE`, fleet gRPC, `booking-service`, Hive Gateway, detail and trips pages, probes `invariants.py` and `double_booking.py`.
- Playtest round 1 FAIL (S2: times shown in UTC), fixed by P1-8 and P1-9. Evaluator round 1: P0 PASS, P1 FAIL (S2: blank detail page on a damaged link; S2: no location on trip rows), fixed by P1-10 and P1-11 after the planner extended the acceptance tests.
- Playtest round 2 PASS, evaluator round 2 PASS at `b8bc5c2`: `verify.py phase P1` `VERIFY OK` (135 unit, 15 UI unit, 33 + 2 e2e, P0 16 + 6, P1 31 + 11); 60 identical requests gave 1 booking.
- Open S3 (N1 to N3, four from eval round 2) and the daylight-saving question are in `PROGRESS.md`.
- Next: the user's 10 minutes with the `READY` block in `PROGRESS.md`; then retro, merge `phase/P1` into `main`, plan P2 (accounts).

## 2026-12-10 (P0 verified on Windows, project update from base, P1 designed and planned)

- Merged the cloud branch into `main`; brought the project up to date with `0base` (Round Summary rule, `update-base-project` skill).
- Ran `verify.py phase P0` on Windows for the first time: fixed `scripts/dev.py` (leaked log handle, servers now bind `localhost` so `::1` works; API acceptance went from 97 s to 1 s).
- P1 decisions: Hive Gateway for `graphql-gateway`; P0 playtest and evaluation folded into the end of P1.
- P1 design: `docs/Design Doc.md` section 4; contracts `booking.graphqls`, `fleet/v1/fleet.proto`, `fleet.graphqls` (DateTime, availability arguments).
- P1 plan: 7 tasks in `tasks.json` and `docs/Tasks.md` section 3; acceptance tests `tests/acceptance/P1/` (31 API, 6 browser), failing until built.
- Next: task loop P1-1 to P1-7 on branch `phase/P1`, then playtester and evaluator.

## 2026-12-10 (Framework from g-rainierdrive, plan P0 to P10, P0 tasks built)

- Copied the dev framework from `Dark417/g-rainierdrive` and adapted it: `docs/Dev Loop.md`, `.agents/state/` (`tasks.json`, `PROGRESS.md`), `setup/claude/` (agents, hooks, settings), `scripts/autorun.ps1`, locked `tests/acceptance/P<n>/`.
- Wrote `docs/Requirements.md` (rental company first, Turo-style hosts from P9), `docs/Roadmap.md` (P0 to P10), `docs/Design Doc.md`, `docs/Tasks.md` (P0), `contracts/graphql/fleet.graphqls`, `contracts/seed/fleet.json`.
- Built P0 tasks P0-1 to P0-4 with implementer subagents: `scripts/verify.py` + `scripts/dev.py`, `2python/fleet_service` (SQLite, seed, Federation v2 subgraph), `ui-web` browse page. `python scripts/verify.py phase P0` passes (16 API + 6 browser acceptance tests).
- Not done for P0: playtester run, evaluator review, the user's own 10 minutes (Dev Loop steps 3 to 5).
- Next: the user answers the open questions in `PROGRESS.md` (gateway choice for P1, assumptions A1 to A7); then close P0 and plan P1 (booking, gRPC hold, graphql-gateway).

## 2026-12-09 (Requirements Doc)

- Authored `docs/requirements.md` (renamed `docs/requirements-local-draft.md` on 2026-12-10 when the cloud `docs/Requirements.md` landed): roles, 43 functional requirements (`FR-1`..`FR-43`), screens, and 10 light `local` non-functional requirements; indexed in `docs/index.md`.
- Next: review the open questions in section 8, then Phase 2 contracts (`contracts/graphql/`, `contracts/proto/`) derived from the `FR` list.

## 2026-12-09 (Claude Remote Control)

- Started `claude rc`, confirmed project trust, and verified `Connected` in `same-dir` mode.

- Next: connect from Claude Code on the web or the Claude mobile app.

## 2026-12-02 (Phase 1 — Architecture, AWS Terraform & Dual-Stack Skeleton)

- Authored `docs/architecture.md` and `docs/decisions.md` locking Topology A (`api-gateway` -> `graphql-gateway` virtual BFF -> `user`/`fleet`/`booking` subgraphs; gRPC east-west; switchable LB/router/sliding-window+burst rate limiter).
- Created AWS `dev` Terraform modules (`infra/aws/modules/{network,aurora,redis,ecs}`), `infra/gcp/` backup placeholder, and `1java/`, `2python/`, `ui-web/`, `contracts/` skeletons.
- Next: Phase 2 — define `contracts/proto/` and `contracts/graphql/`, then implement `user`, `fleet`, and `booking` services on SQLite/Aurora + gRPC in `1java/` and `2python/`.

## 2026-12-02 (Init)

- Project created from the `0base` template.
- Next: fill the `TODO`s in `README.md` and `AGENTS.md`.
