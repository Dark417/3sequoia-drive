# Codex Review PR16 2026-12-31

- PR: #16 `claude/p10-f1-reviews` (P10), head `103dfa7`, base `origin/claude/p9-f1-listings` (the PR's own base; PR #15's changes are reviewed in its own report).
- Reviewer: Codex CLI (`codex review --base origin/claude/p9-f1-listings`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR16 2026-12-31.txt`.
- Verdict: 0 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | The review form limits text by UTF-16 code units. The browser's `maxLength={1000}` counts code units, while `contracts/graphql/booking.graphqls:198` allows up to 1000 Unicode code points after trimming; 500 emoji already fill the box although the API would take 500 more. Drop the native limit and check by the contract's rule (code points, after trimming), or let the API check and show its error. | `ui-web/src/Reviews.tsx:95` | fixed (the `Fix #16: finding 1` commit): confirmed in the code; red vitest first (`reviewTextFits`). The native `maxLength` is gone; the form checks the contract's rule (1000 code points, spaces U+0020 at both ends not counted) before the call and shows the `INVALID_REVIEW` text; the API still checks |