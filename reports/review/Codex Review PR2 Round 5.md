# Codex Review PR2 Round 5

> Reviewer: Codex CLI (`codex review --base 0baa172`) on the PC, 2026-12-15 00:30–00:33; covers round 3 fixes, P5 tasks and the PC verify session up to 8a51a3d. Its targeted tests: 16 Python, 13 Java green; no full run.
> Result: 0 P1, 2 P2, 3 P3. Not clean. The fixer marks each: fixed, rejected with the reason, or needs the user.

| # | Sev | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | If register fails the same way on both stacks (`INTERNAL`), every token step is `not run` on both, so no difference: the probe printed `78 steps, 0 different: PARITY OK` and exit 0. Exit non-zero when a required register or login issued no token. | `scripts/probes/parity.py:175-178` | fixed: every step a stack skipped is printed as `NOT RUN` and the probe exits 1, also when both skipped it; a failed `create a` (no reservation code) now skips its dependent steps the same way. Two tests, red before the fix |
| 2 | P2 | `jdbc:sqlite:data/mode=memory/user.db` is a disk path but the substring check calls it in-memory and skips creating the parent folder; the service then cannot open the database. Parse the URI query; skip only when `mode=memory`. | `1java/common/.../SqliteFiles.java:19-20` | open |
| 3 | P3 | On Linux `file:///C:/data/user.db` is the absolute path `/C:/data/user.db` but becomes relative `C:/data/user.db`. Strip the slash before a drive letter only on Windows; test both. | `1java/common/.../SqliteFiles.java:32-34` | open |
| 4 | P3 | The shared Argon2 limit test uses an invalid hash (no Argon2 runs) and checks permits only at the end; a `verify` that bypasses the semaphore still passes. Use a valid hash; assert a call waits while the other kind holds the permits. | `1java/user-service/src/test/.../PasswordHashingTest.java:45-52` | open |
| 5 | P3 | Bystander latency uses `time.time()`; use `time.monotonic()`. | `scripts/probes/rate_limit.py:94-96` | fixed: `time.monotonic()` for the bystander, and for the burst and recovery durations in the same file (same wall-clock mistake) |
