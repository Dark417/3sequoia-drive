# 3sequoia-drive - Agent Rules

> Rules every AI agent follows in this project. Humans: see `README.md`.

## Index

- [1. Project](#1-project)
- [2. Core Rules](#2-core-rules)
- [3. What Loads When](#3-what-loads-when)
- [4. Commands](#4-commands)
- [5. Architecture Guardrails](#5-architecture-guardrails)
- [6. Housekeeping, Memory, History, Skills](#6-housekeeping-memory-history-skills)
- [7. Autonomous Mode](#7-autonomous-mode)

---

## 1. Project

- **What**: **Sequoia Drive** — a car rental platform with GraphQL Federation north-south, gRPC east-west, and switchable AWS vs handwritten Load Balancer, Router, and Sliding-Window + Burst Rate Limiter.
- **Stacks**:
  - `1java/`: Java 21, Spring Boot 3, Netflix DGS (Federation v2), Spring Data JPA, `grpc-java` (HTTP `8080-8089`, gRPC `50052-50054`).
  - `2python/`: Python 3.11+, FastAPI, Strawberry (Federation v2), SQLAlchemy 2.0, `grpcio` (HTTP `9080-9089`, gRPC `50062-50064`).
  - `ui-web/`: React, TypeScript, Vite (`5173`), shared across both backend stacks.
  - `infra/`: AWS Terraform primary (`infra/aws/`, ECS + ALB + Aurora PostgreSQL + ElastiCache Redis; **offline validate only until asked**); GCP backup placeholder (`infra/gcp/`).
- **Environments**: `local` (`SQLite` + `Local Cache`) and `dev` (`Aurora PostgreSQL` + `Redis` on AWS ECS) only.
- **Product**: a rental company first (branches, company fleet, like Hertz or Enterprise); peer-to-peer host listings (like Turo) from P9.
- **Docs**: `docs/index.md` routes to Requirements (what), Design Doc and architecture (how), Roadmap (phases P0 to P10), Tasks.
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
- **Chat language**: reply to the user in Chinese in this project; technical and system terms stay in English. Code, commits and docs keep their own language.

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
| Install | `python -m venv .venv`, activate it, `pip install -e "2python[dev]"`, `npm install`, `cd ui-web && npm install`, `cd graphql-gateway && npm install` |
| Run the local stack | `python scripts/dev.py` (UI on `:5173`) |
| Fast check | `python scripts/verify.py logic` (typecheck + unit tests) |
| Task done check | `python scripts/verify.py` (adds a live local stack and `tests/e2e`) |
| Phase check | `python scripts/verify.py phase P<n>` (adds `tests/acceptance/P0..P<n>`) |
| Init Terraform (no backend) | `terraform -chdir=infra/aws init -backend=false` |
| Format-check Terraform | `terraform -chdir=infra/aws fmt -check -recursive` |
| Validate Terraform | `terraform -chdir=infra/aws validate` |
| Build & test `1java` | `cd 1java && ./gradlew test` (P4+) |

- `STACK=python` (default) or `STACK=java` selects which backend the scripts start and test.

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
  - Exception: skills that ship with the base template (`update-base-project`); the template copy is the source of truth.
- Explicit task instructions beat this file; this file beats user-level rules.

## 7. Autonomous Mode

Applies when working from `.agents/state/tasks.json` (interactive or `scripts/autorun.ps1`). It replaces "plan first and wait for OK" for tasks the user already approved.

- Trigger: when the user says `开工 P<n>` or `run phase P<n>`, execute `docs/Dev Loop.md` from step 0 as the orchestrator. That file is the single definition of the loop.
- Read `.agents/state/PROGRESS.md` first; update it before stopping. One task, one commit: `<task id>: <what>`.
- Inside an approved task: decide small things yourself and log them in `PROGRESS.md`. Do not stop to ask.
- The user's call (a dependency outside the pre-approved list in `docs/Design Doc.md` 7.2, a change to `contracts/`, cost, deleting data): mark the task `blocked` with the question in `notes`, continue with another task.
- "Done" is `python scripts/verify.py` exiting 0, never your own claim. Never edit `tests/acceptance/**`, never add skip markers.
- Generated output goes to `reports/`, never to `docs/`. `docs/` holds design and planning only.
- Never push to `main`, never force-push, never run `terraform apply`. Never read or write `.env*`.
- Roles: `implementer` (tier normal), `implementer-hard` (tier hard), `playtester`, `evaluator`; source in `setup/claude/agents/`, active once installed into `.claude/` (see `setup/README.md`).
