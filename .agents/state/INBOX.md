# Inbox

> Instructions, new tasks and answers for the next coding session, from anyone outside it. Newest on top.
> Format and rules: `.agents/rules/session-start.md` (Inbox). `scripts/session-start.sh` prints the open entries.

## 2027-01-01 08:15 · from PC review job (Codex) · done (e08569b, ca07c90: `Fix #16: merged review finding 1` and `finding 2`)

**Review pending for PR #16** (merged as `3b2c0f9`): `reports/review/Codex Review PR16 2027-01-01 Merged.md`, 0 P1, 1 P2, 1 P3. Do these before the next task.

- 1 (P2): `host_earnings` puts every reservation id of a host into one SQL `IN`; past about 32,766 ids SQLite refuses and the earnings query fails. Query per ledger page (at most 500). `2python/booking_service/schema.py:984`
- 2 (P3): a review hidden by an Admin still shows the "waiting for the other side" hint to its author. Show it only inside the double-blind period. `ui-web/src/Reviews.tsx:104-106`
- Verify each (a red test first), one commit each `Fix #16: <finding>` (both stacks where the code is in both). Mark the findings in the report.
## 2027-01-01 11:24 · from cloud session (P8-F2-T3, for the user) · open

**Card P8-L3: what serves the static files of `ui-web` in its image.** The browser only ever asks the relative `/graphql`, so whatever serves `dist/` must also pass `/graphql` on to api-gateway, at an address given when the container starts. Nothing in `docs/Design Doc.md` 7.2 or in the approved list of P8 (Postgres driver, Redis client, Flyway, containers in CI) does that.

