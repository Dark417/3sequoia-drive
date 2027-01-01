# Codex Review PR16 2027-01-01

- PR: #16 `claude/p10-f1-reviews` (P10), head `97513e8`, base `origin/main` (PR #15 is merged).
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR16 2027-01-01.txt` (git-ignored, on the PC only).
- Verdict: 0 P1, 2 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | Python: `TripsPage` and `HostPage` ask for both `myReview` and `reviews` on every reservation; each resolver calls `_reviews`, which opens a session and runs one query. 500 reservations = 1,000 extra SQL queries per page, even with no reviews. Batch by reservation id with a request-scoped DataLoader and share the result between the two fields (AGENTS.md section 9, Runtime). | `2python/booking_service/schema.py:359-361` | open |
| 2 | P2 | Java: `reservationReviews` and `myReview` each call `reviewsOf`; a list read of both fields runs one query per reservation per field, synchronously (500 trips = 1,000 queries). Batch by reservation id the way `RatingsLoader` does and share between the two fields. | `1java/booking-service/src/main/java/com/sequoiadrive/booking/BookingFetchers.java:723-725` | open |
