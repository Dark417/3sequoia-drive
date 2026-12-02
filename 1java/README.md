# Sequoia Drive — Java Stack (`1java`)

> Java sibling implementation of Sequoia Drive on ports `8080-8089` (HTTP) and `50052-50054` (gRPC), sharing `contracts/` and `ui-web/` with `2python/`.

## Stack

- **Language & Build**: Java 21, Gradle (multi-module).
- **Subgraphs**: Spring Boot 3 + Netflix DGS (Apollo Federation v2) + Spring Data JPA (`SQLite` on `local`, `Aurora PostgreSQL` on `dev`).
- **East-West RPC**: `grpc-java` generated from `../contracts/proto/`.
- **Federation Gateway**: `graphql-gateway` (`8081`).
- **Edge API Gateway**: `api-gateway` (`8080`) with switchable AWS ALB passthrough vs handwritten `NaiveLoadBalancer`, `NaiveRouter`, and `SlidingWindowBurstRateLimiter` (`etcd`/ZK policy port + `LocalCache` / `Redis` counter store).

## Planned Modules (Phases 2-4)

| Module | HTTP Port | gRPC Port | Role |
|---|---|---|---|
| `api-gateway` | `8080` | n/a | Switchable LB, L7 router, JWT check, sliding-window + burst rate limiter |
| `graphql-gateway` | `8081` | n/a | Supergraph composition (virtual Web BFF) |
| `user-service` | `8082` | `50052` | Customer profiles & auth subgraph |
| `fleet-service` | `8083` | `50053` | Vehicle catalog, pricing & availability holds |
| `booking-service` | `8084` | `50054` | Reservations & rental lifecycle |
| `local-cache` | `8089` | n/a | Local counter/cache server for `APP_ENV=local` |
