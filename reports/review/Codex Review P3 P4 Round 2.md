# Codex Review P3 P4 Round 2

> PR #2 (`phase/P3`, now P3 fixes + 13 P4 tasks). Reviewer: Codex CLI on the PC, 2026-12-13 23:00, `origin/main..457ff5b`. Gemini: quota out until about 2026-12-17.
> Status of every finding: **unverified**. The fixer verifies each one first (AGENTS.md, Review findings), then marks it `✅ fixed <commit>`, `❌ rejected: <reason>` or `🟡 needs user: <decision card>`. Commits: `Fix #2: <finding>`.

## Index

- [Summary](#summary)
- [Findings](#findings)

## Summary

| P1 | P2 | P3 |
|---|---|---|
| 1 | 5 | 2 |

## Findings

- [P1] 隔离 Java 验证使用的 SQLite 数据 — scripts/verify.py:68-70
  运行 `STACK=java python scripts/verify.py phase P0` 等非 `logic` 检查时，`main()` 仍会删除 `2python/.data`，却让 Java 使用 `1java/.data` 中已有的记录。这样一次 Java 验证可能清掉 Python 的本地订单和账号，同时让 Java 验收结果依赖上次运行留下的数据。请为本次验证配置独立的临时 SQLite 路径，不要删除另一个 stack 的数据。
  - **Status**: ✅ fixed, commit `Fix #2: verify uses temp SQLite files, never deletes a stack's .data`. Verified in the code: `main()` deleted `2python/.data` for every stack and Java read `1java/.data`. Fix: `fresh_databases()` points `USER_DB_URL`, `BOOKING_DB_URL` and `FLEET_DB_URL` at a temp folder (JDBC or SQLAlchemy URL by `STACK`) and removes it afterwards; marker files in both `.data` folders survived a P0 run on each stack.

- [P2] 不要让旧的计数响应提前结束冷却 — 2python/sequoia_common/ratelimit.py:153-159
  多个计数请求在途时，如果一个先失败并开启 5 秒冷却，另一个先前发出的请求稍后成功，`_call()` 会无条件清空 `_retry_at`。后续请求于是立即访问仍可能不稳定的 cache。请只允许当前冷却周期的恢复探测关闭冷却，并测试先失败、后成功的响应顺序。
  - **Status**: ✅ fixed, commit `Fix #2: a stale counter success keeps a newer cool-down`. Verified with a new unit test (request 1 fails, then request 0 succeeds; before the fix the next call sent a request). Fix: `LocalCacheCounterStore` counts failures; a success clears `_retry_at` only if no failure happened after its request left. A second test checks the probe after the cool-down still ends it.

- [P2] 给 Java 健康探测的完整响应设定期限 — 1java/api-gateway/src/main/java/com/sequoiadrive/gateway/NaiveRoundRobinBalancer.java:77-80
  在 Java 21 上，`HttpRequest.timeout()` 在收到响应头后就会取消计时，但 `BodyHandlers.discarding()` 仍等正文结束。如果某个副本发出响应头后卡住，`checkOnce()` 的 `join()` 会阻塞唯一的调度线程。请让探测在 1 秒内完成或取消，并将超时视为失败。
  - **Status**: ✅ fixed, commit `Fix #2: Java health probe gives up after 1 s, body included`. Verified with a new test: a raw socket that sends `200` headers with `Content-Length: 100` and then stalls kept `checkOnce()` blocked past 3 s. Fix: the probe future completes `false` after 1 s (`completeOnTimeout`) and cancels the exchange; the replica is marked down.

- [P2] 将 Java 用户 token 验证限定为 HS256 — 1java/user-service/src/main/java/com/sequoiadrive/user/Tokens.java:51-55
  `verifyWith(key)` 只设置验证密钥，不会把 JJWT 的签名算法限定为 HS256。Java 用户服务可能接受签名有效的其他 HMAC 算法 token，而 Python 和 Java edge 都会拒绝。请在 parser 中显式配置 HS256 allowlist。
  - **Status**: ✅ fixed, commit `Fix #2: Java user tokens accept HS256 only`. Verified with a new test: with a 64-character secret, HS384 and HS512 tokens verified as user 42. Fix: the parser's algorithm set is `Jwts.SIG.HS256` only (`sig().clear().add(...)`); the 11 Python vectors still pass.

- [P2] 用不受 JVM locale 影响的格式输出 DateTime — 1java/common/src/main/java/com/sequoiadrive/common/DateTimes.java:66-69
  默认 locale 为 `ar-EG` 等使用非 ASCII 数字的环境时，`String.format()` 会把时间戳中的数字本地化，fleet 的 parser 只接受 ASCII，订车会失败。请使用 `Locale.ROOT` 或固定输出 ASCII 的 formatter。
  - **Status**: ✅ fixed, commit `Fix #2: DateTimes.format prints ASCII digits under any locale`. Verified with a new test: with the default FORMAT locale `ar-EG-u-nu-arab` the output was `٢٠٢٦-١٢-١٠T...`. Fix: `String.format(Locale.ROOT, ...)`. The only other `String.format` in Java main code is `%02X` in `EdgeServlet`, which the locale does not change.

- [P2] 让 X-Forwarded-For 检查实际测试选中的 stack — scripts/probes/xff_spoof.py:65-69
  `STACK=java` 只改变 probe 连接的副本和 cache 端口；被测 edge 仍是 Python Uvicorn 进程。Java edge 即使错误地信任转发头，检查也能通过。请启动与 `STACK` 一致的 edge 实现。
  - **Status**: ✅ fixed, commit `Fix #2: XFF probe starts the edge of the selected STACK`. Verified in the code: the probe always ran `dev.api_gateway_cmd` (uvicorn). Fix: with `STACK=java` it runs `api-gateway.jar` with `SERVER_PORT`. Check: against the Java stack the probe passes; with `SERVER_FORWARD_HEADERS_STRATEGY=native` (Tomcat trusts XFF from 127.x) it fails with 20 of 21 forged requests at 200.

- [P3] 在限流探测的突发期间检查另一账号 — scripts/probes/rate_limit.py:73-76
  旁观账号的查询在突发请求池结束后才发出，并且只检查 HTTP 200。请在突发期间发出旁观请求，并验证 `me` 返回该账号。
  - **Status**: ✅ fixed, commit `Fix #2: rate-limit probe asks as a bystander during the burst`. Verified in the code: the bystander asked after the pool finished and only checked HTTP 200. Fix: a watcher thread sends the other account's `{ me { id } }` as soon as the first 429 arrives while burst requests are still outstanding; `check_bystander` requires 200, the expected id, and "during the burst" (new unit test). Probe run on the Python stack: OK.

- [P3] 断言浏览器 GraphQL 请求的 origin — tests/acceptance/P3/edge.acceptance.spec.ts:9-11
  测试只比较 `pathname`，没有比较 `origin`。（这是锁定的验收测试：agent 不改，只标 `🟡 needs user`。）
  - **Status**: 🟡 needs user: confirmed in the code (line 10 compares `pathname` only). Locked test, not edited. Decision card in the Progress entry of 2026-12-14 01:35: A add the origin check in a planner commit (recommended), B reject because `x-upstream` already proves the edge answered, C defer to the P5 retro.
