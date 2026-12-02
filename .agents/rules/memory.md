# Project Memory

> Durable facts any AI agent should know about this project. One line each, newest at the bottom. Prune what went stale. No secrets.

## Decisions

- 2026-12-02: project created from the `0base` template (`Dark417/3sequoia-drive`, public).
- 2026-12-02: Topology A chosen — `ui-web` -> `api-gateway` (LB/router/RL) -> `graphql-gateway` (Federation v2 virtual Web BFF) -> `user`/`fleet`/`booking` subgraphs, with gRPC east-west.
- 2026-12-02: Dual sibling backends (`1java/` on `:8080-8089`, `2python/` on `:9080-9089`) implement shared `contracts/` and serve one shared `ui-web/`.
- 2026-12-02: Only two environments exist (`local` = SQLite + Local Cache; `dev` = AWS ECS + Aurora Postgres + ElastiCache Redis); `infra/gcp/` is a backup placeholder and AWS Terraform is not deployed yet.

## Gotchas

- Never add REST business endpoints yet (GraphQL north-south only; `/healthz` is the sole plain HTTP probe).
- Rate limiter separates policy control plane (in-memory, seeded on startup via `etcd`/ZooKeeper adapter port) from counter data plane (`Local Cache` on `local`, `Redis` on `dev`).

## Commands That Work

- `terraform -chdir=infra/aws fmt -check -recursive`
- `terraform -chdir=infra/aws validate`
