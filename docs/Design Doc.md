# Sequoia Drive Design Doc

> 怎么做：目录、领域模型、服务规则、测试和反馈闭环、依赖清单。系统拓扑（gateway、Federation、限流）在 [architecture](architecture.md)，这里不重复。
> 状态：v1（2026-12-10）。只写到 P1 需要的深度；后面的阶段开工时补。

## Index

- [1. 文档各管什么](#1-文档各管什么)
- [2. 目录](#2-目录)
- [3. 领域模型](#3-领域模型)
- [4. 服务规则](#4-服务规则)
- [5. 测试和反馈闭环](#5-测试和反馈闭环)
- [6. 命令和依赖](#6-命令和依赖)
- [7. Where This Fits](#7-where-this-fits)
- [8. References](#8-references)

---

## 1. 文档各管什么

| 文档 | 回答 | 冲突时 |
|---|---|---|
| [Requirements](Requirements.md) | 用的人能做什么 | 最优先 |
| `contracts/` | API 长什么样 | 代码必须跟它一致 |
| [architecture](architecture.md) | 服务怎么连、入口怎么切换 | |
| 本文 | 数据、规则、怎么测 | |
| [Roadmap](Roadmap.md) | 哪个阶段做什么 | 阶段编号以它为准 |
| [Tasks](Tasks.md) | 这个阶段每个 commit 做什么 | 最低 |
| [Dev Loop](Dev%20Loop.md) | agent 按什么流程做 | 和业务无关 |

## 2. 目录

```text
3sequoia-drive/
  contracts/graphql/*.graphqls   subgraph SDL，Planner 写
  contracts/proto/               gRPC，Planner 写（P1 起）
  2python/
    pyproject.toml               一个 Python 项目，所有服务共用一个虚拟环境
    fleet_service/               一个服务一个包：main.py、schema.py、models.py、db.py、seed.py
    tests/unit/                  这一套后端自己的单元测试
  1java/                         P4 起：Gradle 多模块，一个服务一个模块
  ui-web/                        Vite + React + TypeScript；src/ 下按页面分
  tests/
    acceptance/P<n>/             黑盒验收测试，Planner 写，对 implementer 锁定
    e2e/                         黑盒回归测试，implementer 可以加
  scripts/verify.py, dev.py      检查和本地启动
  package.json, playwright.config.ts   只为跑 Playwright
  .agents/state/                 tasks.json、PROGRESS.md
  setup/claude/                  Claude Code 的 agents、hooks、settings（装到 .claude/ 才生效）
  reports/                       agent 生成的报告，不进 git
```

- 服务目录名：Python 包用下划线（`fleet_service`），文档和端口表里叫 `fleet-service`，是同一个东西。
- `tests/` 在仓库根目录而不在某一套后端里：因为它只走 HTTP，两套后端共用。

## 3. 领域模型

平白地说：门店有车，客户在一段时间里占用一辆车，这次占用就是一张订单。

```text
+----------+ 1    n +---------+ 1    n +-------------+ n    1 +------+
| Location |--------| Vehicle |--------| Reservation |--------| User |
+----------+        +---------+        +-------------+        +------+
  fleet               fleet              booking               user
```

| 实体 | 属于哪个服务 | 关键字段 | 哪个阶段 |
|---|---|---|---|
| `Location` | fleet | `code`（如 `DFW`）、`name`、`city`、`state` | P0 |
| `Vehicle` | fleet | `make`、`model`、`year`、`vehicleClass`、`seats`、`transmission`、`dailyRateCents`、`location` | P0 |
| `VehicleHold` | fleet | `vehicleId`、`startAt`、`endAt`、`reservationId` | P1 |
| `Reservation` | booking | `confirmationCode`、`vehicleId`、`customerId`、`pickupAt`、`returnAt`、`status`、`totalCents` | P1 |
| `User` | user | `email`、`passwordHash`、`role` | P2 |

- **不重复预订靠 `VehicleHold`，而且只有 `fleet-service` 能写它。**
  - `booking` 订车时通过 gRPC 让 `fleet` 插入一条 hold；`fleet` 在一个事务里检查重叠再插入。
  - 两段时间重叠的定义：`a.start < b.end AND b.start < a.end`（半开区间，前一个人 10 点还、后一个人 10 点取不算重叠）。
  - 具体怎么保证原子（SQLite 的写锁、Postgres 的 exclusion constraint）在 P1 的 Tasks 里定。
- **订单状态机**（P1 只有前两个状态）

```text
              cancel
 CONFIRMED ----------> CANCELLED
     |  pickup (P5)
     v
  ACTIVE ---return (P5)---> COMPLETED
 CONFIRMED --no show (P5)--> NO_SHOW
 PENDING --host accepts (P9)--> CONFIRMED
```

- **为车主模式留的口子**：现在什么都不加。P9 给 `Vehicle` 加 `ownerType` 和 `owner`，给状态机加 `PENDING`。订的一直是具体的车，所以预订这条链路不用改。

## 4. 服务规则

每条都有测试或评审守着。

1. **GraphQL only**：对外只有 `/graphql`；`/healthz` 是唯一的普通 HTTP 路由。
2. **Contract first**：服务实际提供的 schema 和 `contracts/graphql/` 逐字段一致。验收测试用 introspection 对照。
3. **一个服务一个库**：服务之间不读对方的表；要数据就走 gRPC（同步命令）或 Federation（界面聚合）。
4. **钱是整数美分**：字段名以 `Cents` 结尾，类型 `Int`。
5. **时间是 UTC**：API 里是 ISO-8601 字符串；业务逻辑不直接读系统时钟，时钟从外面传进来（测试才能控制"现在"）。
6. **种子数据是确定的**：同样的代码每次启动得到同样的门店和车，id 也一样。
7. **两套后端只差端口**：Python `9080-9089` / `50062-50064`，Java `8080-8089` / `50052-50054`。

## 5. 测试和反馈闭环

### 5.1 三层测试

| 层 | 在哪 | 谁写 | 测什么 | 怎么跑 |
|---|---|---|---|---|
| 单元 | `2python/tests/unit/`、`ui-web/src/**/*.test.ts`、`1java/**/src/test/` | implementer | 一个函数、一个 resolver，不起服务 | `python scripts/verify.py logic` |
| e2e | `tests/e2e/` | implementer、修 bug 时 | 起真服务，走 HTTP 和浏览器 | `python scripts/verify.py` |
| 验收 | `tests/acceptance/P<n>/` | Planner，锁定 | 这个阶段"做完的标志" | `python scripts/verify.py phase P<n>` |

- e2e 和验收测试是**黑盒**：只知道 URL，不 import 任何后端代码。
  - `STACK=python`（默认）测 `9080` 段，`STACK=java` 测 `8080` 段。同一份测试就是 parity 检查。
- API 测试用 pytest + httpx；界面测试用 Playwright。

### 5.2 不变量（Playtester 每次写操作之后都检查）

| # | 不变量 | 哪个阶段起 |
|---|---|---|
| I1 | 任何 query 返回的 `Vehicle.location` 都是 `locations` 里的一个 | P0 |
| I2 | 带筛选的结果是不带筛选结果的子集，且每一条都符合筛选条件 | P0 |
| I3 | 同一辆车的两个有效订单时间不重叠 | P1 |
| I4 | 订单的 `totalCents` 等于按公式重新算的结果 | P1 |
| I5 | 取消或结束的订单不占用车 | P1 |
| I6 | 一个用户查不到别人的订单 | P2 |

### 5.3 探索清单（Playtester 至少试这些）

- 不存在的 id、错的枚举值、超长字符串、负数和极大的数。
- 同一个 mutation 连发两次；两个重叠的预订同时发。
- 还车早于取车、取车在过去、租期为 0。
- 界面：筛选条件乱序切换、刷新、后退、把窗口缩到手机宽度。

### 5.4 严重程度和报告格式

- **S1**：数据错了（重复预订、金额错）、崩溃、页面不能用。**S2**：明显不对但能用。**S3**：观感。

```text
# Playtest 261210-1432 · phase P1 · commit abc1234
## Verdict: FAIL (1 blocker)
## Findings
### F1 · S1 · two overlapping reservations for vehicle 7
- Evidence: requests/f1-a.json, requests/f1-b.json
- Invariant: I3
- Suspected service: fleet-service (hold insert is not atomic)
- Proposed regression test: tests/e2e/test_double_booking.py
## Not tested
- UI at phone width
```

## 6. 命令和依赖

### 6.1 命令契约

| 命令 | 内容 | 用在哪 |
|---|---|---|
| `python scripts/verify.py logic` | 类型检查 + 单元测试，不起服务 | Stop hook，几十秒 |
| `python scripts/verify.py` | 上面 + 起本地全套 + `tests/e2e/` | 每个任务完成的判定 |
| `python scripts/verify.py phase P<n>` | 上面 + `tests/acceptance/P0` 到 `P<n>` | 阶段末 |
| `python scripts/dev.py` | 起本地全套，Ctrl+C 全停 | 你自己用、Playtester |

- 两个脚本都认 `STACK=python|java`，默认 `python`。
- 用 Python 写而不是 shell：你的机器是 Windows，两套后端也都需要 Python 来跑测试。

### 6.2 预先批准的依赖

清单以外的要问你。

| 用在哪 | 包 |
|---|---|
| `2python` 运行 | `fastapi`、`uvicorn`、`strawberry-graphql`、`sqlalchemy`、`aiosqlite`、`grpcio`、`grpcio-tools`、`protobuf` |
| `2python` 测试 | `pytest`、`pytest-asyncio`、`httpx` |
| `ui-web` | `react`、`react-dom`、`vite`、`@vitejs/plugin-react`、`typescript`、`vitest`、`@types/react`、`@types/react-dom` |
| 根目录测试 | `@playwright/test` |
| `1java`（P4） | Spring Boot 3、Netflix DGS、Spring Data JPA、`grpc-java`、SQLite JDBC、JUnit 5 |

- **还没批准、到时候问**：`graphql-gateway` 用什么（P1）；密码哈希和 JWT 的库（P2）；Postgres 和 Redis 的驱动（P3 / P8）；界面的 GraphQL client 和 UI 组件库（现在用 `fetch` 和手写 CSS，够用就不加）。

## 7. Where This Fits

- **定位**：`architecture.md` 是"盒子和线"；本文是盒子里的数据和规则，以及怎么知道它是对的。
- **值得的时间**：读一遍第 3 到 5 节；每个阶段开工前看一眼第 3 节有没有要改的。
- **我应该能说出**
  - "不重复预订靠 fleet 里的 hold 表，只有 fleet 能写，检查和插入在一个事务里。"
  - "验收测试是黑盒的，所以同一套测试同时证明 Java 和 Python 行为一致。"
  - "订的是具体的车，所以以后加车主模式不用动预订链路。"

## 8. References

- [Apollo Federation 2 subgraph spec](https://www.apollographql.com/docs/federation/subgraph-spec/)
- [Strawberry Federation](https://strawberry.rocks/docs/guides/federation)
- [Netflix DGS Federation](https://netflix.github.io/dgs/federation/)
- [PostgreSQL exclusion constraints](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-EXCLUSION)