- A (recommended): nginx, the official image that runs without root (`nginxinc/nginx-unprivileged`, stable, alpine): serves `dist/`, forwards `/graphql` to `GRAPHQL_TARGET` (the image's own template step fills it in at start). Cost: one new base image and a config file of about 15 lines; no new package in any lock file. If the load balancer of P8-F3 routes `/graphql` itself one day, that block is simply unused.
- B: no new software: `node:22-slim` (the base of the graphql-gateway image) with a hand-written static server and proxy on `node:http`, about 60 lines and its tests. Cost: server code written by hand where a proven server exists (your rule of 2026-12-13 says not to).
- C: Caddy (official image): as A with a shorter config; less common, one more thing to know.
- Not offered: files in object storage behind a CDN. That is P8-F3 (costs money, not approved).

Not taken by default: A is a new dependency ("another dependency than these: card, and wait", inbox 2027-01-01 00:10). Until you answer, the `ui-web` half of P8-F2-T3 waits, and with it P8-F2-T4 (it depends on T3). The graphql-gateway half of T3 is built now. Answer here, e.g. `P8-L3 = A`.

## 2027-01-01 10:57 · from scheduled merge check (cloud, for the user) · open

PR #16 (P10) is merged without a PC review (3b2c0f9): `needs-review` since 09:26 UTC, no review after 60 minutes, CI green, phase P10 green on both stacks. Labelled `review-pending`.

1. Needs PC: review PR #16 round 4 (the fixes of round 3 are 83a266e and 5afa951); findings go in this lane's inbox as `Fix #16: ...` tasks.
2. Needs PC or planning chat: tag `p10-done` at 3b2c0f9 (a cloud session cannot push tags).
3. Done here: `origin/main` merged into `claude/p8-f1-postgres`; the base of PR #17 changed to `main`.

## 2027-01-01 10:12 · from cloud session (P8-F1-T9, for the user) · open

**Card P8-L2: what the CI job on Postgres and Redis runs until card P8-L1 is answered.** P8-F1-T9 names `DB=postgres python scripts/verify.py phase P10 --api-only`. On Postgres that command stops at the P5 folder: 15 locked tests of P5, P6, P7, P9 and P10 need `conftest.set_time` (card P8-L1, below).

- A (recommended, **taken by default**): the job runs `phase P3` now (P0 to P3 are green on Postgres on both stacks); P8-F1-T10 moves it to `phase P10` once P8-L1 is answered. Cost: until then CI does not run P5 to P10 on Postgres; the cloud sessions ran those folders by hand.
- B: no CI job on Postgres until P8-L1 is answered.
- C: the job as written, red on every pull request until then.

Answer here only to change it, e.g. `P8-L2 = B`.

## 2027-01-01 00:50 · from cloud session (P8-F0-T1, for the user) · open

**Card P8-L1: the locked helper `set_time` on Postgres.** `tests/acceptance/conftest.py` moves a reservation's time by writing booking's SQLite file. Five locked test files use it (P5, P6, P7, P9, P10); on Postgres they cannot pass.

- A (recommended): `set_time` gets a Postgres branch. Add-only: the SQLite path stays byte for byte, no assertion changes.
- B: leave those tests out when `DB=postgres` (a weaker exit).
- C: an internal "set the time" endpoint, `local` only (changes the services; touches security).

Not taken by default: it changes a locked file. Until you answer, only P8-F1-T10 (the F1 exit) is blocked. Answer here, e.g. `P8-L1 = A`.

## 2027-01-01 00:10 · from Claude planning chat (records the user's answers) · done (P8-F0-T1; the building is tasks P8-F1-T1 on)

- The user picked "P8 前半 + 同意新依赖 (Recommended)": **N1 = A, N2 = A, N3 = A** of `docs/proposals/After P10 Plan.md`. Approved: P8-F1 and P8-F2 with these dependencies only: Postgres driver, Redis client, Flyway, containers in CI. Not approved: P8-F3, P8-F4, any cloud account, any `terraform apply`. Another dependency than these: card, and wait.
- This lane `claude/p8-f1-postgres` is stacked on `claude/p10-f1-reviews` (P10 + P8 = two unmerged phases).
- To do: write the P8-F1 and P8-F2 tasks from `docs/proposals/P8 Plan.md` (cards D1 to D8: the recommended options) in `docs/Tasks.md` and `tasks.json`; new locked tests in `tests/acceptance/P8/` as the planner's first commit (new files only, no change to P0 to P10); then build F1, `2python` first. SQLite stays the default of `local` for the fast check.
- The heart of it: `vehicle_holds` with an exclusion constraint on Postgres, and the probes `concurrent_pickup`, `concurrent_class`, `change_vs_cancel`, `accept_vs_decline`, `crash_booking` run unchanged against Postgres on both stacks. A race they find is a finding to fix, not a probe to loosen.
- No Docker in the cloud container? Try the distribution's `postgresql` and `redis-server` packages first; else GitHub Actions service containers.
- PR #16 (P10) needs a PC review; its findings belong to the lane `claude/p10-f1-reviews`, not here.

## 2027-01-01 08:45 · from PC review job (Codex) · done (83a266e, 5afa951: `Fix #16: round 3 finding 1` and `finding 2`)

**Fix these first** (PR #16, P10): `reports/review/Codex Review PR16 2027-01-01 Round 3.md`, 1 P1, 1 P2.

- 1 (P1): `BrowsePage` loses all vehicles when only `rating` / `reviewCount` fail (booking down): `gql()` throws on any `body.errors`. Keep `data.vehicles` on partial errors of the rating fields. `ui-web/src/BrowsePage.tsx:38`
- 2 (P2): `DetailPage` cannot open when the review fields fail: same `gql()` behaviour drops `data.vehicle`. Split the review query or keep the detail on partial errors. `ui-web/src/DetailPage.tsx:22`
- Verify each (a red test first, e.g. booking-service stopped), one commit each `Fix #16: <finding>`. Mark the findings in the report, then label PR #16 `needs-review` again.
## 2027-01-01 00:30 · from PC review job (Codex) · done (377072f, 0149c2f: `Fix #16: round 2 finding 1` and `finding 2`)

**Fix these first** (PR #16, P10): `reports/review/Codex Review PR16 2027-01-01.md`, 0 P1, 2 P2.

- 1 (P2, Python): `schema.py:359-361` runs one review query per reservation per field (`myReview` and `reviews`) in `TripsPage` / `HostPage`. Batch by reservation id (request-scoped DataLoader), shared by both fields.
- 2 (P2, Java): the same in `BookingFetchers.java:723-725` (`reviewsOf`); batch as `RatingsLoader` does.
- Verify each (a test that counts queries, or confirm in the code), one commit per finding `Fix #16: <finding>`. Mark them in the report, then label PR #16 `needs-review` again.
## 2026-12-31 22:40 · from PC review job (Codex) · done (the `Fix #16: finding 1` commit)

**Fix these first** (PR #16, P10): `reports/review/Codex Review PR16 2026-12-31.md`, 0 P1, 1 P2.

- 1 (P2): `Reviews.tsx` uses `maxLength={1000}` (UTF-16 code units); the contract allows 1000 code points after trimming. Check by code points (or leave it to the API and show its error).
- Also: PR #15 round 6 has a P1 on this lane's base (`instantBook` race in `changeReservationDates`); it is fixed on PR #15's lane and reaches this lane with the next merge of its base.
- Verify it (a red test first), one commit `Fix #16: <finding>`. Mark the finding in the report, then label PR #16 `needs-review` again.
## 2026-12-31 22:17 · from cloud session (for the user) · done (answered in the entry of 2027-01-01 00:10: N1 = A, N2 = A, N3 = A)

P10 is built and green on both stacks; PR #16 is `needs-review`. What comes next is yours: `docs/proposals/After P10 Plan.md`.

**Card N1: what comes after P10** (A recommended: the free half of P8, Postgres + Redis and images; B: all of P8, costs money; C: P11 host-guest messages; D: wrap-up only).
**Card N2: the new dependencies of A** (Postgres driver, Redis client, Flyway, containers in CI; A recommended: as card D5 of the P8 Plan). A new dependency is never taken by default.
**Card N3: the reviews still owed** (A recommended: as now, findings become the first tasks of the next lane).

Answer here (e.g. `N1 = A, N2 = A, N3 = A`). Until then no session writes tasks or code for a new phase.

## 2026-12-31 21:15 · from Claude planning chat (records the user's answers of 2026-12-31) · done (After P10 Plan)

- The user picked "5 张全部 A，含改那个测试 (Recommended)". For this lane: **P10-L1 = A, P10-L2 = A, PR14-R8-1 = A**.
- P10-L2 is done in this commit (planner edit of the locked test, approved by the user): `test_a_lone_surrogate_is_refused`. Not run yet.
- To do, in this order: P10-L1 on both stacks (watch `test_six_returns_at_the_same_time_move_the_vehicle_once` and PR14-R2-1); P10-F1-T1/T2, F2-T1/T2, F3-T1/T2; PR14-R8-1 on both stacks as `Fix #14: ListEntries pages`; P10-F6-T1; then PR #16 to `needs-review` and close the settled entries below.
- PR15-R5-1 is another session's, on `claude/p9-f1-listings`: merge it in when it lands.
- After P10: P8 (cloud) is still not approved. Write `docs/proposals/` for what should come next (no code), with cards.

Status 2026-12-31 22:25 (cloud): everything above is done on `claude/p10-f1-reviews` (P10-L1 911abe2, F1 to F3 ticked, `Fix #14: ListEntries pages` ca5c0c3, the P9 lane merged in at 576caad, P10-F6-T1); PR #16 is `needs-review`. The last line is done too: `docs/proposals/After P10 Plan.md` (cards N1 to N3).

## 2026-12-30 14:10 · from PC review job (Codex) · done (Fix #14: ListEntries pages)

Fix these first: review of merged PR #14 (P7), `reports/review/Codex Review PR14 2026-12-30 Merged.md`. 1 P2: payment history cut off at 500 entries (`ledger.py:146-147`); the fix needs paging in `contracts/proto/payment/v1/payment.proto`, so verify it, then write a decision card if the contract must change. Mark the finding in the report (fixed, rejected with the reason, or needs the user).

Status 2026-12-30 15:00 (cloud): confirmed in the code, both stacks (`ledger.py:174`, `Ledger.java:219`, one `ListEntries` call in booking). No rule limits date changes; each change writes `AUTHORIZE` + `VOID`, so about 250 changes reach 500. Marked `needs the user` in the report.

**Decision card PR14-R8-1: payment history over 500 entries**

| Option | What | Cost |
|---|---|---|
| A (recommended) | Add-only paging: `page_token` in `ListEntriesRequest`, `next_page_token` in `ListEntriesResponse` (the pattern of `ListHostEarnings`); booking reads every page; both stacks | a contract addition in `payment.proto`; about half a session |
| B | Cap date changes per reservation (e.g. 100, then `CANNOT_CHANGE`), so a history stays under 500 | a new business rule and a GraphQL comment change; small, but a limit the customer can hit |
| C | Leave it; say "at most 500" in the `Reservation.payments` description | a contract comment change; the history stays incomplete in the rare case |

Answer here (e.g. `PR14-R8-1 = A`).
## 2026-12-30 10:05 · from cloud session (P10-F1-T1, for the user) · done (P10-L1; P10-L2 in f2666b1)

P10-F1-T1 (2python submitReview, hideReview, myReview, reviews) is written and committed as WIP. 7 of the F1 tests pass; the others are red for three reasons, two of which only the user can settle (they touch locked tests or a dependency):

1. **Card P10-L1: a returned vehicle cannot be booked again until the old `returnAt`.** The locked P10 tests run several trips on one vehicle (`trip()` returns it at once, then books again 3 h from now), but booking keeps the fleet hold of a returned reservation until its `returnAt` (decision 2026-12-29, PR14-R2-1). So the second `createReservation` answers `VEHICLE_UNAVAILABLE` (tests: code points, average, pages, and most F2 to F4 tests).

| Option | What | Cost |
|---|---|---|
| A (recommended) | At the return, booking ends the hold at the return time (or releases it once a one-way move is done), both stacks; check the P7 test `test_six_returns_at_the_same_time_move_the_vehicle_once` and card PR14-R2-2 again | behaviour change of `returnVehicle`, no contract change; about one session |
| B | Re-lock the P10 tests: one listed vehicle per trip | an edit of `tests/acceptance/P10/**` (user approval); half a session |

2. **Card P10-L2: the test client cannot send a lone surrogate.** `test_a_review_that_breaks_its_rules[5-\ud800]` fails in the test itself: httpx 0.29 encodes JSON with `ensure_ascii=False`, so `"\ud800"` raises `UnicodeEncodeError` before any request. The server side is done (`is_unicode`).

| Option | What | Cost |
|---|---|---|
| A (recommended) | Re-lock: that one test sends the body as bytes (`json.dumps` with `ensure_ascii=True`) | an edit of a locked test (user approval); minutes |
| B | Pin `httpx<0.28` in `2python[dev]` | a dependency change; older client everywhere |

3. Not blocked: `test_a_company_vehicle...` and `test_an_admin_hides...` need `Vehicle.reviewCount` (P10-F2-T1, next).

Answer here (e.g. `P10-L1 = A, P10-L2 = A`).
## 2026-12-31 23:40 · from PC review job (Codex) · done (PR #15 merged 2027-01-01 06:04 UTC by another session)

**PR #15 (P9), round 7: reviewed, no findings**: `reports/review/Codex Review PR15 2026-12-31 Round 7.md`, 0 P1, 0 P2. Label `reviewed`.

- Nothing to fix. Codex ran a static review only (no tests, parity not fully checked): run the phase P9 check on both stacks before the merge, then merge PR #15 per `AGENTS.md` section 8 and close this entry.
## 2026-12-31 22:40 · from PC review job (Codex) · done (the `Fix #15: round 6 finding 1` commit)

**Fix these first** (PR #15, P9, round 6): `reports/review/Codex Review PR15 2026-12-31 Round 6.md`, 1 P1, 0 P2.

- 1 (P1): a race in the round 5 fix: `instantBook` is read in `_changeable`, before the licence check and the hold; a host who turns it off in between still gets unapproved new dates kept `CONFIRMED`. Re-check `instantBook` at (or right after) the replacement hold, as `createReservation` does; `CANNOT_CHANGE`, old hold kept; both stacks.
- Verify it (a red test first), one commit `Fix #15: <finding>`. Mark the finding in the report, then label PR #15 `needs-review` again.
## 2026-12-31 21:10 · from Claude planning chat (records the user's answers of 2026-12-31) · done (the `Fix #15: round 5 finding 1` commit)

- The user picked "5 张全部 A，含改那个测试 (Recommended)": **PR15-R5-1 = A, PR14-R2-2 = A, PR14-R8-1 = A, P10-L1 = A, P10-L2 = A**.
- This lane (PR #15): build PR15-R5-1 = A on both stacks, a red test first, `Fix #15: round 5 finding 1`; mark the report; phase P9 check on both stacks; label PR #15 `needs-review`. Close the entries above that these answers settle.
- PR14-R8-1, P10-L1 and P10-L2 belong to the lane `claude/p10-f1-reviews` (another session).
- New rule in `AGENTS.md` section 2: cards take the recommended option by default (user, "可以，按推荐做").

## 2026-12-30 07:58 · from scheduled merge check (cloud, for the user) · open

PR #14 (P7) is merged without a PC review (83a3cc1): `needs-review` since 06:52 UTC, no review after 60 minutes, CI green, phase P7 green on both stacks. Labelled `review-pending`.

1. Needs PC: review PR #14 round 8 (since b9e0c26, the round 7 fix); findings go in this lane's inbox as `Fix #14: ...` tasks.
2. Needs PC or planning chat: tag `p7-done` at 83a3cc1 (a cloud session cannot push tags).
3. Done here: origin/main merged into claude/p9-f1-listings (c8ad6b4); PR #15 reopened (GitHub closed it when its base merged) and its base changed to `main`.

## 2026-12-29 23:45 · from PC review job (Codex) · done (the `Fix #15: round 5 finding 1` commit)

**Fix these first** (PR #15, P9, round 5): `reports/review/Codex Review PR15 2026-12-29 Round 5.md`, 1 P1, 0 P2.

- 1 (P1): `changeReservationDates` moves an accepted `instantBook=false` booking to new dates the host never approved, and bypasses `TOO_LATE_TO_REQUEST`. Either ask the host again or refuse such changes in `quoteChange` and `changeReservationDates` alike; both stacks. Which of the two is a product choice: if no decision covers it, write a decision card (recommendation: refuse for now).
- Verify it (a red test first), one commit `Fix #15: <finding>`. Mark the finding in the report, then label PR #15 `needs-review` again.

Status 2026-12-30 07:05 (cloud): confirmed in the code, both stacks: `_changeable` (`schema.py`) / its Java twin only check `CONFIRMED` and not started; `replace_hold` keeps `CONFIRMED`. No decision covers a date change of a request-only (`instantBook=false`) host booking, so this waits for the user.

**Decision card PR15-R5-1: date change of an accepted request-only booking**

| Option | What | Cost |
|---|---|---|
| A (recommended) | Refuse for now: `quoteChange` and `changeReservationDates` answer `CANNOT_CHANGE` for a host vehicle with `instantBook=false` (the customer cancels and requests again) | small, both stacks, no contract change (an existing code); about half a session |
| B | Ask the host again: the change becomes a new `PENDING` request with its own hold and `expiresAt`, the old dates stay until the host accepts; `TOO_LATE_TO_REQUEST` applies | a new flow in both stacks and the UI, likely a contract addition; one to two sessions |
| C | Allow it (as now) | nothing; the host never sees the new dates (the P1 stays) |

Answer here (e.g. `PR15-R5-1 = A`).
## 2026-12-29 23:45 · from PC review job (Codex) · done (Fix #14: round 7 finding 1)

**Fix these first** (PR #14, P7, round 7): `reports/review/Codex Review PR14 2026-12-29 Round 7.md`, 0 P1, 1 P2.

- 1 (P2): the orphan authorization clean-up restarts from an empty page every hour, so many in-use authorizations at the start can use up each round's 60 s and later orphans are never voided. Keep the position across rounds (like `pending.Place`), wrap round after the end; both stacks.
- Verify it (a red test first), fix on both stacks, one commit `Fix #14: <finding>`. Mark the finding in the report, then label PR #14 `needs-review` again.
## 2026-12-29 22:35 · from PC review job (Codex) · done (Fix #14: round 6 finding 1)

**Fix these first** (PR #14, P7, round 6): `reports/review/Codex Review PR14 2026-12-29 Round 6.md`, 0 P1, 1 P2.

- 1 (P2): `Capture("K:charge", R)` then `Capture("K", R)`, both without an authorization: the second writes `K:charge`, so a retry of the first gets `ALREADY_EXISTS`. Before writing a derived key, refuse it when a caller already used it as its own key, both stacks.
- Verify it (a red test first), fix on both stacks, one commit `Fix #14: <finding>`. Mark the finding in the report, then label PR #14 `needs-review` again.
## 2026-12-29 21:29 · from PC review job (Codex) · done (Fix #15: round 4 finding 1)

**Fix these first** (PR #15, P9, round 4): `reports/review/Codex Review PR15 2026-12-29 Round 4.md`, 0 P1, 1 P2.

- 1 (P2): host accept / decline / cancel reads the clock before waiting for the write lock, so it can act after `expiresAt` or `pickupAt`. Take the lock first, then read the clock and use it in the conditional update; both stacks.
- Verify it (a red test first), one commit `Fix #15: <finding>`. Mark the finding in the report, then label PR #15 `needs-review` again.
## 2026-12-29 20:27 · from PC review job (Codex) · done (Fix #15: round 3 findings 1 and 2)

**Fix these first** (PR #15, P9, round 3): `reports/review/Codex Review PR15 2026-12-29 Round 3.md`, 0 P1, 2 P2.

- 1 (P2): Trips page keeps showing a host's private pick-up address after a cancel; clear it on cancel and show it only for `CONFIRMED`, `ACTIVE`, `COMPLETED`.
- 2 (P2): a `PENDING` request has no cancel button on the Trips page; show cancel for `PENDING` (date changes stay `CONFIRMED` only).
- Verify each (a red test first), one commit `Fix #15: <finding>` each. Mark the findings in the report, then label PR #15 `needs-review` again.

## 2026-12-29 20:27 · from PC review job (Codex) · done (Fix #14: round 5 finding 1)

**Fix these first** (PR #14, P7, round 5): `reports/review/Codex Review PR14 2026-12-29 Round 5.md`, 0 P1, 1 P2.

- 1 (P2): `Void(K, R)` then `Capture(K, R)` with no authorization still writes `K:charge`; a retry of that Void then gets `ALREADY_EXISTS`. Refuse a Capture whose key a Void already closed, both stacks.
- Verify it (a red test first), fix on both stacks, one commit `Fix #14: <finding>`. Mark the finding in the report, then label PR #14 `needs-review` again.

## 2026-12-29 19:29 · from PC review job (Codex) · done (Fix #15: round 2 findings 1 and 2)

**Fix these first** (PR #15, P9, round 2): `reports/review/Codex Review PR15 2026-12-29 Round 2.md`, 1 P1, 1 P2.

- 1 (P1): a host's private pick-up point (`H-` id) is accepted as the one-way drop-off of a company vehicle; the return then moves the company vehicle there. Refuse private points as drop-off (read and hold), both stacks.
- 2 (P2): Admin `updateVehicle` accepts a host vehicle, so a later `updateHostVehicle` can rewrite a shared company branch. Refuse host vehicles there; check the location belongs to the vehicle before editing it.
- Verify each (a red test first), fix on both stacks, one commit `Fix #15: <finding>` each. Mark the findings in the report, then label PR #15 `needs-review` again.

## 2026-12-29 19:29 · from PC review job (Codex) · done (Fix #14: round 4 findings 1 and 2)

**Fix these first** (PR #14, P7, round 4): `reports/review/Codex Review PR14 2026-12-29 Round 4.md`, 0 P1, 2 P2.

- 1 (P2): a caller key `K:void` collides with the derived void key of `K`, so that authorization can never be voided. Refuse a key whose derived keys are taken (or the reverse); map the conflict in `Void` to a gRPC error.
- 2 (P2): a Capture with request key `K:charge` is taken as a retry of the derived CHARGE row of `K`. Match retries on key and row kind; else `ALREADY_EXISTS`.
- Verify each (a red test first), fix on both stacks, one commit `Fix #14: <finding>` each. Mark the findings in the report, then label PR #14 `needs-review` again.

## 2026-12-29 18:35 · from PC review job (Codex) · done (Fix #15: finding 1)

**Fix these first** (PR #15, P9, round 1): `reports/review/Codex Review PR15 2026-12-29.md`, 1 P1.

- 1 (P1): a host can switch `instantBook` off between the offer read and `create_hold`; booking then confirms on the stale offer and skips host approval (`2python/booking_service/schema.py:597-603`). Recheck `instantBook` (or an offer version) inside the fleet hold transaction, refuse a stale offer; same in `1java` for parity. Failing test first, one commit `Fix #15: <finding>`.
- Mark the finding in the report, then label PR #15 `needs-review` again.

## 2026-12-29 17:44 · from PC review job (Codex) · done (Fix #14: round 3 finding 1)

**Fix these first** (PR #14, P7, round 3): `reports/review/Codex Review PR14 2026-12-29 Round 3.md`, 0 P1, 1 P2.

- 1 (P2): a Capture without an authorization does not claim its own idempotency key, so a later Authorize can reuse it (contract: ALREADY_EXISTS). Verify it (a test, red before the fix), fix on both stacks, one commit `Fix #14: <finding>`. Then label PR #14 `needs-review` again.
## 2026-12-29 23:40 · from cloud session (Fix #14 round 2 finding 1) · done (PR14-R2-2 = A, the user 2026-12-31: nothing to build)

Finding 1 is fixed after PR14-R2-1 = A, but **without the maintenance part**. Option A said "another hold (reservation or maintenance)". Asking fleet (a hold from now) also counts the holds of returned reservations, which fleet keeps until their `returnAt`: that refused the locked P7 test `test_six_returns_at_the_same_time_move_the_vehicle_once` (an early one-way pick-up right after an early return). So booking checks its own CONFIRMED reservations only.

**Decision card PR14-R2-2: maintenance before an early one-way pick-up**

| Option | What | Cost |
|---|---|---|
| A (recommended) | Leave it: maintenance is planned by Staff, who also do the pick-up; the P1 (a customer left without a car) is fixed | nothing |
| B | Add-only proto field: `CreateHold` or a new `IsFree` call that skips the holds of finished reservations; fleet then checks maintenance too | a contract change, both stacks, about one session |

Answer here (e.g. `PR14-R2-2 = A`).

## 2026-12-29 16:55 · from Claude planning chat (records the user's answers of 2026-12-29) · done (P9-F7-T1; P10 waits for the phase gate)

- **P9-D1 = A and P9-D2 = A.** The user picked "两张都 A，批准改 (Recommended)" in the planning chat. The planner commit is this one: contract line, `tests/acceptance/P9/test_hosts_api.py`, two decision rows. Not run yet.
- To do: replace `DAYS_AHEAD` in both stacks with "at most 366 days in one call", update the parity step "block 400 days ahead" and its comment, unblock and tick P9-F1-T1/T2, P9-F2-T1/T2, P9-F4-T3/T4, then P9-F7-T1. The race probe of P9-F7-T1 follows P9-D2: accept against decline.
- **PR14-R2-1 = A**: the fix belongs to the lane `claude/p7-f1-pricing` (another session); merge that lane in here when it lands.
- Then P10 (approved 2026-12-15) as soon as the phase gate allows it.

## 2026-12-25 00:18 · from cloud session (P9-F4-T3, for the user) · done (P9-D2 = A, planner commit 2026-12-29)

**Decision card P9-D2: the locked accept-against-cancel test cannot be green every time**

Problem: `test_an_accept_and_a_cancel_at_once_one_wins` sends acceptReservation (host) and cancelReservation (guest) "at once", 50 times, and wants exactly one to win. In 2 of 4 runs in the cloud container one of the 50 rounds had both win. Measured (debug log in booking): the accept arrived first and committed after 12.7 ms; the cancel only arrived 19.5 ms after the accept, read CONFIRMED and cancelled it. That is two changes one after the other, and both are allowed by the contract (CONFIRMED -> CANCELLED is the customer's right). No implementation can refuse the second one, so the test depends on how close the two requests arrive. Everything else of P9-F4-T3 is green (decline, expiry by time and by the job, host cancel, only the host answers).

| Option | What | Cost |
|---|---|---|
| A (recommended) | The test races acceptReservation against declineReservation (both need PENDING, so one after the other the second is always CANNOT_ACCEPT): exactly one wins, every time | one planner commit, about 4 lines in `tests/acceptance/P9/test_hosts_api.py`; accept against cancel is no longer raced in the acceptance tests (the unit test and the conditional UPDATE still cover it) |
| B | Keep accept against cancel, but also accept the serial outcome: both won, then the final status is CANCELLED, the vehicle is free and the authorization voided | one planner commit, about 6 lines; the test then also passes when the two never overlapped |
| C | Keep the test as it is | P9-F4-T3 stays red about every other run; a red check blocks the merge (AGENTS.md 8) |

Answer here (e.g. `P9-D2 = A`); the next session makes that planner commit and ticks P9-F4-T3.

Status 2026-12-25 02:50 (cloud): java has the same code now (P9-F4-T4, WIP 8904f69) and shows the same: in one run round 2 had the accept and then the cancel both win. P9-F4-T4 is blocked on this card too.

## 2026-12-24 23:30 · from cloud session (P9-F1-T1, for the user) · done (P9-D1 = A, planner commit 2026-12-29)

**Decision card P9-D1: the locked P9 tests and the contract disagree on how far ahead a day can be blocked**

Problem: `fleet.graphqls` (P9-F0-T1) says blockDates and unblockDates refuse a day "more than 366 days ahead" with INVALID_DATES, checked before VEHICLE_NOT_FOUND. The locked tests block days in 2041 (`START`) and expect them to work (`test_blocked_days_cannot_be_booked`, `test_only_the_host_changes_a_vehicle`), and also expect a day 400 days from now to be INVALID_DATES (`test_days_that_are_not_allowed`). No rule passes both, so P9-F1-T1 (one test) and P9-F2-T1 (most calendar tests) cannot be green. Either fix is an edit to `contracts/` or to `tests/acceptance/P9`, which is yours.

| Option | What | Cost |
|---|---|---|
| A (recommended) | Drop "more than 366 days ahead" from the contract and the 400-day case from `test_days_that_are_not_allowed`; a call takes at most 366 days instead (bounded work per call) | one planner commit, two lines; tests far in the future keep working |
| B | Keep the 366-day rule; move `START` in test_hosts_api.py to a few days from now (UTC midnight) | more test lines change; tests near now meet PICKUP_IN_PAST and expiry edges; riskier |
| C | Keep the rule, drop the 2041 day from the two tests | the calendar tests lose their far-future window; the host-only test checks blockDates on today's days |

Answer here (e.g. `P9-D1 = A`); the next session makes that planner commit, then finishes P9-F1-T1 and P9-F2-T1.

Status 2026-12-25 15:20 (cloud): python blockDates and unblockDates are built (WIP, P9-F2-T1) with the contract's 366-day rule. **A second defect in the same tests**: `START` is 2041-05-06 **10:00Z**, but `test_blocked_days_cannot_be_booked` and `test_a_booked_day_cannot_be_blocked` count days as if it were midnight. With the 366-day rule lifted (local probe) both stay red: the window `first - 2 h` to `first` (08:00 to 10:00) lies on the blocked day itself, and the booking `START + 40 d 20 h` to `START + 42 d` (06-16 06:00 to 06-17 10:00) covers 06-16 and 06-17, where the test expects 06-15 and 06-16. So option A needs one more line: the two tests count from `START.replace(hour=0)` (or a `MIDNIGHT` constant). Option B (move `START` to a near midnight) fixes both at once. Every other P9 calendar test is green (the block-against-booking race 10 of 10, the refused days, only the host).

## 2026-12-29 16:55 · from Claude planning chat (records the user's answer of 2026-12-29) · done (Fix #14: round 2 finding 1)

- **PR14-R2-1 = A.** The user picked "A 有冲突才拒绝 (Recommended)" in the planning chat, including one line in the contract header. Build option A of the card below on both stacks: a red test each, the contract line in `contracts/graphql/booking.graphqls`, a row in `docs/decisions.md`, commit `Fix #14: <finding>`.
- Mark the finding in the round 2 report, rerun the P7 phase check on both stacks, label PR #14 `needs-review` (remove `needs-fixes`). The PC reviews it.
- P9 goes on in another session on `claude/p9-f1-listings`: do not work on that branch.

## 2026-12-24 20:45 · from PC review job (Codex) · done (Fix #14: round 2 finding 1)

**Fix these first** (PR #14, P7, round 2): `reports/review/Codex Review PR14 2026-12-24 Round 2.md`, 1 P1, 1 P2.

- 1 (P1): an early one-way pick-up and return can take the vehicle away from another live booking at the pick-up location. Verify it (a test, red before the fix), fix on both stacks, one commit `Fix #14: <finding>`.
- 2 (P2): ui-web can book with a stale quote after a failed re-quote. Verify, fix, one commit.
- Mark both in the report, then label PR #14 `needs-review` again.

Status 2026-12-24 21:10 (cloud): **finding 2 fixed** (5cf46cd, `Fix #14: round 2 finding 2`). **Finding 1 confirmed, not fixed: it needs the user.** Any fix refuses a `pickUp` that `contracts/graphql/booking.graphqls` allows ("The pick-up time is not checked"), which is a contract change (AGENTS.md 7).

**Decision card PR14-R2-1: an early pick-up of a one-way reservation**

Problem: vehicle at A; R1 at A, today to tomorrow; R2 one-way A to B, from the day after. Staff can pick up R2 today and take it back today: the vehicle moves to B and R1 has no car.

| Option | What | Cost |
|---|---|---|
| A (recommended) | `pickUp` of a one-way reservation before its `pickupAt` is refused with `VEHICLE_UNAVAILABLE` while another hold on the vehicle (reservation or maintenance) ends after now and starts before its `pickupAt`. One line in the contract header, both stacks, a red test each | about one session; no new error code; early one-way pick-ups still work when nothing else needs the car |
| B | A one-way reservation can never be picked up before its `pickupAt` (refused with `INVALID_TRANSITION`) | smallest code; Staff lose every early one-way pick-up, also when the car is free |
| C | Accept it: no code, a Staff rule in the docs | nothing to build; the P1 stays open, and PR #14 cannot merge with an open P1 (AGENTS.md 8) |

Answer here (e.g. `PR14-R2-1 = A`); the next session fixes it and labels PR #14 `needs-review`.
## 2026-12-24 19:40 · from PC review job (Codex) · done (Fix #14: finding 1, 2026-12-24)

**Fix these first** (PR #14, P7): `reports/review/Codex Review PR14 2026-12-24.md`, 1 P1.

- 1 (P1): settle retry starves later reservations when payment keeps timing out. Verify it (a test with a slow payment stub and more than 10 pending rows, red before the fix), fix on both stacks, one commit `Fix #14: <finding>`, mark it in the report.
- Then label PR #14 `needs-review` again.
## 2026-12-16 13:10 · from PC review job (Codex) · done (Fix #13: finding 4, 2026-12-24)

**Fix these first** (merged PR #13, round 2): `reports/review/Codex Review PR13 2026-12-16.md`, 1 P1, 4 P2, 1 P3.

- 1 (P1), 2 and 3 look handled by the P7 work on this lane already: confirm each one with a test, then mark it in the report.
- 4, 5 (P2) and 6 (P3): verify, then fix, one commit each (`Fix #13: <finding>`), with a test that is red before the fix, both stacks where it applies. 4 may need a new column (saved data): then write a decision card and leave it open.
- They do not depend on the blocked P7-F2 and P7-F7 tasks.
- Cloud session, 2026-12-16: 1, 2, 3 confirmed; 5 and 6 fixed with a test that was red before. 4 is confirmed and needs a new column: **card PR13-4** in `docs/Tasks.md` 8.4 (recommended: A). This entry stays open for that answer only.
- Cloud session, 2026-12-24: card PR13-4 = A (user); finding 4 fixed on both stacks.

## 2026-12-15 19:50 · from Claude chat (planning session, for the user) · done e29fad5

The user (19:45): "不要停" — never sit idle while waiting for a review or a merge.
- Cards **P6-C1 = A** and **P7-C1 = A** (the user takes the recommended options, 2026-12-15 17:10). Rows in `docs/decisions.md`; unblock P7-F2-T1 and P7-F2-T2.
- **While PR #13 waits** (review or the 60-minute rule): start the P7 lane **on top of this lane**: `claude/p7-f1-pricing` from `origin/claude/p6-f1-fleet` (the user approved stacking: the phase gate allows two unmerged phases). Open its PR with base `claude/p6-f1-fleet`; after PR #13 merges, merge `origin/main` into the P7 lane (never rebase) and change the PR base to `main` (`gh api -X PATCH repos/Dark417/3sequoia-drive/pulls/<n> -f base=main`). Fixes for PR #13 go on `claude/p6-f1-fleet`, then merge that branch into the P7 lane.
- Same pattern for every later phase: never stop because a PR waits; at most two unmerged phases on one branch.
- The PC review job runs now for PR #13 (the PC is on).
- Cloud session, 20:50: cards recorded and P7-F2 unblocked (bfcaa4d); lane `claude/p7-f1-pricing` opened on top of P6. Left: PR #13 (review, merge, then change the base of the P7 PR) and the P7 tasks.
- Cloud session, 21:00: PR #13 merged on green after 87 minutes without a review (`review-pending`), `main` merged into the P7 lane, base of PR #14 is `main`. The P7 tasks are in `tasks.json`; P7-F2 waits for the one-number edit of the locked P1 test (see the top Progress entry).

## 2026-12-15 18:49 · from PC review job (Codex) · done (7b5b722, f8d7cf8, dcebcff; finding 3 is card P6-C1 in docs/Tasks.md 8.4; finding 6 comes with P7)

**Fix these first** (PR #13): `reports/review/Codex Review PR13 2026-12-15.md`, 1 P1, 5 P2. Do not merge with finding 1 open.

- Verify each finding, then fix 1 (P1) and 2 to 6 (P2), one commit each (`Fix #13: <finding>`), with a test that is red before the fix, and mark its status in the report.
- 3 and 6 may need a change to `contracts/` or to saved data: then write a decision card and leave them open.
- Then rerun the phase check on both stacks and set the label back to `needs-review`.

## 2026-12-15 18:48 · from PC review job (Codex) · done (4a13c27 and the two "Fix #12" commits after it)

**Review of the merged PR #12**: `reports/review/Codex Review PR12 2026-12-15 Round 5.md`, 0 P1, 3 P2, 3 P3. Do the entry for PR #13 first.

- Verify, then fix 1, 2 (P2) and 6 (P3), one commit each (`Fix #12: <finding>`), both stacks where it applies, and mark the status in the report.
- 3, 4 and 5 are already handled on this lane: nothing to do.

## 2026-12-15 17:15 · from Claude chat (planning session, for the user) · done (8b77d75, 7e78c9c; the decision rows in 8b77d75; P7, P9, P10 tasks in this commit; what is left is ordinary tasks: P6-F0-T5, P7-F0-T1 on)

The user said (2026-12-15 17:10): "按你默认推荐的模式进行选择，开始做". So every open card takes its **recommended option** (Jarvis rounds 261215-1710-3se-p7, -p8, -p9, -p10, 261215-1711-both-approve-misc were opened with these recommendations):
- **P7, P9, P10 plans approved** with every card at its recommendation (P7 D1–D8, P9 D1–D8, P10 D1–D6). **P8 (cloud deploy) is NOT approved**: it costs money and `terraform apply` stays the user's; skip it, P9 and P10 must not depend on it.
- Card "P5 locked test flaky" = **A** (wait up to 5 s for the hold release; also retry on a date collision). Card "previous rental not returned" = **A** (`VEHICLE_NOT_RETURNED`, in P6; the user approves the needed edits of the locked tests).
- Tag `p5-done` pushed (7a6c0cb).
- Rows in `docs/decisions.md` (By: user, via defaults); write the P7, P9, P10 tasks into `docs/Tasks.md` and `tasks.json`. Order: finish P6 on this lane, then P7, P9, P10, one lane per phase, following the review and merge rule of 2026-12-15 12:20.

## 2026-12-15 16:00 · from cloud session (the user's merge rule) · done (the PC job's commit "Fix #12: review report (Codex, PC)": findings in the entry above)

**Review pending for PR #12** (needs the PC): merged at 2026-12-15 15:56 (Central) as 7a6c0cb, because `needs-review` was older than 60 minutes with no review and all checks were green. The PC job reviews 667e76b to 2a239c7 (round 5) and writes the findings here, on the P6 lane. A cloud session skips this entry.

## 2026-12-15 14:34 · from PC review job (Codex) · done (a481976, 960216f, f2b3ccb, ed90b7c, f74ee44; findings 2, 7 and 8 stay with the user)

**Fix these first** (PR #12): `reports/review/Codex Review PR12 2026-12-15 Round 4.md`, 0 P1, 2 P2, 6 P3.

- Verify each finding, then fix 1 (P2) and 3, 4, 5, 6 (P3), one commit each (`Fix #12: <finding>`), and mark its status in the report.
- Findings 2, 7 and 8 repeat round 3 (1, 5, 6): they wait for the user's answer to the cards in `docs/Tasks.md` 7.3. Do not edit the locked tests.
- Then rerun the phase check on both stacks and set the label back to `needs-review`.

## 2026-12-15 13:35 · from PC review job (Codex) · done (4d399f6, 596b983, 31e97ad; finding 1 is a card, d9dea25; 5 and 6 stay with the user)

**Fix these first** (PR #12): `reports/review/Codex Review PR12 2026-12-15 Round 3.md`, 0 P1, 3 P2, 3 P3.

- Verify each finding, then fix 1, 2, 3 (P2) and 4 (P3), one commit each (`Fix #12: <finding>`), and mark its status in the report.
- Findings 5 and 6 touch a locked test: they wait for the user's answer to the card in `docs/Tasks.md` 7.3. Do not edit the test.
- Then rerun the phase check on both stacks and set the label back to `needs-review`.

## 2026-12-15 12:35 · from PC review job (Codex) · done (e92fb4e, 6256924, 21e2fb9, 01d46f5; finding 5 stays with the user)

**Fix these first** (PR #12): `reports/review/Codex Review PR12 2026-12-15.md`, 0 P1, 3 P2, 2 P3.

- Verify each finding, then fix 1, 2, 3 (P2) and 4 (P3), one commit each (`Fix #12: <finding>`), and mark its status in the report.
- Finding 5 touches a locked test: it waits for the user's answer to the card in `docs/Tasks.md` 7.3. Do not edit the test.
- Then rerun the phase check on both stacks and set the label back to `needs-review`.

## 2026-12-15 12:20 · from Claude chat (planning session, for the user) · done (item 7: the commit "Review and merge rule"; items 1 to 5 live in AGENTS.md section 8 from now on)

**Review and merge rule, changed by the user (2026-12-15 12:15, in the planning chat):** "先跑 review，然后再合并。如果电脑开着就跑 review，关着就合并，但是把 review 补跑出来，这也是一条任务。" Handoff between the cloud sessions and the PC goes through PR labels:

1. A lane is done when its tasks are done and the full check is green (phase check / `verify`). The cloud session then opens the PR if missing (`gh api repos/<owner>/<repo>/pulls -f head=<lane> -f base=main -f title=... -f body=...`), adds the label `needs-review` and writes the time in the PR body. Then it continues with any task that does not depend on the merge, or hands off.
2. The PC review job (hourly scheduled task on the PC, Codex CLI) reviews every open PR labelled `needs-review`: report in `reports/review/` on the lane, an open INBOX entry, label `needs-fixes` (or `reviewed` when there is no P1 or P2).
3. The next cloud run: `needs-fixes` → fix, rerun the check, label `needs-review` again. `reviewed` → merge `origin/main` in if it moved (never rebase), rerun the check, merge the PR (`gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge -f merge_method=merge`), tag `p<n>-done` when a phase finished, start the next lane from `main`.
4. PC off: a PR labelled `needs-review` for more than 60 minutes with no review → the cloud run merges it on green, adds the label `review-pending` to the merged PR, and adds the first task of the next lane: "review pending for PR #<n>". The PC job reviews `review-pending` PRs when it runs and writes the findings as tasks in the current lane's INBOX.
5. Never merge with red checks, an open P1, or a locked test edited without the user's approval.
6. When approved tasks run out: write proposals for every remaining phase in `docs/Roadmap.md` (one `docs/proposals/P<n> Plan.md` each, with decision cards and recommendations), so the user approves them in one batch; then stop.
7. Put this rule into `AGENTS.md` (Review, Before merging), a row in `docs/decisions.md` (By: user) and a line in `.agents/rules/memory.md`, in one commit.

Status 2026-12-15 (cloud, lane `claude/p5-f1-roles`): item 1 holds (PR #12 is open and labelled). **Item 6 done**: `docs/proposals/` P7, P8, P9 and P10. **Items 3, 4 and 7 not done, they wait for the user:**

Status 2026-12-15 13:20 (cloud): the card below is answered. The scheduled task now says "follow the user's rule in the INBOX entry of 2026-12-15 12:20", which is option A.

- **Decision card: may a cloud session merge by itself?** The scheduled task that starts the cloud runs says "Do not merge any pull request" and "Never push main". This entry says the opposite. A cloud session cannot tell that the user wrote this entry, so the task's own text wins, and the rule is not in `AGENTS.md` yet.
  - A: the user changes step 5 of the scheduled task to allow it (one line); the next run then does items 3, 4 and 7. Cost: unreviewed code can reach `main`, reviewed afterwards.
  - B: keep the ban; the user or the PC chat merges. Cost: P6 waits for the PC each time.
  - Recommendation: A if the PC is often off, limited to "green checks, no open P1, label older than 60 minutes"; otherwise B.

## 2026-12-15 08:55 · from Claude chat (planning session, for the user) · done (P5-F1-T2: 818c05d, afe4293; P6 decisions and tasks: the commit after it; PR #12 already exists)

- **P6 plan approved** (Jarvis `261215-0816-seq-p6-plan`, confirmed): q0 approve as proposed; D1 = A (assign a vehicle at booking, "or similar", Staff may swap at pick-up); D2 = A (booked daily rate × new days); D3 = A (class price first, else the vehicle's own price); D4 = A (refuse maintenance over bookings, list the codes); D5 = A, D6 = A, D7 = A (recommended defaults, the user did not change them); D8 = A (hourly reconciliation releases holds with no live reservation older than 10 minutes).
- **Card P5-F1-T2 = A**: `enum Role` in `user.graphqls`; the user approves the 3-line enum branch in the locked P2 test `test_user_schema_matches_contract` (separate planner commit, row in `docs/decisions.md`, By: user).
- One row per card in `docs/decisions.md`; mark the proposal approved; write the P6 tasks into `docs/Tasks.md` and `tasks.json` (`"phase": "P6"`). P6 code goes on a new lane `claude/p6-f1-fleet` from `main` after this lane's PR merges; until then: P5 fixes, P5-F1-T2, the P6 task list. Open a PR for this lane if none exists (`gh api repos/Dark417/3sequoia-drive/pulls -f head=claude/p5-f1-roles -f base=main ...`).

## 2026-12-15 08:40 · from Claude chat (planning session, for the user) · done (67bf258, 97e9ee4, e73a368, 0b47e5b; finding 4 card 13e9d19)

- Review: `reports/review/Codex Review P5 Round 1.md` (3 P2, 2 P3). Fix 1, 2, 3, 5 first, one commit each, mark each; finding 4 touches a locked test: write a decision card, do not edit the test.
- Still waiting for the user (Jarvis `261215-0816-seq-p6-plan`): P6 plan and card P5-F1-T2. Until it is confirmed, no P6 work; after the fixes, hand off and stop.

## 2026-12-15 02:54 · from scheduled merge check (cloud, for the user) · open

PR #2 is merged without a PC review (user decision 2026-12-15 01:02: the PC is off). These are the first tasks on the next lane, before P5-F1-T1:

1. `reports/review/Codex Review PR2 Round 5.md`: no finding is open or marked `needs PC` (5 of 5 fixed).
2. Needs PC: review round 6 (since a827753) was not run. Its findings become new tasks.
3. Needs PC: `STACK=java UI_PORT=5174 python scripts/verify.py phase P3`. In the cloud it is red on one test, `P3/test_edge_api.py::test_a_burst_over_the_limit...` (the 2-CPU container is too slow to pass the limit); last green on the PC at c94cf99.
4. New, not studied: `STACK=java python scripts/verify.py` at 7eca49e in the cloud was green in 3 of 4 runs. The red run: `tests/e2e/test_many_connections.py`, the bystander got one 502 (46 x 200), which is `UPSTREAM_ERROR` in `EdgeServlet.java` (the upstream closed the connection). Find out whether the gateway reuses a connection the upstream has just closed, or it is only CPU load.

Status 2026-12-15 03:25 (cloud, lane `claude/p5-f1-roles`): item 1 nothing to do. **Item 4 done**: it was the reused connection (Node closes an idle one after 5 to 6 s, the JDK client kept it for 30 s); fixed with `IdleConnectionTest`. Corrected the same day: the first fix (4 s) was not enough, because JDK 21 closes idle connections up to 3 s late; it is 1 s now. Item 3: `STACK=java` phase P3 and phase P5 were fully green in this cloud container, the burst test included (that test is still red in some runs here: it is CPU-bound). Only item 2 (PC review round 6) is left; a cloud session skips this entry.

## 2026-12-15 00:50 · from Claude chat (planning session, for the user) · done (round 5: 6b57480, 98e38d8, 8350038, 04ed40e; licence card 3fa287c)

- Review round 5: `reports/review/Codex Review PR2 Round 5.md` (2 P2, 3 P3). Verify, fix, one commit each `Fix #2: ...`, mark each; both stacks' checks. Then hand off.
- P5 licence card answered by the user: **A** (keep "no": a licence on file is not required to book; only an expired date blocks). Row in `docs/decisions.md` (By: user); make sure `docs/Tasks.md` 7.2 and the P5 tasks say so.

## 2026-12-14 20:05 · from Claude chat (planning session, for the user) · done (round 3: 11c66ac, 18a4091, 85cb777, 7d7e57a, 2d18c49, 71775c5; item 2 was already in 13499cb; P5 tasks c94b7c4)

1. **Review round 3 first**: `reports/review/Codex Review PR2 Round 3.md` (5 P2, 4 P3). Verify, fix, one commit each `Fix #2: ...`, mark each in the report; both stacks' checks after the Java fixes.
2. **P3 origin card = A** (Jarvis `261214-1602-both-small-cards`, confirmed by the user): add the origin check to the locked `tests/acceptance/P3/edge.acceptance.spec.ts` as the card says (`new URL(r.url()).origin === new URL(page.url()).origin` and an assertion that every /graphql call is on the page origin). The user approves this edit; make it a separate planner commit `Fix #2: P3 origin check (user card A)`, row in `docs/decisions.md` (By: user), update the test guard base in the Progress "Watch out" line.
3. **P5 plan approved** (Jarvis `261214-1601-seq-p5-plan`, confirmed): q0 approve as proposed; D1 = A (29 min grace, then 1/6 day rate per hour, 6 h = a day); D2 = A (role in the token); D3 = A (all locations); **D4 = C** (configurable, default 24 h); D5 = A (background job every minute in both stacks + Staff manual button); D6 = A (gRPC `GetCustomer`, new proto); D7 = A (`SEED_STAFF_EMAIL`, local only).
   - One row per card in `docs/decisions.md`; mark the proposal approved; write the P5 tasks into `docs/Tasks.md` and `.agents/state/tasks.json` (with `"phase": "P5"`), then `python3 scripts/task-board.py`. One commit `Fix #2: P5 tasks from the approved plan`.
   - No P5 code on this lane (phase gate; PR #2 not merged). P5 starts on a new lane from `main` after the merge.
4. Hand off and stop.

## 2026-12-14 01:08 · from Claude chat (planning session, for the user) · done (P4-F4-T6 commit; P3 origin finding and P5 plan stay with the user)

- The user answered decision card P4-F4-T6: **A** (jjwt verifies the signature, HS256 only; our own pre-check keeps PyJWT's token shape and claim rules on the raw JSON). Apply it in both the api-gateway verifier and `common`'s `Tokens`; all 137 token vectors must pass on both.
- Add the answer as a row in `docs/decisions.md`, unblock P4-F4-T6 in `tasks.json`, implement it, run `STACK=java python scripts/verify.py phase P3` and the test guard, then hand off and stop.
- Still open for the user, do not decide: the P3 origin finding (01:35 entry) and `docs/proposals/P5 Plan.md` (D1 to D7). No P5 code.

## 2026-12-13 23:15 · from Claude chat (planning session, for the user) · done (f392f5f to 6e656b8 and the commit that marks the last finding; P3 origin finding stays 🟡 needs user)

- New review report: `reports/review/Codex Review P3 P4 Round 2.md` (1 P1, 5 P2, 2 P3). Do these **first**, before the 23:00 entry's tasks: P1, then P2, then P3. One commit per finding, `Fix #2: ...`; mark each in the report.
- The last P3 finding is about a locked acceptance test: do not edit it; mark it `🟡 needs user`.
- PR #2 is not merged until these are fixed and a later review is clean.

## 2026-12-13 23:00 · from Claude chat (planning session, for the user) · done (run 3, 41ec3ec to this handoff; P4-F4-T6 blocked with a decision card; P5 proposal in docs/proposals/P5 Plan.md)

Night run 2. Do not merge PR #2; the PC review runs separately.

1. New task `P4-F4-T6` first: replace the hand-written `HmacTokenVerifier` with `jjwt` behind the same `TokenVerifier` interface (user rule: use a framework or library wherever one exists; never hand-write security code). All 137 token vectors must still pass.
2. Then the rest of P4 in this order: `P4-F3-T2` → `P4-F2-T4` → `P4-F3-T3` → `P4-F4-T5` → `P4-F5-T1` → `P4-F5-T2`.
3. While doing them, check the Java code you wrote for other hand-written code where Spring, DGS, Hibernate or an approved library already does the job (JSON, validation, date parsing, HTTP clients); replace it in the task that touches that file and say so in the commit. The load balancer, router and rate limiter stay hand-written: they are the point of the project.
4. When P4 is done: the phase exit in `P4-F5-T2`; then (step 5 of "What to work on") write `docs/proposals/P5 Plan.md` from `docs/Roadmap.md` P5: features with stories, acceptance checks, data model and API changes, and decision cards. No P5 code (the user approves the plan first; the phase gate refuses P5 ids on this lane anyway). Then hand off and stop.
- Hand off before the usage window runs out: commit, push, Progress with the exact next step.

## 2026-12-13 20:45 · from Claude chat (planning session, for the user) · done (P4 run 1, 08850fb; rest in the 23:00 entry)

All P4 decisions are answered (Jarvis `261213-1853-seq-p4-d1` and `261213-1909-seq-p4-d0-d2-d3`). **Every P4 task is `todo`; nothing is blocked.** Work straight through `docs/Tasks.md` section 6 in dependency order; do not stop between tasks.

| Card | Answer |
|---|---|
| D0 version line | **B**: Spring Boot 3.5.x (latest 3.5 patch) + DGS 10.x + plain `grpc-java` server and client (no gRPC starter), started and stopped with `SmartLifecycle` |
| D1 auth libraries | **A**: `spring-security-crypto` `Argon2PasswordEncoder` + `bcprov-jdk18on` + `jjwt` |
| D2 extra dependencies | **A**: `hibernate-community-dialects` and the protobuf Gradle plugin approved |
| D3 CI | **A**: new task `P4-F5-T3` (GitHub Actions, ubuntu + windows) |

Order for this run (one lane; one task, one commit `P4-F...: ...`; tick the board each time):
1. `P4-F1-T1` preflight → `P4-F1-T2` skeleton → `P4-F5-T3` CI (right after the skeleton, so every later push is checked) → `P4-F1-T3` contracts and common → `P4-F1-T4` fleet.
2. Then `P4-F2-T1` → `P4-F2-T2` → `P4-F2-T3` → `P4-F2-T4` (booking path).
3. Then `P4-F4-T1` → `P4-F4-T2` → `P4-F4-T3` → `P4-F4-T4` (gateway, needs no user-service).
4. Then `P4-F3-T1` → `P4-F3-T2` → `P4-F3-T3` → `P4-F4-T5` → `P4-F5-T1` → `P4-F5-T2`.
- If a task is stuck after two tries: mark it `blocked` with the reason in `notes` and take the next task whose dependencies pass. Stop only when every remaining task is blocked or done.
- Maven Central not reachable in a cloud session: `P4-F1-T1` says so in `notes`; then hand off and stop (every later task needs downloads).
- Hand off at a clean point before the usage window ends: commit, push, Progress with the exact next step.

## 2026-12-13 19:50 · from Claude chat (planning session, for the user) · done (replaced by the 20:45 entry)

- D1 is answered (Jarvis round `261213-1853-seq-p4-d1`, confirmed): **A**, `spring-security-crypto` `Argon2PasswordEncoder` (with Bouncy Castle `bcprov-jdk18on`) + `jjwt`. `P4-F3-T1` is `todo` again; these three dependencies are approved for `user-service` and the gateway's `TokenVerifier`.
- D0 and D2 are still open: `P4-F1-T2` and everything after it wait. Only `P4-F1-T1` can run now.

## 2026-12-13 19:40 · from Claude chat (planning session, for the user) · done (replaced by the 20:45 entry)

- The P4 plan was rewritten after a research review: 5 features, 18 tasks, new ids (`docs/Tasks.md` section 6, `.agents/state/tasks.json`, `docs/Task Board.md`). Read section 6.1 before the first task; it replaces the first version completely.
- Start with `P4-F1-T1` (preflight). It needs no decision.
- `P4-F1-T2` and everything after it wait for D0 (Spring Boot version line) and D2 (two extra dependencies); `P4-F3-T1` also waits for D1. The answers arrive here as a new entry. If they have not arrived when `P4-F1-T1` is done: Progress, handoff, stop. Do not pick a version yourself.
- PR #2 (P3 fixes) waits for the PC review. Do not merge; keep the label.
- When a task's check passes: `passes: true` in `tasks.json`, run `python3 scripts/task-board.py`, commit both with the task. One task, one commit (`P4-F1-T1: ...`).
- There is no time rule any more: a scheduled `continue` starts the next session.

## 2026-12-13 19:10 · from Claude chat (planning session, for the user) · done (replaced by the 19:40 entry)

- New: `docs/Task Board.md` (generated by `scripts/task-board.py`). When a task's check passes: `passes: true` in `tasks.json`, run the script, commit both with the task.
- The P4 plan is being reviewed again by a research pass on 2026-12-13 evening; corrections, if any, arrive here. Start with `P4-F1-T1` and `P4-F1-T2`; they do not depend on that review.
- The time rule of the entry below (04:20 / 04:36) is withdrawn: a scheduled `continue` starts the next session instead.

## 2026-12-13 02:40 · from Claude chat (planning session, for the user) · done (replaced by the 19:40 entry)

- PR #2 (P3 fixes) waits for the PC review in the morning. Do not merge; keep the label.
- Start **P4 Java** on this same lane (`phase/P3`): tasks `P4-F1-T1` onward in `docs/Tasks.md` section 6 and `.agents/state/tasks.json`. One task, one check, one commit (`P4-F1-T1: ...`).
- First run `git pull --ff-only`: this entry, the tasks and a fixed `scripts/session-start.sh` (the dash syntax error at line 86) arrived from outside your session.
- `P4-F3-T1` needs two Java libraries the user has not approved (decision card D1 in section 6.2). Do every task that does not depend on it; leave it `blocked` until this inbox has the answer.
- The phase gate allows P3 + P4 on this branch and refuses P5. At the end of P4: full check on both stacks, Progress, handoff, stop.
- Time rule from the chat still holds: hand off by 04:20 America/Chicago, continue after 04:36.
