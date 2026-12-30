# Codex Review PR15 2026-12-29 Round 3

- PR: #15 `claude/p9-f1-listings` (P9), head `f427c39`, base `origin/main` (the range includes the merged P7 branch).
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR15 2026-12-29 Round 3.txt`.
- Verdict: 0 P1, 2 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | After a customer cancels a confirmed host reservation, `cancel()` updates only `status` and keeps the `pickupAddress` read earlier; the page shows the host's private address only when it is non-empty, so it stays on screen under `CANCELLED` until a reload. Clear the address on a successful cancel, and show it only in the states `booking.graphqls` allows (`CONFIRMED`, `ACTIVE`, `COMPLETED`). | `ui-web/src/TripsPage.tsx:93` | fixed (confirmed by a red e2e test in `tests/e2e/ui-errors.spec.ts`) |
| 2 | P2 | A `PENDING` request cannot be withdrawn from the Trips page: the cancel button shows only for `CONFIRMED`, though `cancelReservation` accepts `PENDING -> CANCELLED`. The customer cannot free the vehicle and the payment authorization from the UI. Show the cancel action for `PENDING` too; keep date changes `CONFIRMED` only. | `ui-web/src/TripsPage.tsx:110-114` | fixed (confirmed by a red e2e test in `tests/e2e/ui-errors.spec.ts`) |