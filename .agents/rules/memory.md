# Project Memory

> Durable facts any AI agent should know about this project. One line each, newest at the bottom. Prune what went stale. No secrets.

## Decisions

- 2026-12-02: project created from the `0base` template (`Dark417/3sequoia-drive`, public).
- 2026-12-02: Topology A chosen — `ui-web` -> `api-gateway` (LB/router/RL) -> `graphql-gateway` (Federation v2 virtual Web BFF) -> `user`/`fleet`/`booking` subgraphs, with gRPC east-west.
- 2026-12-02: Dual sibling backends (`1java/` on `:8080-8089`, `2python/` on `:9080-9089`) implement shared `contracts/` and serve one shared `ui-web/`.
- 2026-12-02: Only two environments exist (`local` = SQLite + Local Cache; `dev` = AWS ECS + Aurora Postgres + ElastiCache Redis); `infra/gcp/` is a backup placeholder and AWS Terraform is not deployed yet.

- 2026-12-10: dev framework copied from `Dark417/g-rainierdrive` (Dev Loop, `tasks.json` + `PROGRESS.md`, locked `tests/acceptance/P<n>/`, `setup/claude/` agents and hooks); phases are now P0 to P10 in `docs/Roadmap.md`, replacing "Phase 1 to 5".
- 2026-12-10: product order: rental company (Hertz / Enterprise style) through P7, cloud deploy P8 (P8-a AWS ECS, P8-b GCP Cloud Run), Turo-style host listings P9 to P10.
- 2026-12-10: `2python` is built first (P0 to P3); `1java` catches up in P4 against the same black-box tests (`STACK=java`).
- 2026-12-10: a reservation is for a specific vehicle (not a class), so host-owned vehicles later reuse the booking path.
- 2026-12-10: `graphql-gateway` is Hive Gateway (npm, `graphql-gateway/`), shared by both stacks; the supergraph is composed from `contracts/graphql/`, not from running services.
- 2026-12-10: no double booking = `vehicle_holds` in `fleet`, written only via gRPC `CreateHold` (SQLite `BEGIN IMMEDIATE`; Postgres exclusion constraint in P8). Write order: hold before reservation, cancel before release.
- 2026-12-10: business errors are GraphQL errors with `extensions.code`; the list is in the header of `contracts/graphql/booking.graphqls`.
- 2026-12-10: rental days are counted in real hours (`ceil(hours / 24)`), also across a daylight-saving change (73 h = 4 days; 721 h is over 30 days). Confirmed by the user; revisit only in P7 pricing.
- 2026-12-10: `DateTime` input is RFC 3339 only, offset within -18:00 and +18:00; ids are canonical decimal strings. Both so that Java can match byte for byte in P4.
- 2026-12-10 (P1 retro): contract edits go in their own planner commit; the planner checks every Requirements row against the testid table before locking acceptance tests; agents stop the servers they start.
- 2026-12-10: choices that are the user's go through Jarvis Decide (skill `j-propose-options`, "1/14million"), not chat questions.

- 2026-12-13 (user): use a framework or library wherever one exists; never hand-write security code (hashing, tokens, crypto). The hand-written load balancer, router and rate limiter stay hand-written: they are the point of the project.
- 2026-12-15 (user): PC on = review, then merge; PC off for 60 minutes = a cloud session merges on green, labels `review-pending`, and the review follows as a task (`AGENTS.md` section 8).

- 2026-12-15: a hold replaces another in three steps (new hold, row, old hold), with a random key per attempt; only `booking_service/changes.py` and `Changes.java` do it. The price of a vehicle or class is computed in one place in `fleet` (`rates.py`; the `@Formula` on `Vehicle.java`).
- 2026-12-15 (user): P7, P9 and P10 approved with every recommended option; P8 (cloud) is not approved.

## Gotchas

- `scripts/dev.py` refuses to start when something already answers on a service port (stale servers once served old code); `SEQUOIA_REUSE=1` opts in to reuse.
- Port 5173 may be held by another project's Vite (seen 2026-12-10, `g-rainierdrive`): do not stop it; run `verify.py` and `dev.py` with `UI_PORT=5174`.
- Start every local server with `--host localhost`: on Windows `localhost` resolves to `::1` first, and a server on `127.0.0.1` only makes each request 2 s slower.
- On Windows `npm --prefix ui-web install` adds the repo root as a dependency of `ui-web`; use `cd ui-web && npm install`.
- `api-gateway` keeps three `httpx` pools (forwards, health checks, counter calls): one shared pool let 300 client connections starve the counter calls, which failed open (P3 eval E1). Waiting for a pool slot is never a `local-cache` failure.
- JDK 21 `HttpClient` closes an idle connection up to 3 s later than `jdk.httpclient.keepalive.timeout` says: set it well under the server's limit (Node 5 s, so 1 s).
- Load-test the edge with keep-alive connections (300 or more from one client) and a bystander; threads with a new connection per request did not show E1.
- Never add REST business endpoints yet (GraphQL north-south only; `/healthz` is the sole plain HTTP probe).
- Rate limiter separates policy control plane (in-memory, seeded on startup via `etcd`/ZooKeeper adapter port) from counter data plane (`Local Cache` on `local`, `Redis` on `dev`).

- Acceptance tests of P6 on need `SEED_STAFF_EMAIL` and `SEED_ADMIN_EMAIL` accounts (`verify.py phase P6` makes them) and log in once per account: more than 10 logins a minute are refused.
- The P3 burst test (`test_a_burst_over_the_limit...`) is often red in the cloud: one connection per request gives about 60 requests/s there, below the limit of 100 (measured 2026-12-16; keep-alive: 320/s, limited correctly).
- A cloud session cannot push tags (403): leave `p<n>-done` to the PC or the planning chat.

- sqlite-jdbc begins the next transaction inside `commit()`; with `transaction_mode=IMMEDIATE` that broke pooled connections under load. `common/SqliteDriver` ends it only (P7): after `commit()` the connection is in auto-commit mode.
- A cold cloud container: run `scripts/gen_proto.py` before `pip install -e 2python` (else `sequoia_proto` is not found), and warm Gradle with `--max-workers=1`, again after a 429 from Maven Central.
- Probes that kill a service must time it right after a restart: a cold JVM takes ten times longer.
- A cloud container has no Docker daemon: `scripts/image_check.py` and `scripts/image_stack.py` (P8-F2) run in GitHub Actions only; a push cancels the check runs of the commit before it.
- In an image the gRPC servers listen on `GRPC_HOST` (0.0.0.0); without it on the loopback addresses only, which no other container reaches.
- Scratch Postgres in the cloud container does not run as root: `runuser -u postgres -- /usr/lib/postgresql/16/bin/initdb -D /var/lib/postgresql/<dir> -U postgres --auth=trust`, then `pg_ctl -D <dir> -o "-p 5433 -k /tmp" -w start` the same way; keep the data folder under `/var/lib/postgresql/`.
- A cold cloud container may also lack `graphql-gateway/node_modules` and `ui-web/node_modules` (the stack waits for Vite): `npm ci` in each; start a scratch `redis-server` outside the repo (it writes `dump.rdb`).

## Commands That Work

- `terraform -chdir=infra/aws fmt -check -recursive`
- `terraform -chdir=infra/aws validate`
- `python scripts/verify.py [logic | phase P<n>] [--api-only]`
