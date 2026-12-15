# Codex Review P3

> PR #2 (`phase/P3`). Reviewer: Codex CLI, 2026-12-13 01:26, base `origin/main`. Same findings as the 2026-12-11 three-reviewer run (Codex, Gemini, Opus), which was never saved; none were fixed since.
> Status 2026-12-13 (Claude Code cloud session): **all 8 verified and fixed**, 0 rejected, 0 need the user; `python scripts/verify.py phase P3` → `VERIFY OK` at `89e577a`. Each finding has a Status line below.
> Status at the review: **unverified**. The fixer verifies each one first (AGENTS.md, Review findings).
> Note from the reviewer: `python scripts/verify.py logic` could not run there (missing `grpc_tools`).

## Index

- [Summary](#summary)
- [How to work this list](#how-to-work-this-list)
- [Findings](#findings)

## Summary

| P1 | P2 |
|---|---|
| 2 | 6 |

## How to work this list

1. P1 first, then P2.
2. Per finding: reproduce it or confirm it in the code. Mark it: `✅ fixed <commit>`, `❌ rejected: <reason>`, or `🟡 needs user: <decision card>`.
3. One commit per finding: `Fix #2: <finding>`, with a Progress entry.
4. When all are marked: `python scripts/verify.py` (all suites), then label the pull request `needs-review`.

## Findings

- [P1] 让 login 限流支持所有合法邮箱 — 2python/local_cache/main.py:18-18
  邮箱校验接受最长 254 字符，但加上 `login:` 前缀后，251–254 字符的合法邮箱会生成超过 `local-cache` 256 字符上限的 key。默认 `LocalCacheCounterStore` 将 422 当作服务故障，不仅放行当前登录，还会暂停该 `user-service` 实例的所有登录计数 5 秒。请让计数端接受完整的合法 key 范围，或在发送前将规范化邮箱映射为固定长度的 key，保留[按邮箱计数的约定](docs/Tasks.md#L697)。
  - **Status**: ✅ fixed, commit `Fix #2: login counter key fits every valid email`. Verified: a 254-character email made a 260-character key, `local-cache` answered 422, the login was allowed and the store cooled down 5 s (new unit test failed before the fix). Fix: the key is `login:` + SHA-256 of the normalized email (70 characters).

- [P1] 在本地 edge 禁用 Uvicorn 的 proxy headers — scripts/dev.py:107-107
  本地启动命令沿用 Uvicorn 默认设置：来自受信任 IPv4 loopback 的请求可以通过转发头改写 `request.client.host`。因此 `client_key()` 即使不直接读取 `X-Forwarded-For`，匿名请求也可能被计入错误的 IP bucket，本地匿名限流不再可靠。请在本地 edge 禁用 proxy headers，保留[以真实连接对端计数的约定](docs/Tasks.md#L685)。
  - **Status**: ✅ fixed, commit `Fix #2: local edge runs uvicorn with --no-proxy-headers`. Verified: the start command had no flag, and on the same code (2026-12-11, cloud session) 20 of 21 requests with forged `X-Forwarded-For` passed a 5-per-60-s anonymous limit. Fix: `dev.api_gateway_cmd` adds `--no-proxy-headers`; `verify.py phase P3` runs `probes/xff_spoof.py` after the failover check.

- [P2] 固定每轮过期计数的清理阈值 — 2python/sequoia_common/ratelimit.py:67-72
  一次 sweep 之后，只要还有存活的 key 且后续请求持续使用新 key，`_ops` 与 `len(self._logs)` 就会一起增长，导致 `_ops` 始终追不上清理阈值。持续出现的一次性登录标识会让过期记录一直留在内存里，违背[删除空 key 的要求](docs/Tasks.md#L626)。请在每轮开始时固定下一次清理阈值，或分批清理，而不是每次调用都按当前字典大小重算阈值。
  - **Status**: ✅ fixed, commit `Fix #2: sweep threshold is fixed when a sweep ends`. Verified with a new unit test: one live key plus a new key per call left all 5000 keys in memory. Fix: `SlidingWindowLog` sets the next threshold at the end of each sweep.

- [P2] 让排队的 cache 请求也遵守冷却状态 — 2python/sequoia_common/ratelimit.py:116-122
  冷却状态只在进入 `httpx` 前检查。如果 `local-cache` 已接受连接但不响应，首批超时打开冷却后，先前排队的请求仍会逐批获得连接、等待超时并延长冷却。冷却到期时，并发请求也会同时尝试恢复。请在取得容量后重新检查状态，并只允许一个恢复探测；正常的容量等待不应算作 cache 故障（[连接池约定](.agents/rules/memory.md#L30)，[冷却规则](docs/Design%20Doc.md#L314)）。
  - **Status**: ✅ fixed, commit `Fix #2: queued counter calls see the cool-down; one probe after it`. Verified with two new unit tests: after a cool-down 20 concurrent calls all sent a request; calls waiting for a connection still sent theirs after the first time-outs. Fix: `LocalCacheCounterStore` queues calls itself (10 in flight), checks the cool-down again once a call has a slot, and lets one call probe after the cool-down.

- [P2] 避免转发非 ASCII 请求头时返回 500 — 2python/api_gateway/proxy.py:41-44
  ASGI 可以接收含非 ASCII 字节的 header 值，Starlette 会将它们解码成字符串。将这些字符串直接交给 `httpx` 时，header 构造会尝试 ASCII 编码并抛出 `UnicodeEncodeError`，而 `forward()` 只捕获 `httpx` 异常。请在构造上游请求前验证允许转发的 header；对无效值返回 GraphQL 格式的 400，或丢弃并重新生成可选的 request ID。
  - **Status**: ✅ fixed, commit `Fix #2: non-ASCII header values are not forwarded`. Verified with a new unit test: `x-request-id: caf\xe9` raised `UnicodeEncodeError` inside the edge (HTTP 500). Fix: `upstream_headers` drops a non-ASCII `content-type` or `accept` and replaces a non-ASCII request id with a new one.

- [P2] 在复用服务时明确处理 failover 检查 — scripts/verify.py:75-77
  使用项目支持的 [`SEQUOIA_REUSE=1`](.agents/rules/memory.md#L26) 时，如果 replica B 已在运行，`start_stack()` 不会把它加入自己管理的进程。P3 验收之后仍会无条件调用 failover probe，`Stack.stop()` 因找不到该进程而抛出 `KeyError`。请在验收开始前检查 replica B 是否由本次验证启动；如果不是，给出要求使用独立 stack 的明确错误，不要终止外部进程。
  - **Status**: ✅ fixed, commit `Fix #2: failover check refuses a reused replica B`. Confirmed in the code: `Stack.stop` pops from the processes it started, so a reused `graphql-gateway-b` raised `KeyError` after all acceptance tests. Fix: `Stack.owns(name)`; `failover.check_owned` is asked by `verify.py phase P3` before the acceptance tests and by `run()`, and gives a clear message; nothing external is stopped.

- [P2] 在读取策略文件暂时失败后重试 — 2python/api_gateway/policy.py:65-72
  如果文件修改后 `stat()` 成功，但读取因短暂的文件锁或权限问题失败，代码已经将新签名保存到 `_seen`。访问恢复时，mtime 和大小可能不变，后续轮询便会一直跳过这个版本，直到文件再次修改或进程重启。请对 `OSError` 保留待重试状态；确定无效的 JSON 则可以继续按签名去重，避免重复刷日志（[热更新约定](docs/Design%20Doc.md#L317)）。
  - **Status**: ✅ fixed, commit `Fix #2: a policy file that could not be read is tried again`. Verified with a new unit test: after one failed read the same version (same mtime and size) was skipped for good. Fix: `FilePolicyAdapter.check_once` records a version as seen only after it loaded or was invalid JSON; an `OSError` on an existing file is retried at the next poll and logged once per version.

- [P2] 只把期限内成功的响应计入副本恢复 — scripts/probes/failover.py:58-61
  恢复循环丢弃 HTTP 状态，但 edge 会在转发上游 5xx 时也附带 `X-Upstream`。因此 replica B 重启后即使一直返回 5xx，也可能让检查通过。另外，最后一次请求可以在截止前发出、在截止后才返回，仍被算作成功。请只记录在剩余恢复时间内完成的 HTTP 200，并用剩余时间限制探测请求，落实 [10 秒恢复检查](docs/Tasks.md#L712)。
  - **Status**: ✅ fixed, commit `Fix #2: failover recovery counts only a 200 inside the 10 s`. Confirmed in the code: the loop kept `X-Upstream` whatever the status (the edge sets it on forwarded 5xx too) and a request sent before the deadline could answer after it. Fix: `served_in_time` (unit-tested) counts only HTTP 200 answered before the deadline; each probe request's time-out is the time left.
