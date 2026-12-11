# Progress

> Handoff file for agents. Read this first in every session; update it before you stop. Keep it under 60 lines.

## READY: P1 booking waits for the user's 10 minutes (2026-12-10)

- **Start**: `.venv/Scripts/python scripts/dev.py`, then open `http://localhost:5173`. First time only: `cd ui-web && npm install`, `cd graphql-gateway && npm install`.
  - `dev.py` stops with a message if something already answers on its ports; stop that process first (or `SEQUOIA_REUSE=1`).
  - Trips shows about 48 test bookings left by the checks; remove the folder `2python/.data` for an empty start.
- **What P1 added**: pick dates and see only free cars; detail page with specs, address and quote; reserve and get a code `SQ-XXXXXX`; My trips with location; cancel before pickup. Behind it: `booking-service`, gRPC hold in `fleet-service`, Hive Gateway.
- **Checked**: `verify.py phase P1` `VERIFY OK` after P1-13 and the `dev.py` change (148 unit, 18 UI unit, 40 + 5 e2e, P0 16 + 6, P1 31 + 11, none skipped). Playtest round 2 PASS, evaluator round 2 PASS (`reports/playtest/261210-1852/`, `reports/eval/P1.md`). 60 identical requests: 1 booking.
- **Five yes/no questions**
  1. With dates chosen, does the list show what you expect, and is the quote on the detail page the number you would work out yourself?
  2. Is reserve, confirmation, My trips clear without anyone explaining it?
  3. After you cancel, is the car back in the list for the same dates?
  4. Are the messages for reversed dates, a past pickup and more than 30 days clear enough?
  5. Times are shown in your browser's time zone. Is that what you want (not the branch's local time)?

## Now

- **Phase**: P1 done (P1-1 to P1-13, playtest and evaluator round 2 PASS, S3 from round 2 fixed), merged into local `main` on 2026-12-10. P2 (accounts) is next.
- **Branch**: work on `phase/P2` from `main`. Nothing pushed since `e506d29` (the user chose: merge locally, no push).
- **Last task**: P2-7 done (375 px header, logout across tabs, token shape check, `next` never login/register; `verify.py phase P2` VERIFY OK twice). Before it: P2-8, P2-6. **Next task**: the P2 playtest (round 2). Earlier: P2-1 to P2-5 (`user_service`, auth in `ui-web/src/auth.ts`); the user's 10 minutes with P1 can happen any time.
- **Specs**: `docs/Tasks.md` section 3; design `docs/Design Doc.md` section 4; contracts `contracts/graphql/{fleet,booking}.graphqls`, `contracts/proto/fleet/v1/fleet.proto`; acceptance `tests/acceptance/P1/` (locked).
- **Python env**: `.venv` at the repo root, `pip install -e "2python[dev]"`. Use `.venv/Scripts/python` on Windows.

## Open questions for the user

1. Assumptions A1 to A7 in `docs/Requirements.md` section 5, above all A3 (Python first, Java catches up in P4).
2. Two requirements docs: `docs/Requirements.md` (in use) and `docs/requirements-local-draft.md` (earlier local draft). Merge or drop the draft?

## Decisions by the user (2026-12-10, Jarvis Decide and chat)

- P2 uses `argon2-cffi` and `PyJWT`. Rental days stay real hours across clock changes. Three retro rules written (Dev Loop step 1, implementer rules). Merge P1 into local `main`, no push.

