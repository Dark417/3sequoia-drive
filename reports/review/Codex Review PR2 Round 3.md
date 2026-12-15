# Codex Review PR2 Round 3

> Reviewer: Codex CLI (`codex review --base 6d84a7c`) on the PC, 2026-12-14 16:05–16:08. Range: everything after the round 2 report (round 2 fixes and P4 tasks). Its own `verify.py logic` could not run (no `grpc_tools` in that worktree); it reproduced the parity token false alarm locally.
> Result: 0 P1, 5 P2, 4 P3. Not clean: PR #2 stays unmerged. The fixer marks each finding: fixed, rejected with the reason, or needs the user.

## Index

- [1. Findings](#1-findings)

---

## 1. Findings

| # | Sev | Finding | File | Status |
|---|---|---|---|---|
| 1 | P2 | Java counter client: a request passes `cooling()`, then yields before `call()`; another request fails and opens the 5 s cool-down; the first one reads `failures` late, calls during the cool-down and may clear it on success. Take admission and the generation snapshot in one synchronized block; fix the copy in `common` too (P4-F4-T5). | `1java/api-gateway/.../LocalCacheClient.java:107-111` | fixed: admission and the `failures` snapshot are taken in one synchronized block (both copies); the interleaving has no deterministic test (no hook between the two blocks), so it is fixed by construction; the 5 existing client tests pass |
| 2 | P2 | Concurrent Argon2 in register and login (about 64 MiB each); the login semaphore is released before hashing and does not cover register. About 8 at once exhaust a 512 MiB heap. One shared concurrency limit for register and login sized by a memory budget; keep the Argon2 parameters. | `1java/user-service/.../UserFetchers.java:79` | fixed: one fair semaphore in `PasswordHashing` for every Argon2 hash and verify (register, login, the fake hash), sized half the heap / 64 MiB (512 MiB → 4), at least 1; Argon2 parameters unchanged. 2python is not limited the same way (anyio's 40 worker threads); not in this finding |
| 3 | P2 | Parity probe: register and login in the same second give the same token, across a second they differ; placeholders by raw token value then differ between stacks (`<token1>` vs `<token2>`) though behaviour is the same. Normalise tokens as opaque values; check behaviour through the next authenticated request. | `scripts/probes/parity.py:135-136` | fixed: tokens are opaque `<token>`; a new step `me with the login token` checks the login token by behaviour (also covers 4 and 6, same file) |
| 4 | P2 | Parity probe with `SEQUOIA_REUSE=1` reuses running services (no temp SQLite): writes fixed accounts and bookings into dev data, may compare old builds. Refuse reuse before any business request, or start its own stack. | `scripts/probes/parity.py:214-216` | fixed in the finding 3 commit: `main()` returns 2 before any request when `SEQUOIA_REUSE=1` |
| 5 | P2 | `_entities` with an integer user id: Python does `str(id)` then the canonical check; Java accepts only `String` and returns `null`. Same canonical check for integer and string; test both. | `1java/user-service/.../UserFetchers.java:110-111` | fixed: an Integer, Long or BigInteger id is read as its decimal text, then the same canonical check; test with Long, Integer, unknown and 1.5 |
| 6 | P3 | Parity probe: a failed register leaves no token; the first authenticated step raises `KeyError` before any comparison is printed. Keep the failed response, mark dependent steps as not run, compare the rest. | `scripts/probes/parity.py:169-170` | fixed in the finding 3 commit: a step whose token is missing is `not run`, the rest is compared |
| 7 | P3 | `rate_limit.py`: the bystander's expected id comes from a `me` call, so a stable wrong account would pass. Take the id from the register response. | `scripts/probes/rate_limit.py:71-72` | fixed: `register()` returns the token and the id from the register answer (also covers 8, same file) |
| 8 | P3 | `rate_limit.py`: "inside the burst" is judged when the bystander's response arrives, not when it was sent. Judge by send time; check latency separately. | `scripts/probes/rate_limit.py:87-89` | fixed in the finding 7 commit: "during" is judged before sending; the latency is checked on its own (at most 5 s) |
| 9 | P3 | `USER_DB_URL` as a SQLite URI (`jdbc:sqlite:file:user.db?mode=rwc`) goes into `Path.of()`; on Windows the colon throws `InvalidPathException` and user-service does not start. Tell URIs from plain paths. | `1java/user-service/.../DataSourceConfig.java:22-24` | fixed: `common`'s `SqliteFiles.fileOf` tells `file:` URIs (relative, `///`, `/C:/`, %-escapes, query) from plain paths; used by user, booking and fleet's `DataSourceConfig` (the same code was in all three). Not run on Windows here; the test checks the `file:///C:/` case as text |
