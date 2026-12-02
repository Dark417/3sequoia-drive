# `2python` - Agent Rules

> Rules for the Python sibling stack (`2python/`). Extends root `../AGENTS.md`.

## Stack & Conventions

- **Runtime**: Python 3.11+, FastAPI, Strawberry GraphQL (Federation v2), SQLAlchemy 2.0, `grpcio`.
- **Contract parity**: Must implement `../contracts/graphql/` and `../contracts/proto/` identically to `../1java/` (same GraphQL types, fields, arguments, and error semantics; HTTP ports `9080-9089`, gRPC ports `50062-50064`).
- **Switch markers**: Mark framework-specific lines with `# Python/FastAPI-specific:` and gateway strategy switches with `# [SWITCH: <NAME>]`.
- **Environment switch**: `APP_ENV=local` binds SQLite + `LocalCacheCounterStore`; `APP_ENV=dev` binds Aurora PostgreSQL + `RedisCounterStore`.

## Commands

| Task | Command |
|---|---|
| Install | `pip install -e ".[dev]"` (wired in Phase 2) |
| Run local | `python scripts/run_local.py` (wired in Phase 2-4) |
| Test | `pytest` (wired in Phase 2) |
