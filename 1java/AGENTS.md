# `1java` - Agent Rules

> Rules for the Java sibling stack (`1java/`). Extends root `../AGENTS.md`.

## Stack & Conventions

- **Runtime**: Java 21, Spring Boot 3, Netflix DGS (Federation v2), Spring Data JPA, `grpc-java`.
- **Contract parity**: Must implement `../contracts/graphql/` and `../contracts/proto/` identically to `../2python/` (same GraphQL types, fields, arguments, and error semantics; HTTP ports `8080-8089`, gRPC ports `50052-50054`).
- **Switch markers**: Mark framework-specific lines with `// Java/Spring-specific:` and gateway strategy switches with `// [SWITCH: <NAME>]`.
- **Environment switch**: `APP_ENV=local` binds SQLite + `LocalCacheCounterStore`; `APP_ENV=dev` binds Aurora PostgreSQL + `RedisCounterStore`.

## Commands

| Task | Command |
|---|---|
| Build | `./gradlew build` (wired in Phase 2) |
| Run local | `./gradlew bootRun` per service or root local runner (Phase 2-4) |
| Test | `./gradlew test` (wired in Phase 2) |
