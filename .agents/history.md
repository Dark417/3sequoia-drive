# Work History

> Newest first. One entry per work session: date, what changed, what is next. Not auto-loaded; read the top 3 entries when resuming.

## 2026-12-02 (Phase 1 — Architecture, AWS Terraform & Dual-Stack Skeleton)

- Authored `docs/architecture.md` and `docs/decisions.md` locking Topology A (`api-gateway` -> `graphql-gateway` virtual BFF -> `user`/`fleet`/`booking` subgraphs; gRPC east-west; switchable LB/router/sliding-window+burst rate limiter).
- Created AWS `dev` Terraform modules (`infra/aws/modules/{network,aurora,redis,ecs}`), `infra/gcp/` backup placeholder, and `1java/`, `2python/`, `ui-web/`, `contracts/` skeletons.
- Next: Phase 2 — define `contracts/proto/` and `contracts/graphql/`, then implement `user`, `fleet`, and `booking` services on SQLite/Aurora + gRPC in `1java/` and `2python/`.

## 2026-12-02 (Init)

- Project created from the `0base` template.
- Next: fill the `TODO`s in `README.md` and `AGENTS.md`.
