# Codex Review PR16 2027-01-01 Round 3

- PR: #16 `claude/p10-f1-reviews` (P10), head `e6bd56f`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/codex-pr16-20270101.txt` (git-ignored, on the PC only).
- Verdict: 1 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | Search must still show vehicles when ratings are unavailable. With `booking-service` down the gateway can return valid `data.vehicles` plus GraphQL errors on `rating` / `reviewCount`; `gql()` in `ui-web/src/graphql.ts` throws on any `body.errors`, so `BrowsePage` drops the whole page. Keep the vehicle data when only the rating fields fail (or retry without them); a real vehicle-query failure still shows the error. Breaks the "search works when ratings are unavailable" rule. | `ui-web/src/BrowsePage.tsx:38` | fixed (`Fix #16: round 3 finding 1`). Confirmed with booking-service stopped: HTTP 200, 20 vehicles, 40 errors with the path `["vehicles", "rating"]` / `["vehicles", "reviewCount"]`, and the page showed only the error. `gql()` takes the fields a page can do without; an error on any other field, without a path or without data fails as before. Tests: `graphql.test.ts` (3), `tests/e2e/ui-errors.spec.ts` (2) |
| 2 | P2 | Vehicle detail must still open when the review query fails. Without dates the page needed only `fleet`; `DETAIL_QUERY` now also asks `booking` for rating and reviews, and on their errors `gql()` drops a valid `data.vehicle`, so `vehicle.reviews ?? []` never degrades. Split the review query from the base detail, or keep the detail when only these optional fields fail. | `ui-web/src/DetailPage.tsx:22` | fixed (`Fix #16: round 3 finding 2`). Confirmed with booking-service stopped: `data.vehicle` is there, `rating`, `reviewCount` and `reviews` are `null` with one error each, and the page showed "Could not load this vehicle". Both detail queries name the three fields as optional (`gql()` of finding 1); with dates the quote is still needed. Test: `tests/e2e/ui-errors.spec.ts` (1) |
