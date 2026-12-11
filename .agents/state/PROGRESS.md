# Progress

> Handoff file for agents. Read this first in every session; update it before you stop. Keep it under 60 lines.

## READY: P1 booking and P2 accounts wait for the user's 10 minutes (2026-12-10)

- **Start**: `.venv/Scripts/python scripts/dev.py`, then open `http://localhost:5173`. First time only: `cd ui-web && npm install`, `cd graphql-gateway && npm install`, `.venv/Scripts/python -m pip install -e "2python[dev]"`.
  - If another project holds 5173: `UI_PORT=5174` in front (PowerShell: `$env:UI_PORT=5174`), and open port 5174. `dev.py` stops with a message when a port is taken.
  - Each start of `dev.py` makes a new signing key, so you log in again after a restart. For an empty start remove the folder `2python/.data`.
- **What P1 added**: dates and availability, detail page with quote, reserve (`SQ-XXXXXX`), My trips, cancel before pickup.
- **What P2 added**: Create account, Log in, Log out; Reserve and My trips ask you to sign in and bring you back; each person sees and cancels only their own trips. Behind it: `user-service`, Argon2id password hashes, 24-hour JWT, gateway forwards the header.
- **Checked**: `verify.py phase P2` `VERIFY OK` at `b46a9d8` (271 unit, 27 UI unit, 46 + 11 e2e, P0 16 + 6, P1 31 + 11, P2 56 + 10, none skipped). P2 playtest round 2 PASS, evaluator PASS (`reports/playtest/261210-2223/`, `reports/eval/P2.md`); P1 the same (`reports/eval/P1.md`).
- **Yes/no questions**
  1. P1: with dates chosen, is the list what you expect, and is the quote the number you would work out yourself?
  2. P1: after you cancel, is the car back in the list for the same dates? Are the date error messages clear?
  3. P2: create an account, reserve, log out, log in again: are your trips still there, and is the path clear without explanation?
  4. P2: open a second account (a private window): can it see anything of the first one?
  5. Times are shown in your browser's time zone, and a restart of the stack signs you out. Are both acceptable for now?

## Now

