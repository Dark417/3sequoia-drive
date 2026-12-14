# Sequoia Drive — Java Stack (`1java`)

> Java sibling implementation of Sequoia Drive on ports `8080-8089` (HTTP) and `50052-50054` (gRPC), sharing `contracts/` and `ui-web/` with `2python/`.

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
| `local-cache` | `8089` | n/a | Local counter/cache server for `APP_ENV=local` |

`common` is a plain `java-library`. Every other module is a Spring Boot (Spring MVC) app. Today each service answers only `GET /healthz` (`{"status":"ok"}`); `graphql-gateway` is the shared Node app in `../graphql-gateway/`, not a Gradle module. The port is `server.port` in the module's `application.properties`; Spring's `SERVER_PORT` environment variable overrides it.

## Build, test, run

```
cd 1java
./gradlew test        # gradlew.bat on Windows; one MockMvc test per service
./gradlew bootJar     # build/libs/<module>.jar
```

From the repo root: `STACK=java python scripts/dev.py` builds the jars once and starts the registered services with `java -jar`; `STACK=java python scripts/verify.py logic` runs `gradlew test`. With `STACK=java` the e2e and acceptance tests are skipped until the Java services answer GraphQL.
