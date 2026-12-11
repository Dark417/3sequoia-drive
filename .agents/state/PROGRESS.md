# Progress

> Handoff file for agents. Read this first in every session; update it before you stop. Keep it under 60 lines.

## Now

- **Phase**: P1 (booking). Planned 2026-12-10 (Dev Loop step 1 done); the user said "start coding", task list reviewed after the fact.
- **Branch**: `phase/P1` (local, from `main`).
- **Last task**: P1-11 (eval round 1, backend S3: no docs routes on fleet, canonical ids, RFC 3339 DateTime input), done 2026-12-10.
- **Next**: evaluator round 2.
- **Specs**: `docs/Tasks.md` section 3; design in `docs/Design Doc.md` section 4.
  Contracts: `contracts/graphql/{fleet,booking}.graphqls`, `contracts/proto/fleet/v1/fleet.proto`.
  Acceptance tests: `tests/acceptance/P1/` (locked; 31 API + 6 browser, all passing since P1-6).
- **Python env**: `.venv` at the repo root, `pip install -e "2python[dev]"`. Use `.venv/Scripts/python` on Windows.

## P0: built, verified on Windows, review folded into P1

- `python scripts/verify.py phase P0` printed `VERIFY OK` on Windows on 2026-12-10 (before the P1 contract change).
- Playtester and evaluator for P0 run together with P1's (user's choice, 2026-12-10).
- Still open for the user: use the browse page for a few minutes (`python scripts/dev.py`, `http://localhost:5173`).

## Open questions for the user

0. Daylight saving: a 9:00-to-9:00 rental across the autumn clock change is 73 hours, so it is charged 4 days (Design Doc 4.5, A6). Keep, or count calendar days in the branch's time zone?
1. Assumptions A1 to A7 in `docs/Requirements.md` section 5, above all A3 (Python first, Java catches up in P4).
2. Two requirements docs exist: `docs/Requirements.md` (cloud, in use) and `docs/requirements-local-draft.md` (earlier local draft). Merge or drop the draft?

## Decisions made by agents (newest first)

- 2026-12-10 (P1-11): `parse_datetime` is one `fullmatch` regex (ASCII, so no trailing newline or full-width digits) then `fromisoformat` for calendar checks; fraction beyond 6 digits is dropped, microseconds kept (callers cut to seconds). Error text kept as `expected ISO-8601 with an offset` (Tasks.md quotes it). `parse_id` is `fullmatch(0|[1-9][0-9]*)` and <= 2^63-1; fleet docs/redoc/openapi off. e2e doc-route test is skipped for STACK=java.
- 2026-12-10 (P1-10): detail page treats a URL time as bad unless it is RFC 3339 with an offset and `Date.parse` reads it (`isInstant`); V8 accepts `02-30`, so that case still goes to the backend (`INVALID_DATES` text). `ErrorBoundary` in `App.tsx` is keyed by route, so navigating clears it. `TripsPage` takes `now` once on mount for `canCancel` (pickup strictly after now). `timezone.spec.ts` cancels confirmed bookings with pickup `2042-06-1*` through `/graphql` before it runs.
- 2026-12-10 (P1-9): `sequoia_common/ids.py` `parse_id` (digits, <= 2^63-1, else None) is used by fleet GraphQL and gRPC. `parse_datetime` raises only `ValueError('Invalid DateTime: expected ISO-8601 with an offset')`; the scalar's `parse_value` turns it into a `GraphQLError` with `extensions.code=INVALID_DATES`, and the gateway keeps it. booking: `FleetUnreachableError` (UNAVAILABLE, DEADLINE_EXCEEDED only) says `not reachable`; other fleet failures say `unexpected answer`, no code. Detail page maps `VEHICLE_NOT_FOUND`, `INVALID_DATES`, `PICKUP_IN_PAST`, `RENTAL_TOO_LONG` to fixed texts. Planner to extend the INVALID_DATES comment in `contracts/graphql/booking.graphqls` (malformed DateTime too).
- 2026-12-10 (P1-8): `format.ts` has `formatInstant`/`formatRange` (Intl, browser zone; U+202F before AM/PM is turned into a plain space so `9:00 AM` matches) and `validateDates(pickup, return, now)` (backend order; `pickup < now` fails, exactly 30 days is fine). Browse shows `date-hint` for one date only (list stays, request has no dates); `date-error` carries the first failing text. `detail-dates` shows before reserving, `confirmation-dates` after. "See my trips" is styled by `.confirmation a` (green-dark, bold, no underline). Regression test: `tests/e2e/timezone.spec.ts` (America/Chicago, fixed 2042-06-10 since P1-10).
- 2026-12-10 (P1-7): `invariants.py` reads `reservations` (the one demo customer sees all) and checks I1 to I5; I2 tries each location, each class present, up to 10 reservation windows and one random window; I5 looks up at most 200 cancelled reservations. I4 recomputes from each reservation's own `dailyRateCents`. Pure `check_*` functions are unit-tested in `2python/tests/unit/test_probe_invariants.py` (runs in `verify.py logic`). `double_booking.py` exits 1 unless exactly 1 booking wins and the rest are `VEHICLE_UNAVAILABLE`, or if an invariant fails; default vehicle is the first listed.
- 2026-12-10 (P1-6): `TripsPage` loads `reservations` once on mount (server order, newest first) and updates the row in place from the `cancelReservation` result. A failed cancel shows `Could not cancel this trip.` in that row only. Dates are shown as `YYYY-MM-DD HH:MM UTC`. A failed list load shows an error notice; empty list shows `trips-empty`.
- 2026-12-10 (P1-5): `App.tsx` owns the header (h1, `nav-browse`, `nav-trips`) and `<main>`; `BrowsePage` renders only filters and grid. Browse dates live in page state, so they reset when you leave the page (they travel to the detail page in the hash). Date inputs with only one value set request without dates. With `date-error` the request is skipped and the list is hidden. Detail with dates fetches `vehicle` and `quote` in one request; a quote error (INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG) shows in `detail-error` instead of the vehicle. After reserve, the same page swaps to the confirmation block. `gql` throws `ApiError` with `.code`.