- **Phase**: P3 (edge: `api-gateway`, rate limit) planned 2026-12-10. P1 and P2 are merged into local `main`; their READY block above still waits for the user's 10 minutes.
- **Branch**: `phase/P3` from `main`, local only. Nothing pushed since `e506d29` (user's choice: merge locally, no push).
- **Next**: task loop P3-1 to P3-6 (`docs/Tasks.md` section 5, design `docs/Design Doc.md` 4.9), then playtester and evaluator. User decisions for P3 (Jarvis Decide, confirmed): `httpx` at runtime; `RedisCounterStore` in P8; `local-cache` speaks HTTP + JSON.
- **Specs**: `docs/Tasks.md` sections 3 (P1) and 4 (P2); design `docs/Design Doc.md` section 4; contracts `contracts/graphql/{fleet,booking,user}.graphqls`, `contracts/proto/fleet/v1/fleet.proto`; acceptance `tests/acceptance/P<n>/` (locked).
- **Python env**: `.venv` at the repo root, `pip install -e "2python[dev]"`. Use `.venv/Scripts/python` on Windows. Run checks with `UI_PORT=5174` while another project holds 5173.

## Open questions for the user

1. Assumptions A1 to A7 in `docs/Requirements.md` section 5, above all A3 (Python first, Java catches up in P4).
2. Two requirements docs: `docs/Requirements.md` (in use) and `docs/requirements-local-draft.md` (earlier local draft). Merge or drop the draft?

## Decisions by the user (2026-12-10, Jarvis Decide and chat)

- P2 uses `argon2-cffi` and `PyJWT`. Rental days stay real hours across clock changes. Three retro rules written (Dev Loop step 1, implementer rules). Merge P1 into local `main`, no push.

## Decisions made by agents (newest first; details in each task's commit message and `.agents/rules/memory.md`)
- 2026-12-11 (P3-8): F2, F3, F4, F7 fixed; playtester round 2 next. F2: `handle` answers 413 PAYLOAD_TOO_LARGE when a plain-digit `Content-Length` is over 102400, before reading the body (other values fall through to the stream check). F3: the catch-all route has `methods=None`, so TRACE, CONNECT and made-up methods reach the RouteMatcher and get the same 404 NOT_FOUND body; HEAD already did. F4: `parse_id` rejects strings longer than 19 chars before `int()` (4301+ digits used to raise ValueError). F7: `login` returns INVALID_CREDENTIALS at once when `normalize_email` fails (no counter, no Argon2). Not covered: request lines that never reach the app (`POST *`, absolute-form). First full verify run had one P1 browser flake ('Vehicle not found.'), second run VERIFY OK.
- 2026-12-11 (P3-7): F1 fixed; P3-8 next. `LocalCacheCounterStore(base_url, client, clock=time.monotonic)` cools down `COOL_DOWN_S = 5.0` after a failure: calls inside it return allow without a request; the per-call timeout stays 1 s; the ERROR log is still at most every 10 s. Manual: local-cache stopped, 20 `{ __typename }` via 9080 = first 1.04 s, other 19 all under 15 ms; after restart login limit applied again (10 x INVALID_CREDENTIALS, then RATE_LIMITED). Design Doc 4.9 updated.
- 2026-12-11 (P3-6): P3 task loop done; playtester and evaluator next. Vite proxy default and dev.py `GRAPHQL_TARGET` are `api-gateway` 9080. `gql()` throws `ApiError(status=429, code RATE_LIMITED)` on HTTP 429; `failureText(e, fallback)` in `ui-web/src/graphql.ts` swaps in the too-many-requests text on every page; `loginErrorText('RATE_LIMITED')` gives the attempts text. `verify.py phase P<n>=3+` runs `probes/failover.run(stack)` after the acceptance tests. Probes `rate_limit.py` (burst 400: 200 x 200, 200 x 429, recovery 0.5 s) and `latency.py` (p95 about 14 ms) are for the playtester. No existing test tripped a limit.
- 2026-12-11 (P3-5): login limit done; P3-6 next. Default `policies.json` now lives in `sequoia_common/` (`DEFAULT_POLICY_FILE` in `sequoia_common/ratelimit.py`; `api_gateway.policy` re-exports it); `GATEWAY_RL_POLICY_FILE` overrides it for both services (user-service reads it once at start-up, no watching). `user_service.main.build_login_store(client)` picks `LocalCacheCounterStore` if `LOCAL_CACHE_URL` is set, else an in-process store; unit tests swap `app.state.login_store`. The sniffio guard is `sequoia_common.compat.remember_missing_sniffio()`, called before `import httpx` in both mains. Note: login mutation aliases stop at the first error, so one request with wrong passwords spends only 1 attempt.
- 2026-12-11 (P3-4): rate limit at the edge done; P3-5 next. Policy JSON is `{"<name>": {"sustained_limit", "window_seconds", "burst_limit"}}`; `sequoia_common.ratelimit.load_policy_file(path)` / `parse_policies(text)` parse it (P3-5 reuses them). Default file `api_gateway/policies.json` (package data; `GATEWAY_RL_POLICY_FILE` overrides). `FilePolicyAdapter(path, required=...)` polls in a daemon thread, rejects a file missing a required name. `Edge` gained `store`, `policies`, `policy_source`; `token_subject()` gives the `sub`, `upstream_headers(request, sub)`. Perf: httpcore 1.0.9 does `import sniffio` on every pool lock and sniffio is not installed, so each failed import rescanned sys.path; `api_gateway/main.py` sets `sys.modules["sniffio"] = None` when it is missing (edge ~70 -> ~200 req/s; the burst acceptance test needs > 100/s). user-service (P3-5) uses httpx too: same fix or add `sniffio` as a dependency (user decision).
- 2026-12-10 (P3-3): `api_gateway` done; P3-4 next. Handler `main.handle` reads `app.state.edge` (`Edge`: router, balancer, shared client, secret); `build_edge()` is the one `[SWITCH]` binding; `create_app(edge)` for tests (no lifespan under ASGITransport: call `balancer.check_once()` yourself). Upstream dropped after sending = 502 `UPSTREAM_ERROR`; connect timeout 2 s, read 10 s. `start_stack` yields a `Stack` (`stop(name)`, `start(name)`); replica B is `graphql-gateway-b` (9085), edge is `api-gateway` (9080). ui-web still on 9081 until P3-6.
- 2026-12-10 (P3-1): `sequoia_common/ratelimit.py` done; P3-2 next. Later stores reuse the contract by subclassing `RateLimitStoreContract` (`from ratelimit_contract import RateLimitStoreContract`) in a `Test...` class with fixtures `store` and `advance(ms)`. `Rule` raises `ValueError` on non-positive values; `InProcessCounterStore` uses a `threading.Lock` (no await inside); idle keys are swept every `len(keys)` calls.
- 2026-12-10 (P2-9): `auth.ts` session has `failed`; Reserve is disabled while a token has no email; `me` network error shows `Signed in` and retries after 5 s; AuthPage drops a response if the token changed since submit; login, register and Reserve-to-login use `location.replace`; `gql()` clears only if the token it sent is still current.
- 2026-12-10 (P2-10): all three services use `sequoia_common.gql.Schema` (overrides `process_errors`): a `GraphQLError` with `extensions.code` logs `business error <CODE> on <field>` at INFO (logger `sequoia.graphql`), anything else keeps the traceback; `verify_token` also needs int `iat`.
- 2026-12-10 (P2-7): `auth.ts` validates the token shape (`isTokenShape`) when reading storage (load and `storage` event), so a bad token is removed with no request; App asks `me` whenever a token has no email (covers another tab signing in); a signed-in user on `#/login` or `#/register` is replaced to `next` or `#/`.
- 2026-12-10 (P2-8): `verify_token` itself returns None unless `sub` passes `parse_id` (so both services agree); gateway `cors: false` (Yoga option, `false` is in its type); e2e `test_cors.py` checks POST and OPTIONS with a foreign Origin.
- 2026-12-10 (P2-6): probe `check_i5` takes an optional pooled list (another account's live booking can hold the car); `invariants.run` registers 3 accounts plus the shared `sign_in()` account; booking-service is reached directly at gateway port + 3.
- 2026-12-10 (P2-5): `customer_id` (token `sub` or None) is computed in `get_context`; `signed_in(info)` is the first line of the 4 protected resolvers; cancel's UPDATE is `_cancel_confirmed(..., customer_id)`; `_entities` for Reservation is scoped too (null when signed out). AuthPage now follows the `next` in the URL at login completion, not at submit (fixed the P2 browser flake: My trips clicked during a slow first login was overridden). Malformed DateTime still gives INVALID_DATES before UNAUTHENTICATED (scalar coercion runs before resolvers).
- 2026-12-10 (P2-4): session lives in `ui-web/src/auth.ts` (module store + `useSyncExternalStore`); `next` goes through `safeNext` (`#/` prefix only); signed-out `#/trips` is replaced by `#/login?next=%23%2Ftrips`; logout sets the hash to `#/` before clearing the token; e2e specs that book now sign in with `tests/e2e/auth-helper.ts`.
- 2026-12-10 (P2-3): `fromClientToSubgraphs` returns `authorization: header || null`; Hive skips null values, so no empty header is sent. 5173 is held by another project: run with `UI_PORT=5174`.
- 2026-12-10 (P2-2): `me` and `User.resolve_reference` accept only all-digit ids (else null); `register` hashes in `anyio.to_thread` and relies on the unique constraint; dev.py passes the same `JWT_SECRET` (env or `token_hex(32)`) to user and booking. P2-1: `verify_token` turns PyJWT's own exp check off and compares `exp` with the passed `now` (needs int `exp`, non-empty string `sub`); `bearer` accepts exactly `Bearer <one token>`; `load_secret` raises `RuntimeError`.
- P1 decisions (P1-1 to P1-13): see the commit messages and `git show 3a48033:.agents/state/PROGRESS.md`.
- 2026-12-10 (planner): local checks first (INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG), then VEHICLE_NOT_FOUND, then VEHICLE_UNAVAILABLE; hash routes, no router library; seed in `contracts/seed/fleet.json`; black-box tests at the repo root, selected by `STACK`.

## Known issues (all S3 or lower; none blocks P1 or P2)

- P2 eval S3: a signed token for a missing user id is a customer on booking (documented in Design Doc 4.8).
- P2 accepted limits (Design Doc 4.8): no token revocation; no login rate limit until P3; subgraph ports reachable locally; token in `localStorage`.
- P1 F6: after a confirmation, reload or Forward on the detail URL shows `Reserve` again; clicking says "just booked", data stays correct.
- Orphan holds (crash between `CreateHold` and the insert, or a failed `ReleaseHold`) are not swept; Design Doc 4.4.
- Not exercised: the `ErrorBoundary` fallback; `dev.py` Ctrl+C in an interactive Windows terminal (agents use `taskkill /T`, so service logs stay in `%TEMP%`); services down with the UI open; browsers other than Chromium.
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here. `verify.py` has no Python type check.
