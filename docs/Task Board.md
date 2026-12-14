# Task Board

> Every task, ticked when its check passes. Generated from `.agents/state/tasks.json` by `scripts/task-board.py`; do not edit by hand.
> Specs: `docs/Tasks.md`. Levels: Phase > Feature > Task (older phases have no feature level).

**Done 36 / 47**

- [x] **P0** (4/4)
  - [x] `P0-1` Harness: scripts/verify.py, scripts/dev.py, 2python project, fleet-service with /healthz
  - [x] `P0-2` fleet-service data layer: models, db, seed from contracts/seed/fleet.json
  - [x] `P0-3` fleet-service GraphQL: Federation v2 subgraph matching contracts/graphql/fleet.graphqls
  - [x] `P0-4` ui-web: browse page with location and class filters
- [x] **P1** (13/13)
  - [x] `P1-1` fleet-service: DateTime scalar, vehicle_holds with atomic create_hold, availability filter on vehicles
  - [x] `P1-2` gRPC: scripts/gen_proto.py, fleet-service gRPC server (GetVehicle, CreateHold, ReleaseHold) on 50063
  - [x] `P1-3` booking-service: pricing, reservations, Federation subgraph on 9084, fleet gRPC client, hold-then-reserve order
  - [x] `P1-4` graphql-gateway: Hive Gateway on 9081, supergraph composed from contracts, ui-web proxies to it
  - [x] `P1-5` ui-web: dates on browse, vehicle detail with quote, reserve, confirmation
  - [x] `P1-6` ui-web: my trips and cancel
  - [x] `P1-7` Playtester probes: scripts/probes/invariants.py (I1 to I5) and double_booking.py
  - [x] `P1-8` Fix playtest F1 (S2), F2, F5, F7: times shown in the browser time zone, dates on detail and confirmation, browse date checks
  - [x] `P1-9` Fix playtest F3, F4: out-of-range ids and invalid DateTime give clean errors, never internal text or 'not reachable'
  - [x] `P1-10` Fix eval round 1, UI: detail page blank on bad dates (S2), location on trips (S2), detail specs, no cancel on started trips, flaky timezone test
  - [x] `P1-11` Fix eval round 1, backend: no docs routes on fleet, canonical ids only, RFC 3339 DateTime input
  - [x] `P1-12` Fix S3, UI: message for backend-refused URL dates, Cancel on a trip that started while the page was open, reserve error texts
  - [x] `P1-13` Fix S3, backend and tests: DateTime offset range, scalar description equals the contract, RFC 3339 error text, timezone test touches only its own vehicle
- [x] **P2** (10/10)
  - [x] `P2-1` sequoia_common/auth.py: password hashing (argon2-cffi), JWT issue and verify (PyJWT), email normalisation
  - [x] `P2-2` user-service: register, login, me as a Federation subgraph on 9082; dev.py starts it with JWT_SECRET
  - [x] `P2-3` graphql-gateway: compose the user subgraph, pass Authorization on to subgraphs
  - [x] `P2-4` ui-web: register, log in, log out, send the token, Reserve and My trips ask to sign in
  - [x] `P2-5` booking-service: reservations belong to the signed-in customer; UNAUTHENTICATED; Reservation.customer
  - [x] `P2-6` Probes know accounts: invariants I6 and I7, double booking across accounts, cross-account probe
  - [x] `P2-7` Fix playtest round 1, UI: Log out off-screen at 375 px (S2), logout across tabs, unsendable token, next pointing at login
  - [x] `P2-8` Fix playtest round 1, backend: strict email rule, canonical token sub, gateway CORS off
  - [x] `P2-9` Fix S3, UI: login in flight must not override another tab's user, no Reserve while identity is unknown, Back after login, stale UNAUTHENTICATED
  - [x] `P2-10` Fix S3, backend: ASCII check before lowercasing, business errors logged on one line, exp at most 24 h after iat, doc note
- [x] **P3** (9/9)
  - [x] `P3-1` Rate limit core: sliding log, rules, counter store interface, in-process store, contract tests
  - [x] `P3-2` local-cache service on 9089 and LocalCacheCounterStore (httpx, fail open)
  - [x] `P3-3` api-gateway on 9080: route matcher, upstream balancer with health checks, proxy, edge token check; two graphql-gateway replicas
  - [x] `P3-4` api-gateway rate limiting: policy provider, in-memory store, file adapter, keys, 429
  - [x] `P3-5` user-service: at most 10 login attempts per email per 60 s (RATE_LIMITED)
  - [x] `P3-6` ui-web talks to api-gateway only; failover check in verify.py; probes rate_limit, latency, failover
  - [x] `P3-7` Fix playtest F1 (S2): a dead or hanging local-cache must not slow every request (cool-down after a failure)
  - [x] `P3-8` Fix playtest S3: early 413 on declared size, GraphQL-shaped 404 for unknown methods, over-long token sub, login limit for emails that cannot be normalised
  - [x] `P3-9` Fix eval round 1 E1 (S2): one client on 300 connections must not beat the limit or cause 503 for others; fail-open log names the error (E3)
- [ ] **P4** (0/11)
  - [ ] **P4-F1** (0/2)
    - [ ] `P4-F1-T1` Gradle multi-module skeleton in 1java, fleet-service /healthz on 8083, dev.py starts STACK=java
    - [ ] `P4-F1-T2` fleet-service (Java): JPA model, seed from contracts/seed, DGS Federation subgraph matching fleet.graphqls
  - [ ] **P4-F2** (0/3)
    - [ ] `P4-F2-T1` fleet-service gRPC (availability, hold, release) from contracts/proto, idempotent release
    - [ ] `P4-F2-T2` booking-service (Java): reservation table, state machine, quote, hold through gRPC; 20 concurrent bookings give exactly 1
    - [ ] `P4-F2-T3` graphql-gateway second config for the Java subgraphs on 8081; ui-web reaches it
  - [ ] **P4-F3** (0/2)
    - [ ] `P4-F3-T1` user-service (Java): register, login, me; Argon2id hashes and HS256 JWT compatible with 2python · blocked
    - [ ] `P4-F3-T2` booking-service takes the user from the request; reservations belong to the signed-in user
  - [ ] **P4-F4** (0/3)
    - [ ] `P4-F4-T1` local-cache (Java) on 8089: sliding-window counters over HTTP + JSON, same wire format as 2python
    - [ ] `P4-F4-T2` api-gateway (Java) on 8080: forward /graphql and /healthz, verify JWT, RouteMatcher and UpstreamBalancer strategies with health checks, replica B on 8085
    - [ ] `P4-F4-T3` api-gateway rate limit (Java): PolicyProvider with hot reload, RateLimitCounterStore, burst, fail-open cool-down, login limit per email; the 8 findings of Codex Review P3 hold here too
  - [ ] **P4-F5** (0/1)
    - [ ] `P4-F5-T1` Phase exit: both stacks green, docs and commands synced, playtest and self-check evaluation on STACK=java
