# Architecture Decisions

> Concise log of L1-L3 decisions for Sequoia Drive (`coding-workflow`). Newest at the bottom.

## Decisions

| Date | Area | Decision | Why / When To Revisit |
|---|---|---|---|
| 2026-12-02 | Topology | Separate `api-gateway` + `graphql-gateway` (Virtual Web BFF) + domain subgraphs | Keeps transport LB/RL isolated from GraphQL supergraph composition; add mobile BFF only if mobile diverges |
| 2026-12-02 | Protocols | GraphQL north-south only (no REST); gRPC east-west | Avoids duplicate REST/GraphQL maintenance and gives strict binary RPC contracts between services |
| 2026-12-02 | Backend Stacks | Dual sibling implementations: `1java/` (Spring Boot + DGS) and `2python/` (FastAPI + Strawberry) | Enables side-by-side comparison against identical `contracts/` and one shared `ui-web/` |
| 2026-12-02 | Environments | Only `local` (SQLite + Local Cache) and `dev` (ECS + Aurora Postgres + ElastiCache Redis) | Keeps config surface minimal until commercial staging/prod is needed |
| 2026-12-02 | Rate Limiter | Sliding Window + Burst; policy in memory via `etcd`/ZK port (seeded at startup); counts in Local Cache / Redis | Separates zero-latency policy reads from shared atomic request counters |
| 2026-12-10 | Gateway | `graphql-gateway` is Hive Gateway (npm, MIT), shared by both stacks; supergraph composed from `contracts/graphql/` with `@apollo/composition` | Neither DGS nor Strawberry ships a Federation gateway; npm install works on Windows with no extra binary. Revisit if Apollo Router features (e.g. its Rust performance) are needed |
| 2026-12-10 | Booking | No double booking via `VehicleHold` in `fleet`, written only through gRPC `CreateHold`; SQLite `BEGIN IMMEDIATE`, Postgres exclusion constraint; hold first then reservation, cancel then release | The database arbitrates, so it holds with several replicas; a crash between the two writes can only leave a spare hold, never a double booking |
| 2026-12-10 | Pricing | Rental days = `ceil(real hours / 24)`, also across daylight-saving changes | Simple and identical in Java and Python; affects two weekends a year. Revisit in P7 pricing if branch-local calendar days are wanted |
| 2026-12-02 | Cloud & IaC | AWS ECS Fargate Terraform first (offline validate only); `infra/gcp/` placeholder | Validates cloud topology upfront with zero cloud spend; EKS deferred to later phase |
