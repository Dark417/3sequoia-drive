# Work History

> Newest first. One entry per work session: date, what changed, what is next. Not auto-loaded; read the top 3 entries when resuming.

## 2026-12-10 (P0 verified on Windows, project update from base, P1 designed and planned)

- Merged the cloud branch into `main`; brought the project up to date with `0base` (Round Summary rule, `update-base-project` skill).
- Ran `verify.py phase P0` on Windows for the first time: fixed `scripts/dev.py` (leaked log handle, servers now bind `localhost` so `::1` works; API acceptance went from 97 s to 1 s).
- P1 decisions: Hive Gateway for `graphql-gateway`; P0 playtest and evaluation folded into the end of P1.
- P1 design: `docs/Design Doc.md` section 4; contracts `booking.graphqls`, `fleet/v1/fleet.proto`, `fleet.graphqls` (DateTime, availability arguments).
- P1 plan: 7 tasks in `tasks.json` and `docs/Tasks.md` section 3; acceptance tests `tests/acceptance/P1/` (31 API, 6 browser), failing until built.
- Next: task loop P1-1 to P1-7 on branch `phase/P1`, then playtester and evaluator.

## 2026-12-10 (Framework from g-rainierdrive, plan P0 to P10, P0 tasks built)

- Copied the dev framework from `Dark417/g-rainierdrive` and adapted it: `docs/Dev Loop.md`, `.agents/state/` (`tasks.json`, `PROGRESS.md`), `setup/claude/` (agents, hooks, settings), `scripts/autorun.ps1`, locked `tests/acceptance/P<n>/`.
- Wrote `docs/Requirements.md` (rental company first, Turo-style hosts from P9), `docs/Roadmap.md` (P0 to P10), `docs/Design Doc.md`, `docs/Tasks.md` (P0), `contracts/graphql/fleet.graphqls`, `contracts/seed/fleet.json`.
- Built P0 tasks P0-1 to P0-4 with implementer subagents: `scripts/verify.py` + `scripts/dev.py`, `2python/fleet_service` (SQLite, seed, Federation v2 subgraph), `ui-web` browse page. `python scripts/verify.py phase P0` passes (16 API + 6 browser acceptance tests).
- Not done for P0: playtester run, evaluator review, the user's own 10 minutes (Dev Loop steps 3 to 5).
- Next: the user answers the open questions in `PROGRESS.md` (gateway choice for P1, assumptions A1 to A7); then close P0 and plan P1 (booking, gRPC hold, graphql-gateway).

## 2026-12-09 (Requirements Doc)

- Authored `docs/requirements.md` (renamed `docs/requirements-local-draft.md` on 2026-12-10 when the cloud `docs/Requirements.md` landed): roles, 43 functional requirements (`FR-1`..`FR-43`), screens, and 10 light `local` non-functional requirements; indexed in `docs/index.md`.
- Next: review the open questions in section 8, then Phase 2 contracts (`contracts/graphql/`, `contracts/proto/`) derived from the `FR` list.

## 2026-12-09 (Claude Remote Control)

- Started `claude rc`, confirmed project trust, and verified `Connected` in `same-dir` mode.

- Next: connect from Claude Code on the web or the Claude mobile app.

## 2026-12-02 (Phase 1 — Architecture, AWS Terraform & Dual-Stack Skeleton)

- Authored `docs/architecture.md` and `docs/decisions.md` locking Topology A (`api-gateway` -> `graphql-gateway` virtual BFF -> `user`/`fleet`/`booking` subgraphs; gRPC east-west; switchable LB/router/sliding-window+burst rate limiter).
- Created AWS `dev` Terraform modules (`infra/aws/modules/{network,aurora,redis,ecs}`), `infra/gcp/` backup placeholder, and `1java/`, `2python/`, `ui-web/`, `contracts/` skeletons.
- Next: Phase 2 — define `contracts/proto/` and `contracts/graphql/`, then implement `user`, `fleet`, and `booking` services on SQLite/Aurora + gRPC in `1java/` and `2python/`.

## 2026-12-02 (Init)

- Project created from the `0base` template.
- Next: fill the `TODO`s in `README.md` and `AGENTS.md`.
