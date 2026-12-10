# Progress

> Handoff file for agents. Read this first in every session; update it before you stop. Keep it under 60 lines.

## READY (pending review): P0 (browse the fleet), 2026-12-10

- **Start**: `python scripts/dev.py`, then open `http://localhost:5173`. First time: see "Install" in `README.md` section 5.
- **This phase added**: fleet-service (Python, SQLite, 4 locations, 20 vehicles, GraphQL Federation v2 subgraph on `:9083`); a browse page with location and class filters, an empty state and an error state.
- **Evidence**: `python scripts/verify.py phase P0` prints `VERIFY OK` (6 unit, 4 UI unit, 3 e2e, 16 + 6 acceptance), re-run by the orchestrator after each task.
- **Not done yet**: playtester run and evaluator review (Dev Loop steps 3 and 4); nothing was run on Windows.
- **Questions for the user (yes / no)**:
  1. Does `python scripts/dev.py` start both servers on your Windows machine, and does Ctrl+C stop both?
  2. Does the page look like a rental site you would use (layout, card content, price format)?
  3. Are the seeded locations and cars the right kind of data (DFW, Love Field, Plano, Austin)?
  4. Python first, Java in P4: OK?
  5. Apollo Router as the `graphql-gateway` in P1: OK?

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

- `scripts/dev.py` did not exit on SIGINT when run in the background of a non-interactive shell (P0-4 implementer); not checked in an interactive terminal or on Windows.

- `verify.py` has no type check for Python (spec only asks pytest); `scripts/dev.py` and `verify.py` are untested on Windows.
- `setup/claude/` is not installed into `.claude/`; `scripts/autorun.ps1` and the Stop hook are untested here.
