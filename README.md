# Sequoia Drive (`3sequoia-drive`)

> Dual-stack car rental platform (`1java` and `2python` sharing one `ui-web` and `contracts/`), built first for local systems engineering and structured for AWS ECS (`dev`) and commercial production.

## Index

- [1. What This Is](#1-what-this-is)
- [2. Directory Structure](#2-directory-structure)
- [3. Stack Comparison: `1java` Versus `2python`](#3-stack-comparison-1java-versus-2python)
- [4. How AI Tools Read This Project](#4-how-ai-tools-read-this-project)
- [5. Run And Validate](#5-run-and-validate)

---

## 1. What This Is

- **Purpose**: A car rental web app (**Sequoia Drive**) with GraphQL Federation north-south, gRPC east-west, and switchable AWS vs handwritten Load Balancer, L7 Router, and Sliding-Window + Burst Rate Limiter.
- **Environments**: `local` (`SQLite` + `Local Cache`) and `dev` (`AWS ECS Fargate` + `Aurora PostgreSQL` + `ElastiCache Redis`; GCP reserved under `infra/gcp/`).
- **Status**: Phase 1 complete (`infra/aws/`, `infra/gcp/`, architecture spec, and sibling skeletons).

## 2. Directory Structure

One shared contract and instruction tree drives two sibling backend stacks and one shared web frontend.

```text
3sequoia-drive/
  README.md            human overview, layout, and stack comparison
  AGENTS.md            project-wide rules every AI agent follows
  CLAUDE.md            @ import pointer for Claude Code
  contracts/           shared GraphQL SDL and east-west gRPC .proto files
  infra/
    aws/               Terraform for dev (VPC, ECS+ALB, Aurora PG, Redis)
    gcp/               backup cloud placeholder and service mapping
  1java/               Java 21 + Spring Boot 3 + Netflix DGS + JPA + gRPC (:8080)
  2python/             Python 3.11 + FastAPI + Strawberry + SQLAlchemy + gRPC (:9080)
  ui-web/              React + TypeScript + Vite web app (:5173)
  .agents/             always-loaded rules, memory, history, and project skills
  docs/                architecture spec and decision log (on demand)
```

## 3. Stack Comparison: `1java` Versus `2python`

Both siblings expose identical GraphQL types, fields, arguments, and gRPC contracts so `ui-web/` switches backends by changing one URL.

| Concern | `1java` (`:8080-8089`) | `2python` (`:9080-9089`) |
|---|---|---|
| Framework & DI | Spring Boot 3 (`@Configuration`) | FastAPI (`Depends` + lifespan) |
| GraphQL Subgraphs | Netflix DGS (Federation v2) | Strawberry GraphQL (Federation v2) |
| ORM (`SQLite` / `Aurora`) | Spring Data JPA / Hibernate | SQLAlchemy 2.0 async |
| East-West RPC | `grpc-java` (`:50052-50054`) | `grpcio.aio` (`:50062-50064`) |
| Switchable Edge GW | `api-gateway` (`:8080`) | `api-gateway` (`:9080`) |

Pick: Run `2python` for rapid iteration on systems algorithms, or `1java` to compare enterprise JVM annotations and thread/reactive models side by side.

## 4. How AI Tools Read This Project

| Tool | Instructions | Rule files | Skills |
|---|---|---|---|
| Claude Code | `CLAUDE.md` | imported by `CLAUDE.md` | `.claude/skills` (link) |
| Codex | `AGENTS.md` | read by name | `.agents/skills` |
| Gemini CLI | `AGENTS.md` (needs `context.fileName`) | read by name | `.agents/skills` |
| Antigravity | `AGENTS.md` | auto-loaded from `.agents/rules/` | `.agents/skills` |
| Cline | `AGENTS.md` | read by name | `.claude/skills` (link) |

- Both `1java/` and `2python/` carry their own `README.md`, `AGENTS.md`, and `CLAUDE.md` extending root rules.

## 5. Run And Validate

| Task | Command |
|---|---|
| Validate AWS Terraform | `terraform -chdir=infra/aws validate` |
| Format check Terraform | `terraform -chdir=infra/aws fmt -check -recursive` |
| Run `1java` (`local`) | Wired in Phases 2-4 (`1java/`) |
| Run `2python` (`local`) | Wired in Phases 2-4 (`2python/`) |
| Run `ui-web` (`local`) | Wired in Phase 5 (`ui-web/`) |