## Decisions made by agents (newest first; details in each task's commit message and `.agents/rules/memory.md`)
- 2026-12-10 (P2-7): `auth.ts` validates the token shape (`isTokenShape`) when reading storage (load and `storage` event), so a bad token is removed with no request; App asks `me` whenever a token has no email (covers another tab signing in); a signed-in user on `#/login` or `#/register` is replaced to `next` or `#/`.
- 2026-12-10 (P2-8): `verify_token` itself returns None unless `sub` passes `parse_id` (so both services agree); gateway `cors: false` (Yoga option, `false` is in its type); e2e `test_cors.py` checks POST and OPTIONS with a foreign Origin.
- 2026-12-10 (P2-6): probe `check_i5` takes an optional pooled list (another account's live booking can hold the car); `invariants.run` registers 3 accounts plus the shared `sign_in()` account; booking-service is reached directly at gateway port + 3.
- 2026-12-10 (P2-5): `customer_id` (token `sub` or None) is computed in `get_context`; `signed_in(info)` is the first line of the 4 protected resolvers; cancel's UPDATE is `_cancel_confirmed(..., customer_id)`; `_entities` for Reservation is scoped too (null when signed out). AuthPage now follows the `next` in the URL at login completion, not at submit (fixed the P2 browser flake: My trips clicked during a slow first login was overridden). Malformed DateTime still gives INVALID_DATES before UNAUTHENTICATED (scalar coercion runs before resolvers).

- 2026-12-10 (P2-4): session lives in `ui-web/src/auth.ts` (module store + `useSyncExternalStore`); `next` goes through `safeNext` (`#/` prefix only); signed-out `#/trips` is replaced by `#/login?next=%23%2Ftrips`; logout sets the hash to `#/` before clearing the token; e2e specs that book now sign in with `tests/e2e/auth-helper.ts`.
- 2026-12-10 (P2-3): `fromClientToSubgraphs` returns `authorization: header || null`; Hive skips null values, so no empty header is sent. 5173 is held by another project: run with `UI_PORT=5174`.
- 2026-12-10 (P2-2): `me` and `User.resolve_reference` accept only all-digit ids (else null); `register` hashes in `anyio.to_thread` and relies on the unique constraint; dev.py passes the same `JWT_SECRET` (env or `token_hex(32)`) to user and booking.
- 2026-12-10 (P2-1): `verify_token` turns PyJWT's own exp check off and compares `exp` with the passed `now` (needs int `exp`, non-empty string `sub`); `bearer` accepts exactly `Bearer <one token>`; `load_secret` raises `RuntimeError`.
- 2026-12-10 (P1-13): offset limit is checked in `parse_datetime` (hours*60+minutes <= 1080, minutes <= 59); the served `DateTime` description is the contract text copied verbatim.
- 2026-12-10 (P1-12): `INVALID_DATES` text depends on a local order check (`dateErrorText`), same table for quote and reserve; CANNOT_CANCEL hides Cancel for that row only.
- 2026-12-10 (P1-11): `parse_datetime` = one ASCII `fullmatch` regex, then `fromisoformat`; `parse_id` = `0|[1-9][0-9]*`, at most 2^63-1; fleet docs routes off.
- 2026-12-10 (P1-10): detail page checks URL times with `isInstant`; `ErrorBoundary` keyed by route; `TripsPage` takes `now` once on mount; `timezone.spec.ts` cancels confirmed bookings with pickup `2042-06-1*` before it runs.
- 2026-12-10 (P1-9): fleet unreachable (UNAVAILABLE, DEADLINE_EXCEEDED) is an error without a code, never a business code.
- 2026-12-10 (P1-8): UI shows times through `Intl` in the browser zone; `validateDates` mirrors the backend order.
- 2026-12-10 (P1-3, P1-2): times cut to whole seconds before validation; cancel is a conditional `UPDATE`, then best-effort `ReleaseHold`; gRPC binds `127.0.0.1` and `[::1]`.
- 2026-12-10 (P1-1): `BEGIN IMMEDIATE` only for `create_hold` (`db.IMMEDIATE`); same `reservation_id` with other arguments raises `HoldOverlapError`.
- 2026-12-10 (planner): local checks first (INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG), then VEHICLE_NOT_FOUND, then VEHICLE_UNAVAILABLE; hash routes, no router library; seed in `contracts/seed/fleet.json`; black-box tests at the repo root, selected by `STACK`.

## Known issues (all S3 or lower; none blocks P1)

- F6: after a confirmation, reload or Forward on the detail URL shows `Reserve` again; clicking says "just booked", data stays correct.
- Orphan holds (crash between `CreateHold` and the insert, or a failed `ReleaseHold`) are not swept in P1; Design Doc 4.4.
- Not exercised: the `ErrorBoundary` fallback; `dev.py` Ctrl+C in an interactive Windows terminal; fleet down with the UI open; browsers other than Chromium.
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here. `verify.py` has no Python type check.
