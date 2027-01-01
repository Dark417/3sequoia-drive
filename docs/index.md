# Docs Index

> Design and planning docs only. Generated output (playtest reports, evaluator verdicts) lives in `reports/`, never here. Not auto-loaded: read this index first, then only the docs the task touches.
> Precedence on conflict: Requirements, then `contracts/`, then architecture and Design Doc, then Roadmap (phase numbering), then Tasks.

## Docs

| Doc | Read when |
|---|---|
| [requirements-local-draft.md](requirements-local-draft.md) | Earlier local draft (2026-12-09), superseded candidate for [Requirements](Requirements.md). Deciding what a feature should do or show, which role may use it, or what `local` must satisfy (`FR-n`, `NFR-n`) |
| [architecture.md](architecture.md) | Working on gateway topology, GraphQL Federation, gRPC flows, switchable LB/router/rate-limiter, or `local` vs `dev` wiring |
| [decisions.md](decisions.md) | Checking why an architectural, protocol, datastore, or cloud choice was made before proposing alternatives |
| [Requirements](Requirements.md) | Deciding what a customer, staff member, admin or host sees and does: F1 to F8, non-functional requirements, out of scope, open assumptions |
| [Roadmap](Roadmap.md) | Planning or starting a phase: goals, tasks and exit criteria for P0 to P10 (rental company first, Turo-style hosts from P9) |
| [Design Doc](Design%20Doc.md) | Before any code work: directory layout, domain model, the P1 booking path (hold atomicity, write order, pricing, error codes, gateway), service rules, test layers, invariants, command contract, pre-approved dependencies |
| [Tasks](Tasks.md) | Building a phase (P0 to P7, P9, P10 and the first half of P8; P5 in section 7, P6 in 8, P7 in 10, P9 in 11, P10 in 12, P8-F1 and P8-F2 in 13): one task per commit, ports, seed, UI test ids |
| [Dev Loop](Dev%20Loop.md) | Starting or resuming a phase (`开工 P<n>`): roles, steps 0 to 6, task order, stop conditions, when to ask the user |
| [P5 Plan](proposals/P5%20Plan.md) | Approved 2026-12-14 (tasks in Tasks section 7): P5 counter (roles, profile, pick-up, return, late fee, no-show): features, acceptance, data model and API changes, decision cards D1 to D7 |
| [P6 Plan](proposals/P6%20Plan.md) | Approved by the user (2026-12-15): P6 fleet (Admin vehicles, locations, rates, maintenance; search sort; change dates; book by class): features, acceptance, data model and API changes, decision cards D1 to D8 |
| [P7 Plan](proposals/P7%20Plan.md) | Approved 2026-12-15 (tasks in Tasks section 10): price line items, discounts, options, one-way, `payment-service` (authorize, capture, void); decision cards D1 to D8 |
| [P8 Plan](proposals/P8%20Plan.md) | P8-F1 and P8-F2 approved 2027-01-01 (tasks in Tasks section 13), P8-F3 and P8-F4 not: cloud (Postgres, Redis, images, AWS, GCP), what is wrong in today's Terraform, cost; decision cards D1 to D8 |
| [P9 Plan](proposals/P9%20Plan.md) | Approved 2026-12-15 (tasks in Tasks section 11): host vehicles, calendar, `PENDING` requests; decision cards D1 to D8 |
| [P10 Plan](proposals/P10%20Plan.md) | Approved 2026-12-15 (tasks in Tasks section 12): reviews, ratings, host earnings; decision cards D1 to D6 |
| [After P10 Plan](proposals/After%20P10%20Plan.md) | Proposed, not chosen: what comes after P10 (free half of P8, all of P8, P11 messages, or wrap-up); decision cards N1 to N3. Read when deciding the next lane |
