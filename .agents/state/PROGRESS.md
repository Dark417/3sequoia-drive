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

- **Phase / Next**: P3 (edge: `api-gateway`, rate limit). Tasks P3-1 to P3-10 done; playtest rounds 1 to 3 and evaluator PASS (`reports/eval/P3.md`). P3-10 fixed eval problems 1 (N3), 6 and 9; problems 2, 3, 4, 7, 8 and F3, F4 wait for the user (Known issues). **Next**: the READY note for P3.
- **Branch**: cloud session works on `claude/hopeful-wright-hqcenz`, fast-forwarded from `phase/P3` (`c5eaa39`); pushed there only. P1 and P2 READY block above still waits for the user's 10 minutes.
- **Specs**: `docs/Tasks.md` sections 3 (P1) and 4 (P2); design `docs/Design Doc.md` section 4; contracts `contracts/graphql/{fleet,booking,user}.graphqls`, `contracts/proto/fleet/v1/fleet.proto`; acceptance `tests/acceptance/P<n>/` (locked).
- **Python env**: `.venv` at the repo root, `pip install -e "2python[dev]"`. Use `.venv/Scripts/python` on Windows. Run checks with `UI_PORT=5174` while another project holds 5173.

## Open questions for the user

1. Assumptions A1 to A7 in `docs/Requirements.md` section 5, above all A3 (Python first, Java catches up in P4).
2. Two requirements docs: `docs/Requirements.md` (in use) and `docs/requirements-local-draft.md` (earlier local draft). Merge or drop the draft?

## Decisions by the user (2026-12-10, Jarvis Decide and chat)

- P2 uses `argon2-cffi` and `PyJWT`. Rental days stay real hours across clock changes. Three retro rules written (Dev Loop step 1, implementer rules). Merge P1 into local `main`, no push.

