# Progress

> Handoff file for agents. Read this first in every session; update it before you stop. Keep it under 60 lines.

## Now

- **Phase**: P0 (browse the fleet). Planned 2026-12-10 (Dev Loop step 1 done). The user's "开始写" on 2026-12-10 is taken as the OK for the P0 task list.
- **Last task**: P0-4 (ui-web browse page), done 2026-12-10.
- **Next task**: none in P0; phase P0 check passes (`verify.py phase P0`). Planner decides next phase.
- **Branch**: `claude/hopeful-wright-hqcenz` (cloud session; no `phase/P0` branch).
- **Specs**: `docs/Tasks.md` section 2. Contract: `contracts/graphql/fleet.graphqls`. Seed: `contracts/seed/fleet.json`.
  Acceptance tests: `tests/acceptance/P0/` (locked).
- **Python env**: `.venv` at the repo root, `pip install -e "2python[dev]"` (from P0-1 on).

## Open questions for the user

1. P1 needs a `graphql-gateway`. Recommended: Apollo Router (a new dependency). See `docs/Roadmap.md` P1.
2. Assumptions A1 to A7 in `docs/Requirements.md` section 5, above all A3 (Python first, Java catches up in P4).

## Decisions made by agents (newest first)

- 2026-12-10 (P0-4): while filters refetch, the previous list stays visible (list is not cleared), otherwise the locked tests read 0 cards mid-load. `src/env.d.ts` declares `process` so no `@types/node` is needed. Vite proxy default target `http://localhost:9083`.
- 2026-12-10 (P0-3): GraphQL context is `{"session_factory": ...}` taken from `app.state`; `/graphql` is a Strawberry `GraphQLRouter` with the IDE off (POST only). Non-numeric ids are treated as not found. `Schema(...)` has no `enable_federation_2` arg in the installed Strawberry; it emits `@link` v2.11.
- 2026-12-10 (P0-2): `db.make_engine(url=None)` and `db.init_db(engine)` take the engine as a parameter (no module-level engine); the lifespan in `main.py` creates it and stores `app.state.session_factory`. `pyproject.toml` now uses `sqlalchemy[asyncio]` (adds `greenlet`, which SQLAlchemy asyncio needs).
- 2026-12-10 (P0-1): `start_stack` logs service output to a temp file (no pipe deadlock); POSIX stops via process group (`start_new_session`), Windows via `taskkill /T`. `pytest.ini_options` also sets `asyncio_default_fixture_loop_scope = "function"` to silence a warning.
- 2026-12-10 (P0-1): `verify.py` runs the unit tests (`logic`) first in every mode, and skips a pytest step when its directory has no `test_*.py`.

- 2026-12-10 (planner): the seed lives in `contracts/seed/fleet.json`, shared by both stacks, so black-box tests see the same data.
- 2026-12-10 (planner): acceptance and e2e tests are black box at the repo root (`tests/`), selected by `STACK=python|java`.
- 2026-12-10 (planner): check commands are Python scripts (`scripts/verify.py`, `scripts/dev.py`), not shell, so they run on Windows.
- 2026-12-10 (planner): in P0 the browser calls relative `/graphql`; the Vite dev server proxies it to fleet-service (`GRAPHQL_TARGET`).
- 2026-12-10 (planner): a reservation is for a specific vehicle; booking by class ("or similar") is P6; host-owned vehicles are P9.

## Known issues

- `verify.py` has no type check for Python (spec only asks pytest); `scripts/dev.py` and `verify.py` are untested on Windows.
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here.
