# Sequoia Drive — Web UI (`ui-web`)

> Shared React + TypeScript + Vite web client. The browser only calls the relative `/graphql`; the Vite dev server proxies it to the chosen backend.

## Run

```bash
cd ui-web
npm install
npm run dev        # http://localhost:5173
npm run typecheck
npm test
```

Normally start everything with `python scripts/dev.py` from the repo root, which sets `GRAPHQL_TARGET` for you.

## Backend Target Switch

Set `GRAPHQL_TARGET` before `npm run dev` (default `http://localhost:9083`).

| Backend Stack | `GRAPHQL_TARGET` (P0: fleet-service) |
|---|---|
| `2python` (FastAPI + Strawberry) | `http://localhost:9083` |
| `1java` (Spring Boot + DGS) | `http://localhost:8083` |

From P1 the target becomes the `graphql-gateway`, and from P3 the `api-gateway`.

## Screens

- **Browse Fleet** (P0): filter vehicles by location and class.
- Later: checkout / reserve, My Rentals.
