# graphql-gateway

Hive Gateway on `:9081`. It serves `/graphql` and `/healthz`; every other path is 404.
The Python and Java stacks share it; only the subgraph addresses differ.

```text
cd graphql-gateway && npm install
FLEET_URL=http://localhost:9083 BOOKING_URL=http://localhost:9084 node compose.mjs   # writes supergraph.graphql (git-ignored)
npx hive-gateway supergraph --host localhost --port 9081
```

`compose.mjs` builds the supergraph from `contracts/graphql/*.graphqls`, not from running services,
so contracts that do not compose fail before anything starts. `python scripts/dev.py` does both steps.
