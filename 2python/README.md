# Sequoia Drive — Python Stack (`2python`)

> Python sibling implementation of Sequoia Drive on ports `9080-9089` (HTTP) and `50062-50065` (gRPC), sharing `contracts/` and `ui-web/` with `1java/`.

## Stack

- **Language & Packaging**: Python 3.11+, `pyproject.toml`.
- **Subgraphs**: FastAPI + Strawberry GraphQL (Federation v2) + SQLAlchemy 2.0 async (`SQLite` on `local`, `Aurora PostgreSQL` on `dev`).
- **East-West RPC**: `grpcio` async generated from `../contracts/proto/`.
- **Federation Gateway**: `graphql-gateway` (`9081`).
- **Edge API Gateway**: `api-gateway` (`9080`) with switchable AWS ALB passthrough vs handwritten `NaiveLoadBalancer`, `NaiveRouter`, and `SlidingWindowBurstRateLimiter` (`etcd`/ZK policy port + `LocalCache` / `Redis` counter store).

## Run

From the repo root: `pip install -e "2python[dev]"`, then `python scripts/dev.py` (starts `fleet-service` on `9083`; `GraphQL` at `POST /graphql`). Checks: `python scripts/verify.py`.

## Modules (only `fleet-service` exists so far; the rest are planned)

| Module | HTTP Port | gRPC Port | Role |
|---|---|---|---|
| `api-gateway` | `9080` | n/a | Switchable LB, L7 router, JWT check, sliding-window + burst rate limiter |
| `graphql-gateway` | `9081` | n/a | Supergraph composition (virtual Web BFF) |
| `user-service` | `9082` | `50062` | Customer profiles & auth subgraph |
| `fleet-service` | `9083` | `50063` | Vehicle catalog, pricing & availability holds |
| `booking-service` | `9084` | `50064` | Reservations & rental lifecycle |
| `payment-service` | `9086` | `50065` | Simulated payments: the ledger (P7; no GraphQL, only booking-service calls it) |
| `local-cache` | `9089` | n/a | Local counter/cache server for `APP_ENV=local` |
