# Sequoia Drive — Java Stack (`1java`)

> Java sibling implementation of Sequoia Drive on ports `8080-8089` (HTTP) and `50052-50055` (gRPC), sharing `contracts/` and `ui-web/` with `2python/`.

## Stack

- **Language & Build**: Java 21, Gradle (multi-module).
- **Subgraphs**: Spring Boot 3 + Netflix DGS (Apollo Federation v2) + Spring Data JPA (`SQLite` on `local`, `Aurora PostgreSQL` on `dev`).
- **East-West RPC**: `grpc-java` generated from `../contracts/proto/`.
- **Federation Gateway**: `graphql-gateway` (`8081`).
- **Edge API Gateway**: `api-gateway` (`8080`) with switchable AWS ALB passthrough vs handwritten `NaiveLoadBalancer`, `NaiveRouter`, and `SlidingWindowBurstRateLimiter` (`etcd`/ZK policy port + `LocalCache` / `Redis` counter store).

## Toolchain

- JDK 21 (checked with OpenJDK 21.0.13 on Linux).
- Gradle 8.14.3 through the wrapper: `./gradlew` (Linux, macOS, Git Bash) or `gradlew.bat` (Windows). No system Gradle needed.
- Dependencies come from Maven Central; no mirror is configured.
- Versions (D0, 2026-12-13): Spring Boot 3.5.x, Netflix DGS 10.x, plain `grpc-java`. Every version lives in `gradle/libs.versions.toml` and nowhere else; later tasks use `libs.<name>` and do not edit it or `settings.gradle`.

## Modules

| Module | HTTP Port | gRPC Port | Role |
|---|---|---|---|
| `api-gateway` | `8080` | n/a | Switchable LB, L7 router, JWT check, sliding-window + burst rate limiter |
| `graphql-gateway` | `8081` | n/a | Supergraph composition (virtual Web BFF) |
| `user-service` | `8082` | `50052` | Customer profiles & auth subgraph |
| `fleet-service` | `8083` | `50053` | Vehicle catalog, pricing & availability holds |
| `booking-service` | `8084` | `50054` | Reservations & rental lifecycle |
| `payment-service` | `8086` | `50055` | Simulated payments: the ledger (P7; no GraphQL, only booking-service calls it) |
| `local-cache` | `8089` | n/a | Local counter/cache server for `APP_ENV=local` |

`common` is a plain `java-library`. Every other module is a Spring Boot (Spring MVC) app answering `GET /healthz` (`{"status":"ok"}`); `fleet-service` serves its DGS Federation v2 subgraph at `/graphql` with data (SQLite file `1java/.data/fleet.db`, seeded from `contracts/seed/fleet.json`; `FLEET_DB_URL` overrides the JDBC URL) and its gRPC `FleetService` (`GetVehicle`, `CreateHold`, `ReleaseHold`) on `localhost:50053` (`FLEET_GRPC_PORT` overrides it); `booking-service` serves its DGS subgraph (`BookingFetchers`: quote, reservations, reservation, createReservation, cancelReservation, `_entities` for `Reservation`; every operation but quote needs the signed-in customer, from the bearer token checked with `common`'s `Tokens`; `JWT_SECRET` is required) on top of its core: the `reservations` table (SQLite file `1java/.data/booking.db`; `BOOKING_DB_URL` overrides the JDBC URL), `Pricing` (times rules and quote), `Reservations` (insert, find, list, cancel) and `FleetClient` (gRPC to fleet at `FLEET_GRPC_TARGET`, default `localhost:50053`, 10 s deadline per call), and from P5 `Counter` (find, pick-up, return), `LateFee`, `NoShows` (job every minute, `NO_SHOW_GRACE_HOURS`, default 24) and `UserClient` (gRPC to user at `USER_GRPC_TARGET`, default `localhost:50052`); `user-service` serves register, login, me and `_entities` for `User` and, from P5, `updateProfile` and its gRPC `UserService` (`GetCustomer`, `FindCustomerByEmail`) on `localhost:50052` (`USER_GRPC_PORT` overrides it; `SEED_STAFF_EMAIL` makes a registered account STAFF, `APP_ENV=local` only) (`users` table, SQLite file `1java/.data/user.db`, `USER_DB_URL` overrides it; Argon2id passwords; HS256 tokens; login attempts counted per email hash in `local-cache` at `LOCAL_CACHE_URL`, in-process when unset; `JWT_SECRET` is required); `api-gateway` checks the token, rate-limits with counters in `local-cache` (`GATEWAY_RL_STORE=local_cache`, the default, needs `LOCAL_CACHE_URL`; `in_process` for tests) and forwards to the two `graphql-gateway` replicas; `local-cache` answers what 2python's `local_cache` answers (`POST /v1/record` with `{key, rules:[{limit, window_ms}]}` to `{allowed, retry_after_ms}`, FastAPI-shaped 404/405/307/422), counting in a `SlidingWindowLog` behind a `ReentrantLock` on the monotonic clock; `graphql-gateway` is the shared Node app in `../graphql-gateway/`, not a Gradle module. The port is `server.port` in the module's `application.properties`; Spring's `SERVER_PORT` environment variable overrides it.

## Build, test, run

```
cd 1java
./gradlew test        # gradlew.bat on Windows
./gradlew bootJar     # build/libs/<module>.jar
```

From the repo root: `STACK=java python scripts/dev.py` builds the jars once and starts the registered services with `java -jar`, then `graphql-gateway` (8081, replica B 8085) and `ui-web` (pointed at the Java edge, 8080); `STACK=java python scripts/verify.py logic` runs `gradlew test`, and `STACK=java python scripts/verify.py phase P3` runs `tests/e2e`, every acceptance test of P0 to P3 and the failover and forged-`X-Forwarded-For` probes against the Java stack. `python scripts/probes/parity.py` sends the same 77 requests to both stacks and compares the answers.

## Contracts and `common`

- gRPC: the protobuf Gradle plugin in `common` compiles `../contracts/proto/**` at build time (package `com.sequoiadrive.fleet.v1`); the `.proto` files are never copied.
- GraphQL: each subgraph's `processResources` puts `../contracts/graphql/<name>.graphqls` into the jar as `schema/<name>.graphqls`, and `dgs.graphql.schema-locations` loads only that file. `ContractSchemaTest` compares the served `_service { sdl }` with the contract (`SdlShape`, a `common` test fixture).
- `common` (auto-configured into every service): `DateTimes` and `DateTimeScalar` (the `DateTime` scalar), `InvalidDatesErrors` (bad `DateTime` variables worded like `2python`), `Ids`, `BusinessException` + `GraphQlErrors` (business error to `extensions.code`), `GraphQlRequestFilter` (bad requests to `/graphql` answered like `2python`); plain classes `Tokens` (HS256 via `jjwt`), `Bearer` and `LocalCacheClient` (fail open, 5 s cool-down; `api-gateway` keeps a copy because it does not depend on `common`).
- Test vectors: `python 1java/tools/make_vectors.py` (from the repo root) calls the `2python` functions and rewrites `common/src/test/resources/vectors/*.json` and `booking-service/src/test/resources/vectors/{quote,transitions,late_fee}.json` and `local-cache/src/test/resources/vectors/{counters,http}.json`; `VectorsTest` (common and local-cache), `PricingTest` and `ReservationsTest` check every entry. Rerun it when an input list or the Python behaviour changes, and commit the JSON.
