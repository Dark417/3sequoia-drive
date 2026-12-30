# Sequoia Drive Architecture

> System specification, gateway boundary design, and switchable edge mechanics for Sequoia Drive (`local` and AWS `dev`).

## Index

- [0. 1min](#0-1min)
- [1. Scope And Environments](#1-scope-and-environments)
- [2. Topology: API Gateway, Federation And BFF](#2-topology-api-gateway-federation-and-bff)
  - [2.1 Role Boundaries](#21-role-boundaries)
  - [2.2 Request And RPC Flows](#22-request-and-rpc-flows)
- [3. Switchable Edge Mechanics](#3-switchable-edge-mechanics)
  - [3.1 Load Balancer And Router Switch](#31-load-balancer-and-router-switch)
  - [3.2 Sliding-Window Rate Limiter](#32-sliding-window-rate-limiter)
- [4. Sibling Stacks: Java And Python](#4-sibling-stacks-java-and-python)
- [5. Done Check](#5-done-check)

Sequoia Drive is a car rental platform built first as a dual-stack systems lab (`1java` and `2python` sharing one `ui-web`) and structured to graduate cleanly to AWS ECS and commercial production.

## 0. 1min

- **What**: Architecture blueprint for Sequoia Drive across `local` and AWS `dev`.
- **Improve what**: Keeps learning code (handwritten LB, router, sliding-window rate limiter) cleanly isolated from cloud-managed primitives (AWS ALB, Redis, Aurora).
- **Objective**: One shared GraphQL supergraph and gRPC contract implemented identically by `1java` and `2python`, driven by one `ui-web` frontend.
- **Metric**: Zero business-code edits when flipping `APP_ENV=local` to `APP_ENV=dev` or pointing `ui-web` from port `8080` (`1java`) to `9080` (`2python`).
- **Eval**: Offline `terraform validate`, automated contract tests across both stacks, and rate-limiter burst/window tests.
- **Evaluator**: Automated test suite and local E2E smoke check.
- **How**:
  - Split transport edge (`api-gateway`) from GraphQL composition (`graphql-gateway`, acting as Web virtual BFF).
  - Use GraphQL north-south only (no REST business endpoints) and gRPC east-west between domain services.
  - Wire DB, cache, LB, router, and policy watcher through explicit strategy interfaces.
- **The catch**: Running separated gateways adds one local network hop (~1-2 ms) in exchange for clean responsibility boundaries.
- **Next step**: Validate `infra/aws/` Terraform modules, then implement shared `contracts/` (`proto/` and subgraph schemas) in Phase 2.

---

## 1. Scope And Environments

Only two environments exist today so configuration stays small and testable.

| Layer | `local` | `dev` (AWS Cloud) |
|---|---|---|
| Compute | Native local processes | AWS ECS Fargate (EKS-ready later) |
| Database | SQLite (one file per microservice) | Amazon Aurora PostgreSQL Serverless v2 |
| Cache / RL Counts | Local Cache server | Amazon ElastiCache for Redis |
| RL Policy Source | Seeded on startup into memory (`etcd`/ZK port) | In-memory cache fed by `etcd` / ZooKeeper adapter |
| Load Balancing | Handwritten `NaiveLoadBalancer` (or passthrough) | AWS ALB default; handwritten kept via config switch |

- **Cloud footprint**:
  - `infra/aws/` holds production-shaped Terraform modules (`network`, `ecs`, `aurora`, `redis`), validated offline without `terraform apply`.
  - `infra/gcp/` reserves the backup cloud layout as a documented placeholder.

---

## 2. Topology: API Gateway, Federation And BFF

Each layer between the browser and domain storage owns one distinct concern.

### 2.1 Role Boundaries

- **Goal + Must hold**: Isolate transport policies, graph composition, and domain storage so changing any one layer leaves the others untouched.
- **Goes wrong**: Hosting GraphQL Federation inside one domain service (such as `booking-service`) couples every schema deploy and turns `booking` restarts into full-site outages.
- **Fix**: Dedicated `api-gateway` in front of a dedicated `graphql-gateway` (virtual Web BFF) in front of independent domain subgraphs.
  - Boundary rule: `api-gateway` inspects HTTP headers/paths only; `graphql-gateway` inspects GraphQL ASTs only; microservices own SQL tables and domain invariants.

| Layer | Service | Owns | Never Owns |
|---|---|---|---|
| Edge Transport | `api-gateway` | Auth check, Sliding-Window RL, switchable LB & L7 router | GraphQL schema merging or SQL |
| Graph Composition | `graphql-gateway` | Supergraph query planning across `@key` subgraphs (Web virtual BFF) | Rate-limit counters or domain writes |
| Domain Subgraphs | `user`, `fleet`, `booking` | Bounded-context schema, SQLite/Aurora DB, east-west gRPC | Cross-service UI aggregation |

### 2.2 Request And RPC Flows

North-south client traffic uses GraphQL over HTTP; synchronous east-west commands use gRPC.

```text
+--------+  GraphQL  +-------------+  GraphQL  +----------------+
| ui-web | --------> | api-gateway | --------> | graphql-gw/BFF |
+--------+           | (LB+RL+Auth)|           +-------+--------+
                     +------+------+                   |
                            |               +----------+---------+
                 [Counts: Cache/Redis]      v          v         v
                 [Policy: Mem<-etcd/ZK] +------+  +-------+  +------+
                                        | user |  | fleet |<-| book |
                                        +------+  +-------+  +------+
```

- `book -> fleet` calls: `GetVehicle`, `CreateHold`, `ReleaseHold`; from P6 also `GetClassOffer`, `CreateClassHold` (pick a free vehicle of a class and hold it) and `ListReservationHolds` (the hourly clean-up). `fleet-service` verifies the token itself for Admin operations, so it needs `JWT_SECRET` from P6 on.
- Notice: `ui-web` talks only to `api-gateway` (`/graphql`), `graphql-gw/BFF` fans out subgraph queries, and `book -> fleet` uses gRPC to lock vehicle availability atomically.

---

## 3. Switchable Edge Mechanics

`api-gateway` keeps cloud-delegated and handwritten algorithms side by side behind explicit strategy interfaces and `# [SWITCH]` comments.

### 3.1 Load Balancer And Router Switch

- **Goal**: Show how L7 routing and load balancing work under the hood while defaulting cleanly to AWS ALB on ECS.
- **Must hold**: Zero handler code changes when toggling `GATEWAY_LB_STRATEGY` or `GATEWAY_ROUTER_STRATEGY`.
- **Goes wrong**: Hardcoding upstream URLs inside middleware prevents testing replica failover locally.
- **Fix**: Bind one `UpstreamBalancer` and one `RouteMatcher` implementation at startup:
  - `AwsAlbPassthroughBalancer` (`dev` default): forwards to ECS service DNS / target group URL because ALB balances tasks.
  - `NaiveRoundRobinBalancer` (`local` switch): tracks upstream pool health via `/healthz` and distributes requests across healthy local replicas.
  - `AwsPassthroughRouter` vs `NaivePrefixRouter`: matches `/graphql` and `/healthz` from an explicit route table.

### 3.2 Sliding-Window Rate Limiter

- **Goal**: Enforce per-client **Sliding Window + Burst** limits with zero control-plane network latency per request.
- **Must hold**: Atomic counter updates across gateway replicas; hot-reloadable policy rules in memory.
- **Goes wrong**:
  - Fixed windows allow $2\times$ traffic spikes at window boundaries.
  - Non-atomic read-then-increment loses counts under concurrent bursts.
- **Fix**:
  1. **Policy Control Plane (`PolicyProvider` → `InMemoryPolicyStore`)**:
     - Exposes `EtcdPolicyAdapter` and `ZookeeperPolicyAdapter` ports (host, port, watch hook).
     - Seeds and saves a default policy into memory at startup (`sustained_limit`, `window_seconds`, `burst_limit`).
  2. **Counter Data Plane (`RateLimitCounterStore`)**:
     - `LocalCacheCounterStore` (`local`) and `RedisCounterStore` (`dev`, Lua script) implement one atomic `record_and_allow()` contract.

---

## 4. Sibling Stacks: Java And Python

Both backend directories implement the exact same GraphQL schema (`contracts/graphql/`) and Protobuf definitions (`contracts/proto/`), varying only their port block.

| Service | `1java` (Spring Boot + DGS) | `2python` (FastAPI + Strawberry) | Protocol |
|---|---|---|---|
| `api-gateway` | `8080` | `9080` | HTTP (`/graphql`, `/healthz`) |
| `graphql-gateway` (Hive Gateway, one program, two configs) | `8081` | `9081` | GraphQL Supergraph HTTP |
| `user-service` | `8082` / gRPC `50052` | `9082` / gRPC `50062` | Subgraph HTTP + gRPC |
| `fleet-service` | `8083` / gRPC `50053` | `9083` / gRPC `50063` | Subgraph HTTP + gRPC |
| `booking-service` | `8084` / gRPC `50054` | `9084` / gRPC `50064` | Subgraph HTTP + gRPC |
| `payment-service` (P7) | `8086` / gRPC `50055` | `9086` / gRPC `50065` | gRPC; HTTP only `/healthz` |
| `local-cache` | `8089` | `9089` | Local counter/cache TCP/HTTP |

Pick: Point `ui-web` (`localhost:5173`) to `http://localhost:8080/graphql` for Java or `http://localhost:9080/graphql` for Python.

---

## 5. Done Check

- **AWS first, GCP placeholder**: `infra/aws/` modules validate offline; `infra/gcp/` preserves multi-cloud structure.
- **GraphQL north-south, gRPC east-west**: no REST business APIs; Federation acts as the Web virtual BFF.
- **Switchable edge + dual-plane rate limiter**: AWS passthrough and handwritten LB/router/rate-limiter coexist cleanly behind config switches.
- **Dual-language parity**: `1java/` and `2python/` mirror layout and contracts so `ui-web/` works unchanged against either stack.
