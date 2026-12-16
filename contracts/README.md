# Shared Contracts

> Single source of truth for GraphQL schemas and east-west gRPC `.proto` contracts shared by `1java/`, `2python/`, and `ui-web/`.

## Layout

- `graphql/`: Subgraph SDL contracts (`user.graphqls`, `fleet.graphqls`, `booking.graphqls`) and composed supergraph schema (authored in Phase 2-3).
- `proto/`: Protobuf definitions (`fleet/v1/fleet.proto`, `user/v1/user.proto`, `payment/v1/payment.proto`) for synchronous microservice-to-microservice gRPC calls (authored in Phase 2).

## Rules

- Both `1java/` and `2python/` must match every type, field name, argument, and error code defined here.
- Update `contracts/` first whenever a cross-service or client-facing API changes.
