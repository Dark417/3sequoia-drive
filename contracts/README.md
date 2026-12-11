# Shared Contracts

> Single source of truth for GraphQL schemas and east-west gRPC `.proto` contracts shared by `1java/`, `2python/`, and `ui-web/`.

## Layout

- `graphql/`: Subgraph SDL contracts (`user.graphqls`, `fleet.graphqls`, `booking.graphqls`) and composed supergraph schema (authored in Phase 2-3).
- `proto/`: Protobuf definitions (`fleet/v1/fleet.proto`, `user/v1/user.proto`) for synchronous microservice-to-microservice gRPC calls (authored in Phase 2).

## Rules

- Both `1java/` and `2python/` must match every type, field name, argument, and error code defined here.
- Update `contracts/` first whenever a cross-service or client-facing API changes.

## Gateway Rules (all subgraphs, both stacks)

`graphql-gateway` refuses a request as a whole, before any subgraph is called, with a GraphQL error whose `extensions.code` is:

| Code | When |
|---|---|
| `TOO_MANY_MUTATIONS` | A mutation operation with more than 5 root fields (aliases and fragment spreads count; every field counts, whatever its name). Nothing is executed or stored. |

- The gateway also refuses a document of more than 1000 tokens (a parse error from the gateway, no stable code).
- Reason: the edge counts requests, not operations, and the gateway sends each root mutation field to its subgraph as a separate call, so one request could otherwise stand for dozens of writes and password hashes (playtest `261211-0208`, N2).
