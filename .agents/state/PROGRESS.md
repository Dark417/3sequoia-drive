# Progress

> Handoff file for agents. Read this first in every session; update it before you stop. Keep it under 60 lines.

## READY: P1 booking waits for the user's 10 minutes (2026-12-10)

- **Start**: `.venv/Scripts/python scripts/dev.py`, then open `http://localhost:5173`. First time only: `cd ui-web && npm install`, `cd graphql-gateway && npm install`.
  - Before starting, make sure nothing listens on 9081, 9083, 9084, 50063, 5173 (`dev.py` reuses stale servers).
  - Trips shows about 48 test bookings left by the checks; remove the folder `2python/.data` for an empty start.
- **What P1 added**: pick dates and see only free cars; detail page with specs, address and quote; reserve and get a code `SQ-XXXXXX`; My trips with location; cancel before pickup. Behind it: `booking-service`, gRPC hold in `fleet-service`, Hive Gateway.
- **Checked**: `verify.py phase P1` `VERIFY OK` at `b8bc5c2` (135 unit, 15 UI unit, 33 + 2 e2e, P0 16 + 6, P1 31 + 11, none skipped). Playtest round 2 PASS, evaluator round 2 PASS (`reports/playtest/261210-1852/`, `reports/eval/P1.md`). 60 identical requests: 1 booking.
- **Five yes/no questions**
  1. With dates chosen, does the list show what you expect, and is the quote on the detail page the number you would work out yourself?
  2. Is reserve, confirmation, My trips clear without anyone explaining it?
  3. After you cancel, is the car back in the list for the same dates?
  4. Are the messages for reversed dates, a past pickup and more than 30 days clear enough?
  5. Times are shown in your browser's time zone. Is that what you want (not the branch's local time)?

## Now

- **Phase**: P1 built and reviewed. All tasks P1-1 to P1-11 `done`. P0 review was folded in: P0 PASS (eval round 1).
- **Branch**: `phase/P1`, local only (nothing pushed since `e506d29`; `main` is also ahead of `origin/main`).
- **Next**: the user tries it and answers the questions; feedback becomes failing tests, then fixes. Then retro (Dev Loop step 6), merge `phase/P1` into `main` (needs the user's word), plan P2.
- **Specs**: `docs/Tasks.md` section 3; design `docs/Design Doc.md` section 4; contracts `contracts/graphql/{fleet,booking}.graphqls`, `contracts/proto/fleet/v1/fleet.proto`; acceptance `tests/acceptance/P1/` (locked).
- **Python env**: `.venv` at the repo root, `pip install -e "2python[dev]"`. Use `.venv/Scripts/python` on Windows.

## Open questions for the user

0. Daylight saving: 9:00 to 9:00 across the autumn clock change is 73 h, charged 4 days; 30 calendar days across it is 721 h, refused as over 30 days (Design Doc 4.5, A6). Keep, or count calendar days in the branch's time zone? Decide before P7 pricing and P4 Java parity.
1. Assumptions A1 to A7 in `docs/Requirements.md` section 5, above all A3 (Python first, Java catches up in P4).
2. Two requirements docs: `docs/Requirements.md` (in use) and `docs/requirements-local-draft.md` (earlier local draft). Merge or drop the draft?
3. Retro proposals (not written anywhere until confirmed): a) contract edits always in their own planner commit; b) subagents must stop the `dev.py` they start, and `dev.py` should refuse a port that is already taken; c) the planner checks every Requirements row against the testid table before locking acceptance tests.

## Decisions made by agents (newest first; details in each task's commit message and `.agents/rules/memory.md`)

- 2026-12-10 (P1-11): `parse_datetime` = one ASCII `fullmatch` regex, then `fromisoformat`; `parse_id` = `0|[1-9][0-9]*`, at most 2^63-1; fleet docs routes off.
- 2026-12-10 (P1-10): detail page checks URL times with `isInstant`; `ErrorBoundary` keyed by route; `TripsPage` takes `now` once on mount; `timezone.spec.ts` cancels confirmed bookings with pickup `2042-06-1*` before it runs.
- 2026-12-10 (P1-9): fleet unreachable (UNAVAILABLE, DEADLINE_EXCEEDED) is an error without a code, never a business code.
- 2026-12-10 (P1-8): UI shows times through `Intl` in the browser zone; `validateDates` mirrors the backend order.
- 2026-12-10 (P1-3): times are cut to whole seconds before validation; cancel is a conditional `UPDATE ... WHERE status='CONFIRMED'`, then best-effort `ReleaseHold`.
- 2026-12-10 (P1-2): gRPC binds `127.0.0.1` and `[::1]`; `gen_proto.generate()` rebuilds the git-ignored `2python/sequoia_proto/`.
- 2026-12-10 (P1-1): `BEGIN IMMEDIATE` only for `create_hold` (`db.IMMEDIATE`); same `reservation_id` with other arguments raises `HoldOverlapError`.
- 2026-12-10 (planner): local checks first (INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG), then VEHICLE_NOT_FOUND, then VEHICLE_UNAVAILABLE; hash routes, no router library; seed in `contracts/seed/fleet.json`; black-box tests at the repo root, selected by `STACK`.

## Known issues (all S3 or lower; none blocks P1)

- F6: after a confirmation, reload or Forward on the detail URL shows `Reserve` again; clicking says "just booked", data stays correct.
- N1: a hand-edited URL date the backend refuses (Feb 30, 10 fraction digits) shows "Return must be after pickup."
- N2: Cancel stays visible if pickup passes while My trips is open; the click says "Could not cancel this trip."
- N3: Reserve after pickup has passed says "Please try again", though a retry can never work.
- Eval round 2: DateTime offset range not pinned (`+23:59` accepted; Java stops at 18:00); served `DateTime` description differs in wording from the contract; `timezone.spec.ts` cancels bookings it did not create; `INVALID_MESSAGE` still says ISO-8601.
- Orphan holds (crash between `CreateHold` and the insert, or a failed `ReleaseHold`) are not swept in P1; Design Doc 4.4.
- Not exercised: the `ErrorBoundary` fallback; `dev.py` Ctrl+C in an interactive Windows terminal; fleet down with the UI open; browsers other than Chromium.
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here. `verify.py` has no Python type check.
