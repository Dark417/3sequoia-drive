# Codex Review PR14 2026-12-24 Round 2

- PR: #14 `claude/p7-f1-pricing` (P7), head `0657f83`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR14 2026-12-24 Round 2.txt`.
- Verdict: 1 P1, 1 P2 → label `needs-fixes`.
- Fixes (cloud, 2026-12-24 21:00): finding 2 fixed; finding 1 still open (next session, both stacks).
- Finding 1 (cloud, 2026-12-24 21:10): confirmed in the code on both stacks, but any fix refuses a `pickUp` the contract allows ("The pick-up time is not checked"): a change to `contracts/`, the user's call (AGENTS.md 7). Decision card PR14-R2-1 in the inbox; `needs-fixes` stays until it is answered and fixed.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | An early one-way pick-up and return moves the vehicle away from a location where another live reservation still needs it. `create_hold` only excludes conflicts from the booked pick-up time, and `pick_up` does not check the pick-up time: a vehicle at A booked today to tomorrow, plus a one-way A to B from the day after, can be picked up and returned today on the second booking, which moves the vehicle to B and leaves the first booking at A with no car. Check other holds in the early window before a one-way pick-up, the same on both stacks (AGENTS.md section 5). | `2python/fleet_service/holds.py:123-124` (and the Java equivalent) | needs the user: confirmed (`create_hold` checks a one-way hold only from its `start_at`; `pick_up` and `Counter.java` do not check the time, as the contract says). Card PR14-R2-1 |
| 2 | P2 | After a change of options or drop-off, a failed re-quote keeps the old quote and clears `pricing`, so Book is enabled again and `go()` sends the new choices with the old `quote.totalCents`. When both totals match, the backend raises no `PRICE_CHANGED` and the customer books lines the page never showed. Remember which choices the quote is for; allow Book only after the current choices are quoted. | `ui-web/src/BookingBox.tsx:99-103` | fixed (Fix #14: round 2 finding 2): confirmed with a browser test that was red before (`tests/e2e/ui-errors.spec.ts`); BookingBox remembers the extras its quote is for and Reserve stays disabled until the current ones are priced |