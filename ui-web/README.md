# Sequoia Drive — Web UI (`ui-web`)

> Shared React + TypeScript + Vite web client that runs unchanged against either `1java` (`:8080/graphql`) or `2python` (`:9080/graphql`).

## Backend Target Switch

| Backend Stack | `VITE_GRAPHQL_URL` |
|---|---|
| `1java` (Spring Boot + DGS) | `http://localhost:8080/graphql` |
| `2python` (FastAPI + Strawberry) | `http://localhost:9080/graphql` |
| `dev` (AWS ALB) | `https://<alb-dns>/graphql` |

## Planned Screens (Phase 5)

- **Browse Fleet**: filter available vehicles by location, dates, and class.
- **Checkout / Reserve**: hold and book a vehicle in one federated GraphQL mutation/query flow.
- **My Rentals**: inspect active and past reservations (`Booking + Vehicle + User` federated query).