## Decisions made by agents (newest first; details in each task's commit message and `.agents/rules/memory.md`)
- 2026-12-11 (P3-10): eval wrap-up done; READY note next. `LocalCacheCounterStore(..., retry_after_seconds=5.0, clock=time.monotonic)`: after a failed call no HTTP for 5 s, then one call tries (it claims the next 5 s first, so concurrent calls keep skipping); success closes it. While open, fail open allows and `fail_open=False` raises at once, so `FallbackCounterStore` counts in process without waiting. Live, SIGSTOP local-cache: first request 1018 ms, p95 of the next 29 6 ms. `dev.py` body moved to `main()`, which turns SIGTERM into `KeyboardInterrupt`. `test_user_service` recovery test now sets `_open_until = 0.0` instead of waiting 5 s.
- 2026-12-11 (P3-9): N2 and N4 fixed; evaluator next. The 5-root-field mutation rule is `graphql-gateway/max-mutations.mjs` (plain `.mjs` with JSDoc so `node --test` needs no TypeScript step; Hive Gateway's config loader imports it from `gateway.config.ts`), added through a plugin's `onValidate`. Fragment cycles are skipped (another rule reports them); counting stops once over 5. `verify.py logic` runs `npm test` in `graphql-gateway`. The error arrives unmasked, HTTP 200. N4: `.notice.error a` inherits colour, underlined.
- 2026-12-11 (P3-8): F5 and F6 fixed; playtest round 2 next. `LocalCacheCounterStore(..., fail_open=False)` raises `CounterStoreUnavailable` (default stays fail open, so api-gateway is unchanged); `FallbackCounterStore(primary, in_process)` is used only in `build_login_store`. It asks local-cache on every request, so while it is down the counters live in the process and restart from zero when it returns. Reserve with HTTP 502 or 504 shows the My trips text (Tasks 5.3); 503 unchanged.
- 2026-12-11 (P3-7): F1 and F2 fixed; P3-8 next. `dev.api_gateway_cmd(port)` is the one api-gateway start command (adds `--no-proxy-headers`); `scripts/probes/xff_spoof.py` starts a second api-gateway with it (free port, same local-cache, temp policy `anonymous` 5 / 60 s) after failover in `verify.py phase P3+`. Its step 2 accepts a 429 before the 6th request, because `ip:127.0.0.1` is shared with the stack's edge and the earlier tests already used the 5. `graphql-gateway` has `maxTokens: 1000` (no existing test needed more).
- 2026-12-11 (P3-6): P3 task loop done; playtester and evaluator next. Vite proxy default and dev.py `GRAPHQL_TARGET` are `api-gateway` 9080. `gql()` throws `ApiError(status=429, code RATE_LIMITED)` on HTTP 429; `failureText(e, fallback)` in `ui-web/src/graphql.ts` swaps in the too-many-requests text on every page; `loginErrorText('RATE_LIMITED')` gives the attempts text. `verify.py phase P<n>=3+` runs `probes/failover.run(stack)` after the acceptance tests. Probes `rate_limit.py` (burst 400: 200 x 200, 200 x 429, recovery 0.5 s) and `latency.py` (p95 about 14 ms) are for the playtester. No existing test tripped a limit.
- 2026-12-11 (P3-5): login limit done; P3-6 next. Default `policies.json` now lives in `sequoia_common/` (`DEFAULT_POLICY_FILE` in `sequoia_common/ratelimit.py`; `api_gateway.policy` re-exports it); `GATEWAY_RL_POLICY_FILE` overrides it for both services (user-service reads it once at start-up, no watching). `user_service.main.build_login_store(client)` picks `LocalCacheCounterStore` if `LOCAL_CACHE_URL` is set, else an in-process store; unit tests swap `app.state.login_store`. The sniffio guard is `sequoia_common.compat.remember_missing_sniffio()`, called before `import httpx` in both mains. Note: login mutation aliases stop at the first error, so one request with wrong passwords spends only 1 attempt.
- 2026-12-11 (P3-4): rate limit at the edge done; P3-5 next. Policy JSON is `{"<name>": {"sustained_limit", "window_seconds", "burst_limit"}}`; `sequoia_common.ratelimit.load_policy_file(path)` / `parse_policies(text)` parse it (P3-5 reuses them). Default file `api_gateway/policies.json` (package data; `GATEWAY_RL_POLICY_FILE` overrides). `FilePolicyAdapter(path, required=...)` polls in a daemon thread, rejects a file missing a required name. `Edge` gained `store`, `policies`, `policy_source`; `token_subject()` gives the `sub`, `upstream_headers(request, sub)`. Perf: httpcore 1.0.9 does `import sniffio` on every pool lock and sniffio is not installed, so each failed import rescanned sys.path; `api_gateway/main.py` sets `sys.modules["sniffio"] = None` when it is missing (edge ~70 -> ~200 req/s; the burst acceptance test needs > 100/s). user-service (P3-5) uses httpx too: same fix or add `sniffio` as a dependency (user decision).
- 2026-12-10 (P3-3): `api_gateway` done; P3-4 next. Handler `main.handle` reads `app.state.edge` (`Edge`: router, balancer, shared client, secret); `build_edge()` is the one `[SWITCH]` binding; `create_app(edge)` for tests (no lifespan under ASGITransport: call `balancer.check_once()` yourself). Upstream dropped after sending = 502 `UPSTREAM_ERROR`; connect timeout 2 s, read 10 s. `start_stack` yields a `Stack` (`stop(name)`, `start(name)`); replica B is `graphql-gateway-b` (9085), edge is `api-gateway` (9080). ui-web still on 9081 until P3-6.
- 2026-12-10 (P3-1): `sequoia_common/ratelimit.py` done; P3-2 next. Later stores reuse the contract by subclassing `RateLimitStoreContract` (`from ratelimit_contract import RateLimitStoreContract`) in a `Test...` class with fixtures `store` and `advance(ms)`. `Rule` raises `ValueError` on non-positive values; `InProcessCounterStore` uses a `threading.Lock` (no await inside); idle keys are swept every `len(keys)` calls.
- P2 and P1 decisions (P2-1 to P2-10, P1-1 to P1-13): see the commit messages and `git show 66c692b:.agents/state/PROGRESS.md` / `git show 3a48033:...`.
- 2026-12-10 (planner): local checks first (INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG), then VEHICLE_NOT_FOUND, then VEHICLE_UNAVAILABLE; hash routes, no router library; seed in `contracts/seed/fleet.json`; black-box tests at the repo root, selected by `STACK`.

## Known issues (all S3 or lower; none blocks P1 or P2)

- OPEN (playtest 261211-0208 N1): a query within the 1000-token limit can still cost one request about 2 s; needs query-cost limiting (Design Doc 4.9).
- OPEN, user decides (playtest 261211-0133 F3): introspection is open through the edge.
- OPEN, user decides (F4): `HEAD /healthz` is 404; edge 503 has no `Retry-After`; upstream 415 (empty body) and 400 (Yoga `originalError` text) pass through unchanged.
- P2 eval S3: a signed token for a missing user id is a customer on booking (documented in Design Doc 4.8).
- P2 accepted limits (Design Doc 4.8): no token revocation; no login rate limit until P3; subgraph ports reachable locally; token in `localStorage`.
- P1 F6: after a confirmation, reload or Forward on the detail URL shows `Reserve` again; clicking says "just booked", data stays correct.
- Orphan holds (crash between `CreateHold` and the insert, or a failed `ReleaseHold`) are not swept; Design Doc 4.4.
- Not exercised: the `ErrorBoundary` fallback; `dev.py` Ctrl+C in an interactive Windows terminal (agents use `taskkill /T`, so service logs stay in `%TEMP%`); services down with the UI open; browsers other than Chromium.
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here. `verify.py` has no Python type check.
