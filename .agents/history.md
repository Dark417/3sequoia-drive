# Work History

> Newest first. One entry per work session: date, what changed, what is next. Not auto-loaded; read the top 3 entries when resuming.

## 2026-12-11 (P3 edge: playtest three rounds, evaluation passed, READY for the user; cloud session)

- Branch `claude/hopeful-wright-hqcenz`, a fast-forward of `phase/P3` (`c5eaa39`, tasks P3-1 to P3-6 built locally) plus 13 commits; nothing pushed to `phase/P3` or `main`.
- Playtest round 1 FAIL (S2: forged `X-Forwarded-For` bypassed the anonymous limit; S2: one 2500-alias query stalled a gateway replica). Fixed by P3-7 (`--no-proxy-headers`, probe `xff_spoof.py`, `maxTokens: 1000`) and P3-8 (login limit counts in process when `local-cache` is down; reserve text on 502 / 504).
- Round 2 found S2 N2 (70 `register` aliases in one request). First design (count in `user-service`) was wrong: Hive Gateway sends each root mutation field as its own subgraph call. Re-planned as a gateway rule, contract `TOO_MANY_MUTATIONS` (planner commits `703c41c`, `4c36350`), built by P3-9.
- Round 3 PASS WITH FINDINGS (0 S1, 0 S2). Evaluator PASS at `90382eb` with nine S3; P3-10 fixed four (circuit breaker for a hung `local-cache`, `[SWITCH: POLICY_SOURCE]`, `dev.py` stops children on SIGTERM, a test for six login aliases).
- `verify.py phase P3` `VERIFY OK` at `2e1274e` (379 unit, 7 gateway, 30 UI unit, 47 + 14 e2e, P0 16 + 6, P1 31 + 11, P2 56 + 10, P3 34 + 2).
- Next: the user's 10 minutes for P1, P2 and P3 (`READY` blocks in `PROGRESS.md`, P3 questions 3 to 5 are decisions); retro; merge; plan P4 (Java).

## 2026-12-10 (P1 closed and merged locally, P2 accounts built, playtest and evaluation passed)

- P1: fixed the S3 left after eval round 2 (P1-12, P1-13); `dev.py` refuses a port that already answers; three retro rules written; merged `phase/P1` into local `main` (no push).
- User decisions through Jarvis Decide: `argon2-cffi` + `PyJWT` for P2; merge locally and start P2; rental days stay real hours across clock changes.
- P2 design (`docs/Design Doc.md` 4.8), contract `user.graphqls`, acceptance tests `tests/acceptance/P2/`; built P2-1 to P2-6 on `phase/P2`: `sequoia_common/auth.py`, `user-service` (9082), gateway header forwarding, UI login and register, booking scoped to the signed-in customer, probes with accounts (I6, I7, `cross_account.py`).
- Playtest round 1 FAIL (S2: Log out off-screen at 375 px), fixed by P2-7 and P2-8 with six S3. Playtest round 2 PASS; evaluator round 1 PASS at `41ebf87` (`verify.py phase P2` `VERIFY OK`: 263 unit, 27 UI unit, 44 + 6 e2e, P0 16 + 6, P1 31 + 11, P2 56 + 10).
- Port 5173 was held by another project's Vite; `UI_PORT` added, runs used 5174.
- Next: fix the nine S3 from the evaluator; the user's 10 minutes with P1 and P2 (`READY` in `PROGRESS.md`); then merge `phase/P2` and plan P3 (api-gateway).

## 2026-12-10 (P1 booking built, playtest and evaluation passed, READY for the user)

- Built P1-1 to P1-7 on `phase/P1` with implementer subagents: hold table with `BEGIN IMMEDIATE`, fleet gRPC, `booking-service`, Hive Gateway, detail and trips pages, probes `invariants.py` and `double_booking.py`.
- Playtest round 1 FAIL (S2: times shown in UTC), fixed by P1-8 and P1-9. Evaluator round 1: P0 PASS, P1 FAIL (S2: blank detail page on a damaged link; S2: no location on trip rows), fixed by P1-10 and P1-11 after the planner extended the acceptance tests.
- Playtest round 2 PASS, evaluator round 2 PASS at `b8bc5c2`: `verify.py phase P1` `VERIFY OK` (135 unit, 15 UI unit, 33 + 2 e2e, P0 16 + 6, P1 31 + 11); 60 identical requests gave 1 booking.
- Open S3 (N1 to N3, four from eval round 2) and the daylight-saving question are in `PROGRESS.md`.
- Next: the user's 10 minutes with the `READY` block in `PROGRESS.md`; then retro, merge `phase/P1` into `main`, plan P2 (accounts).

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
