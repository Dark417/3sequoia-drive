# Sequoia Drive Roadmap

> 每个阶段做什么、做完的标志是什么，high level。细到 commit 的拆分见 [Tasks](Tasks.md)（P0 到 P2）。
> 状态：草稿（2026-12-10），等你确认。**进度：P0 的四个任务已做完，`verify.py phase P0` 在 Windows 上通过；P0 的试用和评审并到 P1 结束时一起做。P1 的 11 个任务已做完，试用和评审第 2 轮通过（2026-12-10，P0 一并通过），已合并到本地 `main`，等你试用；任务见 [Tasks](Tasks.md) 第 3 节。P2 的 8 个任务已做完，试用第 2 轮和评审第 1 轮通过（2026-12-10），等你试用；任务见第 4 节。P4（Java）：除 `P4-F4-T6`（等你的决定）外的任务已做完，`verify.py phase P3` 在两个 stack 上都通过，`probes/parity.py` 77 步零差异（2026-12-14，自评 READY (self-check)，等 PC 评审）；任务见第 6 节。**

## Index

- [1. 总览](#1-总览)
  - [1.1 第一段：租车行](#11-第一段租车行)
  - [1.2 第二段：上云和车主模式](#12-第二段上云和车主模式)
- [2. 第一段的任务](#2-第一段的任务)
- [3. 第二段的任务](#3-第二段的任务)
- [4. 和之前 Phase 编号的关系](#4-和之前-phase-编号的关系)

---

## 1. 总览

每个阶段是一条竖切：从界面到数据库都通，做完就能用。不是先做完所有后端再做界面。

```text
P0            P1                 P2            P3                P4
ui ─> fleet   ui ─> graphql-gw   + user        ui ─> api-gw      1java
              ─> fleet, booking  (login)       ─> graphql-gw     passes the
              booking ─gRPC─> fleet            (RL, LB, router)  same tests
```

### 1.1 第一段：租车行

| 阶段 | 做完后你能做什么 | 新增的服务 | 需要你 |
|---|---|---|---|
| P0 找车 | 打开网页，看所有车，按门店和车型筛选 | `fleet-service`、`ui-web` | 无 |
| P1 预订 | 选日期，只看有空的车，订一辆，看我的行程，取消 | `booking-service`、`graphql-gateway`、gRPC | 已定：Hive Gateway（2026-12-10） |
| P2 账号 | 注册登录；订单属于登录的人 | `user-service` | 无 |
| P3 入口 | 所有请求走 `api-gateway`：限流、负载均衡、路由可切换 | `api-gateway`、`local-cache` | 无 |
| P4 Java | `1java` 通过 P0 到 P3 的全部验收测试；界面改一个 URL 就换后端 | `1java/*` | 无 |
| P5 柜台 | 员工交车、收车；晚还加收；角色权限 | 无 | 无 |
| P6 车队 | Admin 加车、定价、维修停用；按车型级别订；改订单日期 | 无 | 无 |
| P7 价格 | 分项报价、选项、异地还车、模拟付款 | `payment-service`（建议单独成服务，见 P7） | 确认是否单独成服务 |

- **P7 结束 = 一个能用的租车行网站。**

### 1.2 第二段：上云和车主模式

| 阶段 | 做完后你能做什么 | 需要你 |
|---|---|---|
| P8 上云 | P8-a：`dev` 跑在 AWS（ECS + Aurora + Redis）；P8-b：同一套跑在 GCP（Cloud Run + Cloud SQL + Memorystore） | `terraform apply`、花钱、两边的云账号，全程要你批准 |
| P9 车主挂车 | 登录的人挂自己的车、定价、定可租日期；手动或自动接受订单 | 无 |
| P10 评价和收入 | 互评、车的评分、车主收入（模拟结算） | 无 |

- P8 和 P9 互不依赖，顺序可以换。
- **登录和角色在哪**：登录是 P2（邮箱密码 + JWT，`api-gateway` 在 P3 验 JWT）；角色 Customer / Staff / Admin 是 P5，Host 是 P9。云上的身份和权限（IAM）是 P8。

## 2. 第一段的任务

每个阶段只加一样东西，前一个阶段的测试一直保留。

- 阶段做完的判定：`python scripts/verify.py phase P<n>` 通过、试用报告没有 S1 和 S2、evaluator 通过，然后你用 10 分钟。
- 每个阶段先改 `contracts/`，再写验收测试，最后写实现。

### P0 找车

- **目标**：最薄的一条竖切：浏览器 → 一个 GraphQL subgraph → SQLite。同时把开发循环（verify、验收测试、任务清单）搭起来。
- **Requirements**：F1.1、F1.2、F1.3、N4。
- **任务**
  1. 检查命令和本地启动脚本：`scripts/verify.py`、`scripts/dev.py`。
  2. `contracts/graphql/fleet.graphqls`：`Location`、`Vehicle`、`VehicleClass`、三个 query。
  3. `2python` 的 `fleet-service`：表、种子数据、GraphQL、`/healthz`。
  4. `ui-web`：一个页面，车的卡片，两个筛选，空状态。
- **做完的标志**
  - `tests/acceptance/P0/` 全过：API 的字段和类型与 contract 一致；筛选结果正确；界面上筛选后每张卡片都符合条件。
  - 你运行 `python scripts/dev.py`，打开 `http://localhost:5173` 能看车、能筛选。
- **这个阶段故意没有**：gateway（界面直接连 `fleet-service`）、日期、登录、Java。

### P1 预订

- **目标**：全系统最难的一条不变量在这里做对：同一辆车不被重复预订。
- **Requirements**：F1.4、F1.5、F2.1 到 F2.4、F4.1、F4.2、N2、N3。
- **任务**
  1. Contract：`booking.graphqls`（`Reservation`、报价、创建、取消）、`fleet/v1/fleet.proto`（查可用、占用、释放）。
  2. `booking-service`：订单表、状态机、报价计算。
  3. `booking → fleet` 的 gRPC：订车时占住这辆车的这段时间；两个请求同时来只成功一个。
  4. `graphql-gateway`：把 `fleet` 和 `booking` 两个 subgraph 合成一个 supergraph；界面只连它。
  5. `ui-web`：日期选择、详情页和报价、确认页、我的行程、取消。
  6. Playtester 的探索脚本：并发抢同一辆车。
- **`graphql-gateway` 用什么：已定 Hive Gateway（2026-12-10）。** 下面是当时比较的三个选项。

| 选项 | 是什么 | 代价 |
|---|---|---|
| Apollo Router | Rust 写的现成二进制，两套后端共用一个 | 新依赖；Elastic License v2（自己用没问题，不能当托管服务卖） |
| Hive Gateway | Node 写的现成 gateway，MIT | 新依赖；多一个 Node 进程 |
| 自己写 | Python 和 Java 各写一个最小的 query planner | 没有新依赖；工作量最大，而且这不是你要学的重点（重点是 LB、路由、限流） |

  - 选 Hive Gateway 的原因：本机已经有 Node，`npm install` 就装好，Windows 上不用另外下载 `router.exe` 和 `rover.exe`；MIT。自己写 query planner 是个大坑，而且不是这个项目要练的重点。
  - `architecture.md` 里 `graphql-gateway` 在两个 stack 各占一个端口：同一个程序跑两份配置（subgraph 地址不同）。
  - 细节：[Design Doc](Design%20Doc.md) 4.7。
- **做完的标志**：并发 20 个请求订同一辆车同一段时间，恰好 1 个成功；取消后能重新订；报价重复算结果相同。
- **演示客户**：P1 还没有登录，所有订单记在一个固定的演示客户名下；P2 换成真的。

### P2 账号

- **目标**：订单属于人。
- **Requirements**：F3.1 到 F3.3、F4.1。
- **任务**
  1. Contract：`user.graphqls`（注册、登录、`me`）；`Reservation.customer` 通过 `@key` 引用 `User`。
  2. `user-service`：用户表、密码哈希、签发 JWT。
  3. `booking-service` 从请求里取用户身份；只返回自己的订单。
  4. `ui-web`：注册、登录、退出；没登录点预订时跳去登录。
- **做完的标志**：A 看不到也取消不了 B 的订单；一个 query 同时取回 `Reservation` + `Vehicle` + `User`（三个 subgraph）。
- **已定**（2026-12-10）：密码哈希用 `argon2-cffi`（Argon2id），JWT 用 `PyJWT`（HS256）。细节：[Design Doc](Design%20Doc.md) 4.8。

### P3 入口

- **目标**：`architecture.md` 第 3 节的全部内容：可切换的 LB、Router、Sliding Window + Burst 限流。这是这个项目的学习重点。
- **Requirements**：N5、N6、N7。
- **任务**
  1. `api-gateway`：转发 `/graphql` 和 `/healthz`；验 JWT。
  2. `RouteMatcher`：`AwsPassthroughRouter` 和 `NaivePrefixRouter`。
  3. `UpstreamBalancer`：`AwsAlbPassthroughBalancer` 和 `NaiveRoundRobinBalancer`（带健康检查）。
  4. 限流：`PolicyProvider`（内存，带 etcd / ZooKeeper 适配口）+ `RateLimitCounterStore`（`LocalCacheCounterStore`、`RedisCounterStore`）。
  5. `local-cache`：本地的计数服务。
  6. 界面改成只连 `api-gateway`。
- **做完的标志**：超过限额收到 429，窗口滑过之后恢复；杀掉一个上游副本，请求自动走另一个；改一个配置项就切换策略，业务代码零改动；同一个邮箱 60 秒内登录超过 10 次被拒绝（P2 评审要求）。
- **已定**（2026-12-10）：转发用 `httpx`；`RedisCounterStore` 留到 P8，P3 做接口、契约测试和本地实现；`local-cache` 用 HTTP + JSON。细节：[Design Doc](Design%20Doc.md) 4.9。

### P4 Java

- **目标**：`1java` 做出 P0 到 P3 的全部内容。
- **任务**：按 P0 → P3 的顺序，每个服务一个任务；检查命令是 `STACK=java python scripts/verify.py phase P<n>`。
- **做完的标志**：P0 到 P3 的验收测试在 `STACK=java` 下全过，测试文件一个字不改；界面把后端地址从 `9080` 换成 `8080` 照常工作。
- **之后**：P5 起每个阶段两边一起做。

### P5 柜台

- **Requirements**：F3.4、F3.5、F5.1 到 F5.5。
- **任务**：角色和权限；订单状态机补全（`ACTIVE`、`COMPLETED`、`NO_SHOW`）；Staff 页面（找订单、交车、收车）；晚还计费。
- **做完的标志**：一个订单能从预订走到还车结束；每一步非法的状态跳转都被拒绝；Customer 调不了 Staff 的 mutation。

### P6 车队

- **Requirements**：F1.6、F1.7、F4.3、F6.1 到 F6.4。
- **任务**：Admin 页面（车、门店、价格）；维修停用；按车型级别订并在取车时分配；改订单日期。
- **做完的标志**：下架或停用的车搜不到；某个级别订满之后再订被拒绝；改日期失败时原订单原样保留。

### P7 价格

- **Requirements**：F2.5、F2.6、F7.1 到 F7.3。
- **任务**：分项报价；选项；异地还车；周租月租折扣；模拟付款（预授权、扣款、释放）。
- **付款单独成服务还是写在 `booking` 里**

| | 写在 `booking` 里 | 单独的 `payment-service`（建议） |
|---|---|---|
| 一致性 | 订单和付款在同一个库、同一个事务里，最简单 | 跨服务：要 idempotency key，失败要补偿（订单建了、预授权失败就取消订单） |
| 代价 | 几乎没有 | 多一个服务，两套后端各写一遍 |
| 得到什么 | 功能 | 功能 + 这个项目本来想练的东西：幂等、saga、只追加的账本 |

  - 建议单独成服务：付款的写入是只追加的账本，失败方式和订单不一样；真实系统里它也总是独立的。
  - **读写不拆服务**。读多写少的是"找车"，它和写（hold）必须看同一份数据才不会重复预订。要分担读压力，用数据库层的办法：Aurora 的 reader endpoint / Cloud SQL 的 read replica，只给不要求最新的查询用（车的目录），查可用和下单永远走 writer。这是 P8 之后的配置项，不是新服务。
- **做完的标志**：每个报价的分项加起来等于合计；付款的每一步在订单上留有记录；取消一定释放预授权；同一个付款请求重发不会扣两次。

## 3. 第二段的任务

### P8 上云：先 AWS，再 GCP

- **目标**：同一份业务代码、同一套验收测试，在两朵云上都跑通。两组互不依赖，先做 P8-a。
- **每一步花钱的操作都先问你。**

| 层 | P8-a AWS（`infra/aws/`，已有模块） | P8-b GCP（`infra/gcp/`，现在是占位） |
|---|---|---|
| 跑容器 | ECS Fargate | **Cloud Run**（最像 Fargate：给镜像就跑，不管机器） |
| 入口 | ALB | Global External Application Load Balancer + Serverless NEG |
| 数据库 | Aurora PostgreSQL Serverless v2 | Cloud SQL for PostgreSQL |
| 限流计数 | ElastiCache Redis | Memorystore for Redis |
| 密钥 | Secrets Manager | Secret Manager |
| 镜像仓库 | ECR | Artifact Registry |
| 服务的身份 | 每个服务一个 ECS task role | 每个服务一个 service account |
| 服务访问私网 | VPC 子网 + security group | Direct VPC egress（或 Serverless VPC Access connector） |

- **任务（两组一样的步骤）**
  1. 每个服务一个容器镜像（两朵云共用同一个 Dockerfile）。
  2. SQLite 换 Postgres、Local Cache 换 Redis：只改配置。
  3. 云上的身份和权限：每个服务一个最小权限的身份，只能读自己的密钥、连自己的库；服务之间只放行需要的调用。
  4. Terraform：P8-a 用已有模块；P8-b 写 `infra/gcp/` 的模块，先 offline validate。
  5. `terraform apply`，验收测试对着云上的入口地址跑。
- **Cloud Run 和 ECS 的三个差别（P8-b 要处理）**
  - 默认缩到 0：第一个请求有冷启动。`api-gateway` 设最少 1 个实例。
  - 一个服务对外只有一个端口：现在 subgraph 同时开 HTTP 和 gRPC 两个端口，上 Cloud Run 要么合到一个端口（HTTP/2），要么拆成两个 Cloud Run 服务。
  - 入口自带负载均衡：和 AWS 一样走 passthrough 策略，手写的 LB 只在本地用。
- **做完的标志**：同一套验收测试对 AWS 的地址和 GCP 的地址都通过；业务代码零改动；每个服务用自己的身份，拿不到别的服务的密钥。

### P9 车主挂车

- **Requirements**：F8.1 到 F8.4。
- **任务**：`Vehicle` 加 `ownerType` 和 `owner`；Host 挂车的页面；可租日历；`PENDING` 状态和接受 / 拒绝 / 超时；搜索结果混排。
- **做完的标志**：一个普通用户挂的车能被另一个用户搜到、订到；车主拒绝或超时后日期释放。

### P10 评价和收入

- **Requirements**：F8.5、F8.6。
- **任务**：行程结束后的互评；车的平均分；车主收入页（模拟结算）。
- **做完的标志**：只有完成的行程能评；每个行程每方只能评一次；收入等于已完成订单金额减去平台抽成。

## 4. 和之前 Phase 编号的关系

2026-12-02 的文档用过 "Phase 1 到 5"。从今天起以本文的 P0 到 P10 为准。

| 旧编号 | 内容 | 现在 |
|---|---|---|
| Phase 1 | 架构文档、Terraform、空骨架 | 已做完，算作 P0 之前的准备 |
| Phase 2 到 4 | 两套后端的全部服务 | 拆成 P0 到 P4，按竖切而不是按层 |
| Phase 5 | `ui-web` | 并入每个阶段 |
