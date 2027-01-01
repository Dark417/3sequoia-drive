# After P10 Plan（提案）：P10 之后做什么

> 状态：**提案，等用户选**（2026-12-31，Claude Code 云端会话写，收件箱 2026-12-31 21:15 最后一条）。选之前不写任务、不写代码。
> 来源：[Roadmap](../Roadmap.md)（P0 到 P10，只有 P8 没做）；[P8 Plan](P8%20Plan.md)（提案，未批准）；[Requirements](../Requirements.md) 第 4 节"不做"。
> 现状：P10 的任务全部做完，两个 stack 的 `verify.py phase P10` 通过（2026-12-31，自评 READY (self-check)）；PR #15（P9）和 PR #16（P10）等 PC 评审和合并。

## Index

- [1. 现在在哪](#1-现在在哪)
- [2. 四条路](#2-四条路)
- [3. 决策卡](#3-决策卡)
- [4. 如果选推荐项，接下来怎么走](#4-如果选推荐项接下来怎么走)
- [5. 风险](#5-风险)
- [6. Where This Fits](#6-where-this-fits)
- [7. References](#7-references)

---

## 1. 现在在哪

- **做完的**：Roadmap 的 P0 到 P7、P9、P10。租车公司和车主两条业务线都闭环，两个 stack 行为一致（`parity.py` 417 步零差异）。
- **没做的**：只有 P8 上云。它要花钱、要云账号，所以一直没批。
- **欠的账**（不是新功能）：
  - PR #14（P7）合并时没有 PC 评审，第 8 轮评审还没跑。
  - PR #15、PR #16 还没合并；标签 `p9-done`、`p10-done` 要 PC 打（云端会话推不了 tag）。
  - 所有并发证明都在 SQLite 上做的。SQLite 同一时刻只有一个写者，**它证明不了 Postgres 上的行锁和隔离级别是对的**。
- **一句话**：功能做完了；"在真数据库上也对"和"能部署"还没有证明。

## 2. 四条路

| 路 | 做什么 | 花钱 | 规模（估计，没有测量过） | 做完得到什么 |
|---|---|---|---|---|
| A | P8 的前两段：P8-F1（Postgres + Redis，本地和 CI 的容器里）和 P8-F2（镜像） | 不花 | 10 到 12 个 task | 真数据库上的并发证明；能构建、能起的镜像 |
| B | 整个 P8：A 加上 AWS，再加 GCP | 花。P8 Plan 估 AWS 约 $0.23 / 小时，用完就拆 | 20 到 25 个 task | 公网能打开的地址 |
| C | 新功能 P11：车主和客人之间的消息（Requirements 写了"P10 之后再议"） | 不花 | 先要一份 P11 Plan，没估 | 多一个业务功能 |
| D | 不加东西，收尾：补评审、压测（N7 的 p95 300 ms）、文档 | 不花 | 4 到 6 个 task | 现有的东西更可信 |

- A 是 B 的前半段：先做 A，之后批 B 不用返工。
- C 和 A、B 互不依赖。
- D 的评审部分不管选哪条都要做（见第 4 节）。

## 3. 决策卡

| 卡 | 问题 | 选项（成本） | 推荐 |
|---|---|---|---|
| N1 下一步 | P10 之后先做哪条 | A：P8-F1 + F2，不花钱。B：整个 P8，花钱。C：P11 消息。D：只收尾 | **A**。理由在下面 |
| N2 A 的新依赖 | P8 Plan 第 4 节列的：Postgres 驱动、Redis 客户端、迁移工具、CI 里的容器 | A：按 P8 Plan 的卡 D5（Flyway，一份 SQL 两个 stack 共用）。B：先只做 `2python`，Java 以后跟 | **A**。新依赖必须你点头，按规则不能默认 |
| N3 欠的评审 | PR #14 第 8 轮、PR #15、PR #16 | A：PC 开着时按现在的流程自动跑，下一条 lane 的第一批任务是修它的发现。B：先全部评完修完，再开新 lane | **A**。和现在的规则一样，不用等 |

**为什么推荐 N1 = A**

- 现在最大的未知数不是功能，是"SQLite 上对的并发，在 Postgres 上还对不对"。
  - 例子：不重复预订靠 `BEGIN IMMEDIATE`（SQLite 整库一把写锁）。Postgres 上要换成 exclusion constraint，这是另一套机制。
  - 限流计数现在在 `Local Cache`；`RedisCounterStore` 只有接口，没有实现。
- A 不花钱，也不需要云账号；做完 B 才值得批。
- **A 的代价**：一批新依赖（卡 N2），CI 变慢（要起容器，慢多少没测过）。

**什么时候该选别的**

- 想尽快有一个能发给别人看的公网地址：选 B，先读 P8 Plan 的费用表。
- 觉得这个项目学习目的已经达到：选 D，收尾后停。

## 4. 如果选推荐项，接下来怎么走

```text
merge #15 --> merge #16 --> tag p9-done, p10-done (PC)
                 |
                 v
        new lane from main: claude/p8-f1-postgres
                 |
   F1 Postgres + Redis --> F2 images --> stop, ask about F3 (AWS)
```

- 第一步不是写代码：planner 按 P8 Plan 第 3 节写 F1、F2 的任务和锁定测试，你批任务。
- F3（AWS）、F4（GCP）不在这次批准里；`terraform apply` 仍然每次都要你点头。
- PR #14、#15、#16 的评审发现，作为新 lane 的前几个任务（`Fix #<pr>: ...`）。

## 5. 风险

| 风险 | 等级 | 怎么办 |
|---|---|---|
| Postgres 上暴露出 SQLite 掩盖的并发问题，要改 hold、换车、改期的写法 | 🟡 | 这正是做 A 的目的；现有的 probe（`concurrent_pickup`、`change_vs_cancel`、`accept_vs_decline`、`crash_booking`）原样在 Postgres 上再跑 |
| 两套数据库都要一直过测试，CI 时间变长 | 🟡 | SQLite 留给本地快检；Postgres 只在 CI 和 phase 检查跑。慢多少做完 F1 的第一个任务再量 |
| 云端容器里起不了 Postgres / Redis（没有 Docker） | 🟡 | 没验证过。起不了的话，这部分测试只能在 PC 和 GitHub Actions 跑，云端会话只跑 SQLite |
| 选 C 先做消息，再上 Postgres，消息的表要迁两次 | 🟢 | 先 A 后 C 就没有这个问题 |

## 6. Where This Fits

- **在全局里**：Roadmap 的功能阶段到 P10 结束。这份提案只决定"证明和部署"这最后一段的顺序。
- **值得花的时间**：读卡 5 分钟；N1 和 N2 各回一个字母就够。
- **读完我应该能说**："功能做完了。剩下的风险是 SQLite 证明不了 Postgres 的并发，所以下一步先不花钱把 Postgres 和 Redis 接上，再决定上不上云。"

## 7. References

- [Roadmap](../Roadmap.md)：P8 一节和阶段表。
- [P8 Plan](P8%20Plan.md)：F1 到 F4 的验收、卡 D1 到 D8、费用表（2026-12-15 查的标价）。
- [Requirements](../Requirements.md) 第 4 节：不做的东西，含"Host 和客人之间的消息"。
- `.agents/rules/memory.md`：`vehicle_holds` 的 exclusion constraint 和 `RedisCounterStore` 都留到 P8。
