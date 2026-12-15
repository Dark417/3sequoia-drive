# Codex Review P5 Round 1

> Reviewer: Codex CLI (`codex review --base a827753`) on the PC, 2026-12-15 08:15–08:20. Covers what was merged in PR #2 without a PC review and the P5 lane `claude/p5-f1-roles`. Its `verify.py logic` did not run (no `grpc_tools` in that worktree).
> Result: 0 P1, 3 P2, 2 P3. The fixer marks each: fixed, rejected with the reason, or needs the user.

| # | Sev | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | With `SEQUOIA_REUSE=1`, `seed_staff()` registers the test account in the reused user-service's database, then `stack.stop()` raises `KeyError` (not in `_running`). Check `stack.owns("user-service")` before any request; otherwise tell the user to run a separate test stack. | `scripts/verify.py:86-93` | open |
| 2 | P2 | Java `Counter.change()` re-reads the reservation after commit; a return by another Staff in between makes `pickUp` answer `COMPLETED` with the return amount, while Python's `UPDATE ... RETURNING` answers `ACTIVE`. Read the changed row inside the update transaction (parity). | `1java/booking-service/.../Counter.java:60-62` | open |
| 3 | P2 | Manual `markNoShows` commits each row and calls `ReleaseHold` serially before answering (both stacks): 100 backlog × 100 ms fills the gateway's 10 s budget; Staff sees a timeout though rows are already `NO_SHOW`, and a retry cannot report the count. Release holds in a batch and bound the manual request within the gateway limit. | `2python/booking_service/no_show.py:34-43` (and the Java twin) | open |
| 4 | P3 | Locked P5 test: the background job can commit `NO_SHOW` before the manual mutation but before `ReleaseHold`; the mutation returns 0 and the immediate "vehicle available" check flakes. Needs the user: the test is locked (option: wait with a time limit for the hold release). | `tests/acceptance/P5/test_counter_api.py:294-297` | needs user |
| 5 | P3 | Staff email search with an unpaired Unicode surrogate makes Python protobuf raise `UnicodeEncodeError` before validation: GraphQL error instead of an empty list. Normalise and validate first; invalid → empty list. | `2python/booking_service/user_client.py:33-34` | open |
