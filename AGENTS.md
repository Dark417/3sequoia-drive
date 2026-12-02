# 3sequoia-drive - Agent Rules

> Rules every AI agent follows in this project. Humans: see `README.md`.

## Index

- [1. Project](#1-project)
- [2. Core Rules](#2-core-rules)
- [3. What Loads When](#3-what-loads-when)
- [4. Commands](#4-commands)
- [5. Architecture Guardrails](#5-architecture-guardrails)
- [6. Housekeeping, Memory, History, Skills](#6-housekeeping-memory-history-skills)

---

## 1. Project

- **What**: **Sequoia Drive** — a car rental platform with GraphQL Federation north-south, gRPC east-west, and switchable AWS vs handwritten Load Balancer, Router, and Sliding-Window + Burst Rate Limiter.
- **Stacks**:
  - `1java/`: Java 21, Spring Boot 3, Netflix DGS (Federation v2), Spring Data JPA, `grpc-java` (HTTP `8080-8089`, gRPC `50052-50054`).
  - `2python/`: Python 3.11+, FastAPI, Strawberry (Federation v2), SQLAlchemy 2.0, `grpcio` (HTTP `9080-9089`, gRPC `50062-50064`).
  - `ui-web/`: React, TypeScript, Vite (`5173`), shared across both backend stacks.
  - `infra/`: AWS Terraform primary (`infra/aws/`, ECS + ALB + Aurora PostgreSQL + ElastiCache Redis; **offline validate only until asked**); GCP backup placeholder (`infra/gcp/`).
- **Environments**: `local` (`SQLite` + `Local Cache`) and `dev` (`Aurora PostgreSQL` + `Redis` on AWS ECS) only.
- **Layout**: see `README.md` section 2; update it whenever the layout changes.

## 2. Core Rules

These apply to every task. The detail is in `.agents/rules/ai-coding.md`.

- **Think before coding**: state assumptions; if the request has two readings, ask.
- **Simplicity first**: the least code that solves it; nothing unrequested.
- **Surgical changes**: every changed line traces to the request; no drive-by cleanup.
- **Goal-driven**: define a check that can pass or fail, and run it before saying done.
- **Stop and ask** before any of these:
  - deleting files, force-pushing, dropping data, or running `terraform apply`;
  - adding a dependency;
  - touching anything outside this folder;
  - handling secrets or credentials;
  - an ambiguity that changes the design.

## 3. What Loads When

| File | Loaded | How |
|---|---|---|
| `AGENTS.md` | always | every tool |
| `.agents/rules/*.md` | always | Claude Code imports them, Antigravity auto-loads them |
| `.agents/history.md` | on demand | read the top 3 entries when resuming work |
| `docs/index.md`, `docs/*` | on demand | read the index, then only the docs the task touches |
| `.agents/skills/*` | on task | name and description always; body when the task matches |

- Tools that do not load `.agents/rules/*.md` themselves (Codex, Gemini CLI, Cline) must read those files by name, skipping any already in context.

## 4. Commands

| Task | Command |
|---|---|
| Init Terraform (no backend) | `terraform -chdir=infra/aws init -backend=false` |
| Format-check Terraform | `terraform -chdir=infra/aws fmt -check -recursive` |
| Validate Terraform | `terraform -chdir=infra/aws validate` |
| Build & test `1java` | `cd 1java && ./gradlew test` (Phase 2+) |
| Build & test `2python` | `cd 2python && pytest` (Phase 2+) |

## 5. Architecture Guardrails

- **GraphQL-only north-south**: do not add REST business endpoints; only `/healthz` probes are plain HTTP.
- **Contract parity**: `contracts/graphql/` and `contracts/proto/` are the source of truth; `1java/` and `2python/` must keep identical schema names, arguments, and behavior, differing only in port blocks.
- **Switchable edge markers**: keep AWS passthrough and handwritten `LoadBalancer`, `Router`, and `SlidingWindowBurstRateLimiter` behind strategy interfaces marked with `[SWITCH: <NAME>]` comments.
- **Rate limiter planes**: seed rate-limit policies into memory at startup behind an `etcd`/`ZooKeeper` adapter port; store sliding-window + burst counters in `Local Cache` (`local`) or `Redis` (`dev`).

## 6. Housekeeping, Memory, History, Skills

- Stay inside this project folder unless asked; never commit secrets (`.env`, `*.tfvars`, keys).
- Changing stack, commands, or layout updates `README.md` and `AGENTS.md` in the same change.
- Adding or removing `.agents/rules/*.md` updates `CLAUDE.md` (and `1java/CLAUDE.md`, `2python/CLAUDE.md`) in the same change.
- **Memory** (`.agents/rules/memory.md`): one line per durable project fact (<50 lines).
- **History** (`.agents/history.md`): add a dated entry at the top after each work session.
- **Context** (`docs/`): add every new doc to `docs/index.md` with a "read when" line.
- **Skills** (`.agents/skills/<name>/SKILL.md`): never reuse a user-level skill name.
