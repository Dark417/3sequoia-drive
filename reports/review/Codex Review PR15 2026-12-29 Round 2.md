# Codex Review PR15 2026-12-29 Round 2

- PR: #15 `claude/p9-f1-listings` (P9), head `fbfeb1b`, base `origin/main`.
- Reviewer: Codex CLI (`codex review --base origin/main`), on the PC, static review (no tests run).
- Raw output: `reports/review/raw/Codex Review PR15 2026-12-29 Round 2.txt`.
- Verdict: 1 P1, 1 P2 → label `needs-fixes`.

| # | Severity | Finding | File | Status |
|---|---|---|---|---|
| 1 | P1 | A company vehicle can be booked one-way to a host's private pick-up point. `locations` hides `H-` locations, but a customer sees the id on a host vehicle's `location.id`. Used as `dropoffLocationId` for a company vehicle, `GetLocation` and `_one_way_to` only check that the row exists: the booking succeeds, and at the return `move_vehicle` moves the company vehicle to a place not in the branch list; a later host edit of the city moves it too. Exclude private pick-up points both when reading the drop-off and when writing the hold, on both stacks (AGENTS.md section 5, contract parity). | `2python/fleet_service/catalogue.py:176-180` | open |
| 2 | P2 | `updateVehicle` (company fleet, Admin) loads any vehicle by id without checking `owner_id`. With no active booking, Admin can move a host vehicle to a company branch; the host's next `updateHostVehicle` then rewrites that branch's name, city and state for every vehicle there. Refuse host vehicles in the company-fleet mutations, and check that the location belongs to the vehicle before changing a private pick-up point. | `2python/fleet_service/catalogue.py:199-200` | open |