- 2026-12-10 (P1-4): `dev.py` services may carry a `prepare` command; for the gateway it is `node compose.mjs`, run before each start with `FLEET_URL`/`BOOKING_URL` taken from the ports. `compose.mjs` defaults those to 9083/9084 when unset. `dev.py` exits early if `graphql-gateway/node_modules` is missing. `graphql-gateway/.gitignore` holds `supergraph.graphql`. Gateway smoke test lives in `tests/e2e/test_smoke.py`.
- 2026-12-10 (P1-3): GetVehicle `INVALID_ARGUMENT` (malformed id like `abc` or empty) maps to `VEHICLE_NOT_FOUND`. Input times are cut to whole seconds before validation, so the hold, the row and the output agree. fleet unreachable: GraphQL error without `extensions.code`. Step 6 failure: best-effort `ReleaseHold`, then the original error. A failed `ReleaseHold` after a committed cancel is logged and the cancel still succeeds (orphan hold, known issue). Cancel is a conditional `UPDATE ... WHERE status='CONFIRMED'`. booking disables FastAPI docs/OpenAPI (all paths but `/graphql`, `/healthz` are 404). `UtcDateTime` now lives in `sequoia_common/db_types.py`. Code collisions are retried 5 times.
- 2026-12-10 (P1-2): gRPC binds `127.0.0.1:<port>` then `[::1]:<port>` explicitly (`start_grpc_server`, port 0 allowed, returns the port); a missing IPv6 loopback is tolerated. Malformed `vehicle_id`, empty `reservation_id`, bad or offset-less time, `end_at <= start_at` all give INVALID_ARGUMENT. `gen_proto.generate()` runs at the start of `verify.py` and in `start_stack`; it wipes and rebuilds `2python/sequoia_proto/` and rewrites the `_pb2_grpc` import. The `stub` and `fleet_channel` fixtures now live in `2python/tests/unit/conftest.py`.
- 2026-12-10 (P1-1): `BEGIN IMMEDIATE` only for transactions that pass `db.IMMEDIATE` (create_hold); reads use plain `BEGIN`. Times stored via `UtcDateTime` (naive UTC in SQLite, aware in Python). Same `reservation_id` with different arguments raises `HoldOverlapError`; `end_at <= start_at` raises `ValueError` (P1-2 maps it to INVALID_ARGUMENT). Booking must reuse `SCALAR_MAP` from `sequoia_common.scalars`.
- 2026-12-10 (planner, P1): validation order is local checks first (INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG), then VEHICLE_NOT_FOUND, then VEHICLE_UNAVAILABLE.
- 2026-12-10 (planner, P1): generated gRPC code is not committed; `scripts/gen_proto.py` writes `2python/sequoia_proto/`.
- 2026-12-10 (planner, P1): UI uses hash routes (`#/`, `#/vehicles/<id>`, `#/trips`), no router library.
- 2026-12-10 (planner, P1): acceptance tests book random far-future windows, so they pass against a stack that already has data.

- 2026-12-10 (planner): the seed lives in `contracts/seed/fleet.json`, shared by both stacks, so black-box tests see the same data.
- 2026-12-10 (planner): acceptance and e2e tests are black box at the repo root (`tests/`), selected by `STACK=python|java`.
- 2026-12-10 (planner): check commands are Python scripts (`scripts/verify.py`, `scripts/dev.py`), not shell, so they run on Windows.

## Known issues

- F6 (playtest, not fixed): after a confirmation, reload or Forward on the detail URL shows `Reserve` again; clicking gives "just booked", data stays correct.
- Orphan holds (a crash between `CreateHold` and the reservation insert, or a failed `ReleaseHold` after cancel) are not swept in P1; see Design Doc 4.4.
- Windows: a stale Vite or service on 9081/9083/9084/50063/5173 is silently reused by `dev.py`; check `netstat` before trusting a run.
- `scripts/dev.py` Ctrl+C in an interactive Windows terminal is still unchecked (the context-manager exit path is verified).
- `verify.py` has no type check for Python (spec only asks pytest).
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here.
