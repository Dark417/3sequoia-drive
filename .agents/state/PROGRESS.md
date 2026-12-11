# Progress

> Handoff file for agents. Read this first in every session; update it before you stop. Keep it under 60 lines.

## READY: P3 edge waits for the user's 10 minutes (2026-12-11, cloud session)

- **Start**: same as below (`scripts/dev.py`, `http://localhost:5173`); on Linux / macOS the Python is `.venv/bin/python`. The UI now talks only to `api-gateway` (9080).
- **What P3 added**: `api-gateway` (route matcher, round-robin over two `graphql-gateway` replicas with health checks, token check, sliding-window + burst limit), `local-cache` (9089), login limit 10 / 60 s per email, 429 texts in the UI. Gateway rules: at most 1000 tokens per document, at most 5 fields per mutation (`TOO_MANY_MUTATIONS`).
- **Checked**: `verify.py phase P3` `VERIFY OK` at `2e1274e` (379 unit, 7 gateway, 30 UI unit, 47 + 14 e2e, P0 16 + 6, P1 31 + 11, P2 56 + 10, P3 34 + 2, failover, forged `X-Forwarded-For`). Playtest round 3 PASS WITH FINDINGS (0 S1, 0 S2; `reports/playtest/261211-0239/`); evaluator PASS at `90382eb` (`reports/eval/P3.md`); its problems 1, 5, 6, 9 fixed by P3-10.
- **Yes/no questions**
  1. Log in with a wrong password 11 times: is the 11th message clear, and can you log in a minute later?
  2. With the stack up, stop one `graphql-gateway` (the process on 9085): does the site keep working without a visible error?
  3. Ratify the new contract rule `TOO_MANY_MUTATIONS` (`contracts/README.md` "Gateway Rules")? It was added by the planner without you. It also refuses a document holding an unselected big mutation (N6): acceptable?
  4. `register` has no rate limit of its own (about 17 accounts per second from one address, N5): add a limit in P3, or leave it for P5 / P8?
  5. Close introspection through the edge (F3), and tidy the edge answers (F4: `HEAD /healthz` 404, 503 without `Retry-After`, upstream 400 / 415 passed through)? Yes = one small task each before P4.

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

- **Phase / Next**: P3 done up to Dev Loop step 4 (tasks P3-1 to P3-10, playtest rounds 1 to 3, evaluator PASS). Next: the user's 10 minutes (both READY blocks), retro, merge; then plan P4 (Java) and show its task list before building. Open S3 for the user: N1 (query cost), N5, N6, F3, F4.
- **Branch**: the cloud session pushed only to `claude/hopeful-wright-hqcenz` (draft PR #1), a fast-forward of `phase/P3` (`c5eaa39`) plus 13 commits. To continue locally: `git fetch origin`, then `git merge --ff-only origin/claude/hopeful-wright-hqcenz` on `phase/P3`.
- **Specs**: `docs/Tasks.md` sections 3 (P1) and 4 (P2); design `docs/Design Doc.md` section 4; contracts `contracts/graphql/{fleet,booking,user}.graphqls`, `contracts/proto/fleet/v1/fleet.proto`; acceptance `tests/acceptance/P<n>/` (locked).
- **Python env**: `.venv` at the repo root, `pip install -e "2python[dev]"`. Use `.venv/Scripts/python` on Windows. Run checks with `UI_PORT=5174` while another project holds 5173.
- **Decided by the user (2026-12-10)**: P2 uses `argon2-cffi` and `PyJWT`. Rental days stay real hours across clock changes. Three retro rules written (Dev Loop step 1, implementer rules). Merge P1 into local `main`, no push.

## Open questions for the user

1. Assumptions A1 to A7 in `docs/Requirements.md` section 5, above all A3 (Python first, Java catches up in P4). Also: two requirements docs, `docs/Requirements.md` (in use) and `docs/requirements-local-draft.md`: merge or drop the draft?

## Decisions made by agents (newest first; details in each task's commit message and `.agents/rules/memory.md`)
- 2026-12-11 (P3-10): eval wrap-up done; READY note next. `LocalCacheCounterStore(..., retry_after_seconds=5.0, clock=time.monotonic)`: after a failed call no HTTP for 5 s, then one call tries (it claims the next 5 s first, so concurrent calls keep skipping); success closes it. While open, fail open allows and `fail_open=False` raises at once, so `FallbackCounterStore` counts in process without waiting. Live, SIGSTOP local-cache: first request 1018 ms, p95 of the next 29 6 ms. `dev.py` body moved to `main()`, which turns SIGTERM into `KeyboardInterrupt`. `test_user_service` recovery test now sets `_open_until = 0.0` instead of waiting 5 s.
- P3-1 to P3-9 decisions (2026-12-10 / 11): see the commit messages and `git show 2e1274e:.agents/state/PROGRESS.md`.
- P2 and P1 decisions (P2-1 to P2-10, P1-1 to P1-13): see the commit messages and `git show 66c692b:.agents/state/PROGRESS.md` / `git show 3a48033:...`.
- 2026-12-10 (planner): local checks first (INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG), then VEHICLE_NOT_FOUND, then VEHICLE_UNAVAILABLE; hash routes, no router library; seed in `contracts/seed/fleet.json`; black-box tests at the repo root, selected by `STACK`.

## Known issues (all S3 or lower; none blocks P1, P2 or P3)

- OPEN, user decides (READY P3 questions 3 to 5; details `reports/eval/P3.md`): N1 a query within 1000 tokens can cost about 2 s (needs query-cost limiting, Design Doc 4.9); N5 no `register` limit; N6; F3 introspection open through the edge; F4 `HEAD /healthz` 404, 503 without `Retry-After`, upstream 415 / 400 passed through.
- P2 eval S3: a signed token for a missing user id is a customer on booking (documented in Design Doc 4.8).
- P2 accepted limits (Design Doc 4.8): no token revocation; no login rate limit until P3; subgraph ports reachable locally; token in `localStorage`.
- P1 F6: after a confirmation, reload or Forward on the detail URL shows `Reserve` again; clicking says "just booked", data stays correct.
- Orphan holds (crash between `CreateHold` and the insert, or a failed `ReleaseHold`) are not swept; Design Doc 4.4.
- Not exercised: the `ErrorBoundary` fallback; `dev.py` Ctrl+C in an interactive Windows terminal (agents use `taskkill /T`, so service logs stay in `%TEMP%`); services down with the UI open; browsers other than Chromium.
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here. `verify.py` has no Python type check.
