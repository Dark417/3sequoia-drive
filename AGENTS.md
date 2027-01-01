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
- [8. Branches and Sessions](#8-branches-and-sessions)
- [9. Code Review Rules](#9-code-review-rules)

---

## 1. Project

- **What**: **Sequoia Drive** — a car rental platform with GraphQL Federation north-south, gRPC east-west, and switchable AWS vs handwritten Load Balancer, Router, and Sliding-Window + Burst Rate Limiter.
- **Stacks**:
  - `1java/`: Java 21, Spring Boot 3, Netflix DGS (Federation v2), Spring Data JPA, `grpc-java` (HTTP `8080-8089`, gRPC `50052-50055`).
  - `2python/`: Python 3.11+, FastAPI, Strawberry (Federation v2), SQLAlchemy 2.0, `grpcio` (HTTP `9080-9089`, gRPC `50062-50065`).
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
  - an ambiguity that changes the design;
  - changing an existing interface, coordinate system, data format or saved-data layout;
  - choosing an external data source, API or service;
  - committing a data file over 500 KB, or adding a first-run download;
  - changing a user-facing default (start scene, controls, settings);
  - writing or changing tasks for a phase the user has not approved.
- **Agents do not make design decisions.** They decide only implementation details (names, internal structure) and log the notable ones in `docs/decisions.md`.
  - **Recommended option by default** (user, 2026-12-31: "可以，按推荐做"): a decision card does not stop the work. Write the card, take its recommended option at once, add a row to `docs/decisions.md` (By: recommended option, not yet seen by the user) and list it in the Progress entry's "For the user" line; the user may reverse it later.
    - Still blocked until the user answers: changing a locked test, deleting data, anything that costs money or deploys to a cloud, a new dependency, anything about security. For these: card, mark the task blocked, go on with tasks that do not depend on it.
- **Chat language**: reply to the user in Chinese in this project; technical and system terms stay in English. Code, commits and docs keep their own language.

## 3. What Loads When

| File | Loaded | How |
|---|---|---|
| `AGENTS.md` | always | every tool |
| `.agents/rules/*.md` | always | Claude Code imports them, Antigravity auto-loads them |
| `.agents/state/PROGRESS.md` | every session start | the top entry only; `scripts/session-start.sh` prints it |
| `.agents/history.md` | on demand | read the top 3 entries when resuming work |
| `docs/decisions.md` | on demand | before changing something a decision covers |
| `docs/index.md`, `docs/*` | on demand | read the index, then only the docs the task touches |
| `.agents/skills/*` | on task | name and description always; body when the task matches |

- Tools that do not load `.agents/rules/*.md` themselves (Codex, Gemini CLI, Cline) must read those files by name, skipping any already in context.
- Start every session with `sh scripts/session-start.sh` (section 8).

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
| Build & test `1java` | `cd 1java && ./gradlew test` (`gradlew.bat` on Windows) |
| Make or update one service's Postgres tables (P8) | `python scripts/migrate.py <user\|fleet\|booking\|payment> postgresql://user:password@host:port/database` (Flyway, JDK 21; a second run changes nothing). Column check against SQLite: `python -m pytest 2python/tests/db -q` (`PG_URL`, a role with CREATEDB) |
| Check the images (P8-F2) | `python scripts/image_check.py <python\|java\|gateway>` (needs a Docker daemon: GitHub Actions job `images`, or the PC; builds the five images of that stack from `2python/Dockerfile` or `1java/Dockerfile`, or the graphql-gateway image from `graphql-gateway/Dockerfile`, starts each, exit 0 = every `/healthz` is 200, no container runs as root, no image holds `.data/` or a `JWT_SECRET`; nothing is pushed; `java` runs `gradlew bootJar` first). One image by hand, from the repo root: `docker build -f 2python/Dockerfile --build-arg SERVICE=fleet_service -t sequoia-python-fleet-service .`; `docker build -f 1java/Dockerfile --build-arg SERVICE=fleet-service -t sequoia-java-fleet-service .` (after `cd 1java && ./gradlew bootJar`) |
| A stack from images (P8-F2-T4) | `python scripts/image_stack.py <python\|java>` (needs a Docker daemon with `docker compose` and JDK 21: GitHub Actions job `stack from images`, or the PC; builds the images, starts Postgres and Redis of `infra/local/compose.yaml`, makes and migrates the databases `sequoia_images_<service>`, starts the stack of `infra/local/images.compose.yaml` on the ports of `dev.py`, exit 0 = every `/healthz` is 200 and `tests/e2e/test_smoke.py` passes; it stops and removes its containers, the databases included) |
| Compare the two stacks | `python scripts/probes/parity.py` (starts each stack in turn; exit 0 = same answers) |
| Two Staff, one pick-up | `python scripts/probes/concurrent_pickup.py` (starts its own stack; exit 0 = exactly one won every time) |
| Twenty customers, one class | `python scripts/probes/concurrent_class.py` (starts its own stack; exit 0 = exactly as many booked as vehicles were free) |
| Kill booking in the middle (P7) | `python scripts/probes/crash_booking.py` (starts its own stack; exit 0 = after the clean-up no hold and no authorization is left over, and every reservation was charged its final total) |
| Change the dates and cancel at once | `python scripts/probes/change_vs_cancel.py` (starts its own stack; exit 0 = no hold missing, none left over) |
| Accept and decline at once (P9) | `python scripts/probes/accept_vs_decline.py` (starts its own stack; exit 0 = exactly one won every round, and fleet holds a CONFIRMED request once, a DECLINED one never) |

- `STACK=python` (default) or `STACK=java` selects which backend the scripts start and test.
- `DB=sqlite` (default) or `DB=postgres` (P8; anything else is a usage error): `dev.py`, `verify.py` and the probes. With `postgres` they read `PG_URL` (default `postgresql://sequoia:sequoia@localhost:5432/postgres`, a role with CREATEDB) and `REDIS_URL` (default `redis://localhost:6379/15`), migrate the databases (JDK 21) and set `*_DB_URL` and `GATEWAY_RL_STORE=redis` (a `GATEWAY_RL_STORE` already set is kept). `GATEWAY_RL_STORE=redis` (api-gateway) needs `REDIS_URL`; `user-service` counts logins in Redis whenever `REDIS_URL` is set (both stacks). The Redis counter contract is `python -m pytest 2python/tests/db -q`; `1java`: `cd 1java && REDIS_URL=redis://localhost:6379/15 ./gradlew :api-gateway:test :user-service:test` (without `REDIS_URL` its Redis tests are skipped). `verify.py` and the probes make four new databases and drop them again; `dev.py` keeps `sequoia_dev_<service>`. `tests/acceptance/P8` runs only with `DB=postgres`. `2python` starts this way from P8-F1-T3; `1java` from P8-F1-T5.
- In an image (P8-F2) a service listens on `0.0.0.0:$PORT` (default `8080`) and reads everything else from the environment, as above. `GRPC_HOST` (the image sets `0.0.0.0`): the address the gRPC servers listen on (both stacks); not set, both loopback addresses. `api-gateway` needs `GATEWAY_UPSTREAMS` and a counter store (`GATEWAY_RL_STORE=redis` with `REDIS_URL`, or `in_process`). The graphql-gateway image composes the supergraph when it starts, from `FLEET_URL`, `BOOKING_URL` and `USER_URL`.
- A local Postgres and Redis: on the PC `docker compose -f infra/local/compose.yaml up -d`; in a cloud container the distribution's `postgresql` and `redis-server` (`.agents/rules/memory.md`, Gotchas).
- `SEED_STAFF_EMAIL`: `user-service` makes that registered account `STAFF` when it starts (`APP_ENV=local` only, which `dev.py` sets). `verify.py phase P5` and later set it themselves.
- `SEED_ADMIN_EMAIL` (P6): the same for `ADMIN`, from `CUSTOMER` or `STAFF`. `verify.py phase P6` and later set it themselves. `fleet-service` needs `JWT_SECRET` from P6 on (`dev.py` sets it).
- `NO_SHOW_GRACE_HOURS` (default `24`, whole hours, `0` allowed): how long after the pick-up time `booking-service` marks a reservation `NO_SHOW`.
- `PLATFORM_FEE_PERCENT` (P10, default `20`, whole number `0` to `100`): the platform's share of a host's rent, read by `payment-service` at start and fixed in the ledger at each return (card D2); anything else refuses to start.
- gRPC ports and targets: `FLEET_GRPC_PORT` / `FLEET_GRPC_TARGET` (50063 python, 50053 java), `USER_GRPC_PORT` / `USER_GRPC_TARGET` (50062 python, 50052 java), `PAYMENT_GRPC_PORT` / `PAYMENT_GRPC_TARGET` (50065 python, 50055 java, from P7); `dev.py` sets them.

## 5. Architecture Guardrails

- **GraphQL-only north-south**: do not add REST business endpoints; only `/healthz` probes are plain HTTP.
- **Contract parity**: `contracts/graphql/` and `contracts/proto/` are the source of truth; `1java/` and `2python/` must keep identical schema names, arguments, and behavior, differing only in port blocks.
- **Switchable edge markers**: keep AWS passthrough and handwritten `LoadBalancer`, `Router`, and `SlidingWindowBurstRateLimiter` behind strategy interfaces marked with `[SWITCH: <NAME>]` comments.
- **Rate limiter planes**: seed rate-limit policies into memory at startup behind an `etcd`/`ZooKeeper` adapter port; store sliding-window + burst counters in `Local Cache` (`local`) or `Redis` (`dev`).

## 6. Housekeeping, Memory, History, Skills

- Stay inside this project folder unless asked; never commit secrets (`.env`, `*.tfvars`, keys).
- Scripts and paths work on Windows (Git Bash) and Linux: `sh` scripts, forward slashes, no drive letters or PowerShell-only steps in shared scripts.
- Changing stack, commands, or layout updates `README.md` and `AGENTS.md` in the same change.
- Adding or removing `.agents/rules/*.md` updates `CLAUDE.md` (and `1java/CLAUDE.md`, `2python/CLAUDE.md`) in the same change.
- **Memory** (`.agents/rules/memory.md`): one line per durable project fact (<50 lines).
- **Progress** (`.agents/state/PROGRESS.md`): where things stand now. Newest entry on top; agents read only the top entry.
  - Add a new entry with every task commit, in the same commit. Never edit an older entry.
  - The top entry must stand alone: every field filled, no "same as above". Format: the file's header.
- **History** (`.agents/history.md`): what happened. One entry per session, on top: done, decisions, next.
- **Decisions** (`docs/decisions.md`): one row per decision an agent or the user made, newest on top, with the reason.
- **Chat log** (`.chat-log/`): what the user asked and what the agent did, per request. Committed. Skill `project-chat-log`.
- **Task detail** (numbers, measurements, what was tried) goes in the task's notes in `tasks.json`, not in Progress or History.
- **Context** (`docs/`): add every new doc to `docs/index.md` with a "read when" line.
- **Skills** (`.agents/skills/<name>/SKILL.md`): never reuse a user-level skill name.
  - Exception: skills that ship with the base template (`update-base-project`, `project-chat-log`); the template copy is the source of truth.
- Explicit task instructions beat this file; this file beats user-level rules.

## 7. Autonomous Mode

Applies when working from `.agents/state/tasks.json` (interactive or `scripts/autorun.ps1`). It replaces "plan first and wait for OK" for tasks the user already approved.

- Trigger: when the user says `开工 P<n>` or `run phase P<n>`, execute `docs/Dev Loop.md` from step 0 as the orchestrator. That file is the single definition of the loop.
- Read the top entry of `.agents/state/PROGRESS.md` first; add a new top entry with every task commit. One task, one commit: `<task id>: <what>`.
- Inside an approved task: decide small things yourself and add a row to `docs/decisions.md`. Do not stop to ask.
- The user's call (a dependency outside the pre-approved list in `docs/Design Doc.md` 7.2, a changed locked test, cost, deleting data, security): mark the task `blocked` with the question in `notes`, continue with another task. Every other card, `contracts/` included: section 2, the recommended option.
- "Done" is `python scripts/verify.py` exiting 0, never your own claim. Never edit `tests/acceptance/**`, never add skip markers.
- Generated output goes to `reports/`, never to `docs/`. `docs/` holds design and planning only.
- Push only your session branch (section 8); never push to `main`, never force-push, never run `terraform apply`. Never read or write `.env*`.
- Roles: `implementer` (tier normal), `implementer-hard` (tier hard), `playtester`, `evaluator`; source in `setup/claude/agents/`, active once installed into `.claude/` (see `setup/README.md`).

## 8. Branches and Sessions

Plain idea: trunk-based. `main` plus short branches; every change reaches `main` through a pull request. Applies once the project has a git remote.

- **Two levels**: `main` (integration) and lane branches. No phase, device or develop branches.
  - Phases are tags, not branches: `p<n>-done` when the phase review passes; `played-p<n>` after the user plays or checks it.
- **Planning levels** (`docs/Tasks.md`): Phase `P<n>` is a milestone (weeks; ends with a demo, a review and a tag). Feature `F<m>` is an epic (days; one lane, one pull request). Task `T<k>` is a ticket (one session; one check, one commit). IDs: `P3-F2-T4`; a small project may skip features (`P3-4`).
  - The user approves each phase plan and, in business projects, each feature's spec (stories, acceptance, data model and API changes). Tasks belong to the agents.
- **Branch name**: `<agent>/p<phase>-<topic>-<x.y>`, where `<x.y>` is the lane's first task; with features: `<agent>/p<n>-f<m>-<topic>`. Examples: `claude/p2-heights-2.5`, `codex/p3-gateway-3.1`.
  - The device and the model are not in the name; they go in the Progress entry. Cloud sessions whose branch name the harness picks keep that name.
- **Lanes**: a lane is one branch, its draft pull request and its own folder; usually one feature. Default: one lane, in the main checkout.
  - The draft pull request's body claims the work: `Tasks: 3.1, 3.2` and `Touches: <folders or files>`.
  - A lane keeps its branch across sessions, tools, devices and model switches until the pull request merges. A new phase inside the same lane does not start a new branch.
- **Parallel lanes** (several agents or sessions at once): `sh scripts/lane.sh new <branch> "<tasks>" "<touches>"` makes a worktree folder next to the repo (`../<repo>.lanes/<branch>`), the branch, the claim and the draft pull request.
  - One session per lane folder at a time. A lane takes only tasks no other open pull request claims, and avoids files another lane touches; shared files (config, types, docs index) change in one lane only.
  - At most 3 lanes. Each lane installs its own dependencies and uses its own dev-server port.
  - Merge order: whichever lane is green first; the next one merges `main` in and reruns its check. `.gitattributes` keeps both sides of Progress, history, decisions and chat log on merge.
  - After the merge: `sh scripts/lane.sh done <branch>` removes the folder.
- **Start of a session** (every tool, every device, every model): run `sh scripts/session-start.sh` first; Claude Code runs it for you from a hook. It reports interrupted work, lists the open lanes, picks this folder's lane and prints that lane's top Progress entry.
  - Lane labelled `needs-review`: on the PC, review it (skill `review-code`), fix, merge.
  - This folder is on an open lane: continue there.
  - Several lanes and this folder is on none: ask the user which lane.
  - No lane: branch from the latest `origin/main` with a new name.
- **During the session**: a start mark before each task, a WIP checkpoint about every 20 minutes, a commit after every task whose check passes (`.agents/rules/session-start.md`). One task id per finished-task commit. The first push opens the draft pull request; later pushes add to it.
- **Interruptions** (usage limit, model switched in the UI, crash): the next "continue", in the same chat or a new one, reruns the script and finishes the interrupted task from git, not from the chat. Never discard uncommitted changes you did not make in this session.
- **Git hooks** (`.githooks/`, installed by `scripts/session-start.sh`, active in every tool): `pre-commit` refuses a commit that changes code without a new Progress entry; `post-commit` pushes the lane's branch. Never bypass them with `--no-verify`.
- **No `gh` (some cloud tools)**: push anyway; write `PR: none (no gh)` in the Progress entry and "open a pull request for <branch>" in its "For the user" line. Never stack a new branch on an unmerged one.
- **Phase gate** (`.githooks/commit-msg`): a commit whose task id would put a third unmerged phase on the branch is refused. Stop, label `needs-review`, hand off.
- **Before merging**: `git fetch`; if `origin/main` moved, merge it into your branch (never rebase) and run the check again. Merge only when it is green: never with a red check, an open P1 finding, or a locked test edited without the user's approval.
- **Review**: entry points on the PC (Claude Code, a Claude chat linked to the PC, Codex, Gemini, Antigravity) run skill `review-code` before merging. A cloud session cannot (the reviewers live on the PC): it labels its pull request `needs-review`, with the time in the pull request body.
  - **Who merges** (user, 2026-12-15): PC on, review first; PC off, merge on green and review afterwards. The PC job reviews every `needs-review` pull request (hourly) and labels it `needs-fixes` or `reviewed`. A cloud session merges (`gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge -f merge_method=merge`) when the label is `reviewed`, or when `needs-review` is older than 60 minutes with no review.
  - Merged without a review: label it `review-pending`; the first task of the next lane is "review pending for PR #<n>". The PC job reviews it later and writes the findings into the current lane's inbox.
  - After a merge that ends a phase: tag `p<n>-done`; the next lane starts from `main`.
  - A phase evaluation done by the same agent, or the same vendor, is a self-check: write `READY (self-check)`. Only a review by another vendor on the PC counts as a review.
- **Review findings**: reports go in `reports/review/` (committed). The pull request label is the state: `needs-review` (waiting for review) → `needs-fixes` (findings listed) → `needs-review` → `reviewed` → merge; `review-pending` = merged, review still to come.
  - The fixer verifies each finding first (reproduce it or confirm it in the code), fixes the confirmed ones and marks every finding in the report: fixed, rejected with the reason, or needs the user.
  - Fix commits are `Fix #<pr>: <finding>`; they pass the phase gate.
  - GitHub Codex review (if installed) reads the Code Review Rules section below; ask for a re-review after fixes with a `@codex review` comment.
- **Run limits**: an unattended run stops at the end of a phase or after 2 hours, whichever comes first, and also when every remaining task is blocked. On stopping: a new top Progress entry, everything pushed, and the stop reason plus what the user must do in its "For the user" line and in the run's last message.
- **End of a session**: clean working tree, everything pushed, a new top entry in `.agents/state/PROGRESS.md`, a new top entry in `.agents/history.md`.
- **Push rules**: push only your lane's branch; never `main`, never forced, never rebase a branch that was pushed.
- **GitHub (optional, public repos only)**: a ruleset on `main` (pull request required, no force push, no deletion) enforces this for every tool. Skill `project-init-update` adds it when it creates a public repo.

## 9. Code Review Rules

Read by GitHub Codex review and skill `review-code`. Each rule: the risk, then the safe path.

### Correctness

- Behavior that misses the task's acceptance check in `docs/Tasks.md` or the phase exit list is a bug, even when the tests pass.
- A changed existing interface, coordinate system or data format needs a row in `docs/decisions.md`; interfaces are add-only.

### Tests

- A test that passes without exercising what it names (stubbed subject, checks only existence or distance) is a finding.

### Runtime

- Work at startup or in a hot loop whose cost grows with data size is a finding; say the size it breaks at.
- Anything that works only on Windows or only on Linux (paths, shell) is a finding.
