# Sequoia Drive Design Doc

> 怎么做：目录、领域模型、服务规则、测试和反馈闭环、依赖清单。系统拓扑（gateway、Federation、限流）在 [architecture](architecture.md)，这里不重复。
> 状态：v2（2026-12-10）。P1（预订）的设计已写到能直接拆任务的深度，见第 4 节；P2 起的阶段开工时补。

## Index

- [1. 文档各管什么](#1-文档各管什么)
- [2. 目录](#2-目录)
- [3. 领域模型](#3-领域模型)
- [4. P1 预订链路](#4-p1-预订链路)
  - [4.1 进程和端口](#41-进程和端口)
  - [4.2 订一辆车](#42-订一辆车)
  - [4.3 不重复预订怎么保证](#43-不重复预订怎么保证)
  - [4.4 两步写的顺序](#44-两步写的顺序)
  - [4.5 报价和时间](#45-报价和时间)
  - [4.6 错误码](#46-错误码)
  - [4.7 graphql-gateway](#47-graphql-gateway)
  - [4.8 账号和身份（P2）](#48-账号和身份p2)
  - [4.9 入口 api-gateway（P3）](#49-入口-api-gatewayp3)
- [5. 服务规则](#5-服务规则)
- [6. 测试和反馈闭环](#6-测试和反馈闭环)
- [7. 命令和依赖](#7-命令和依赖)
- [8. Where This Fits](#8-where-this-fits)
- [9. References](#9-references)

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
    fleet_service/               一个服务一个包：main.py、schema.py、models.py、db.py、seed.py；P1 加 holds.py、grpc_server.py
    booking_service/             P1：main.py、schema.py、models.py、db.py、pricing.py、fleet_client.py
    sequoia_proto/               从 contracts/proto 生成的 gRPC 代码，不进 git（scripts/gen_proto.py 生成）
    tests/unit/                  这一套后端自己的单元测试
  1java/                         P4 起：Gradle 多模块，一个服务一个模块
  graphql-gateway/               P1：Hive Gateway 的配置和合成 supergraph 的脚本；两套后端共用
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
| `VehicleHold` | fleet | `vehicleId`、`startAt`、`endAt`、`reservationId`（唯一） | P1 |
| `Reservation` | booking | `id`（UUID）、`confirmationCode`（唯一）、`vehicleId`、`customerId`、`pickupAt`、`returnAt`、`status`、`days`、`dailyRateCents`、`subtotalCents`、`taxCents`、`totalCents`、`createdAt` | P1 |
| `Reservation`（P5 加的） | booking | `pickedUpAt`、`returnedAt`、`odometerOut`、`odometerIn`、`fuelOut`、`fuelIn`、`lateFeeCents`、`finalTotalCents`（取车、还车之前是空的） | P5 |
| `User` | user | `email`、`passwordHash`；P5 加 `role`、`fullName`、`phone`、`licenseNumber`、`licenseExpiresOn` | P2、P5 |

- **不重复预订靠 `VehicleHold`，而且只有 `fleet-service` 能写它。**
  - `booking` 订车时通过 gRPC 让 `fleet` 插入一条 hold；`fleet` 在一个事务里检查重叠再插入。
  - 两段时间重叠的定义：`a.start < b.end AND b.start < a.end`（半开区间，前一个人 10 点还、后一个人 10 点取不算重叠）。
  - 具体怎么保证原子见 4.3。
- **订单存的是下单那一刻的价格**（`dailyRateCents` 到 `totalCents` 五个字段）。以后车的日租金变了，老订单不变。
- **`Reservation.customerId`**：P1 一律是固定值 `demo`；P2 换成登录的人。列现在就有，P2 不用改表。
- **订单状态机**（P1 只有前两个状态，P5 起有 `ACTIVE`、`COMPLETED`、`NO_SHOW`；每一步是一条带旧状态条件的 UPDATE，并发只有一个赢）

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

## 4. P1 预订链路

平白地说：界面只找 `graphql-gateway`；查车问 `fleet`，订车问 `booking`；`booking` 自己不知道车空不空，每次都通过 gRPC 让 `fleet` 占住。

### 4.1 进程和端口

```text
+--------+  /graphql  +-----------------+  GraphQL  +-----------------+
| ui-web | ---------> | graphql-gateway | --------> | fleet-service   |
| :5173  |  (proxy)   | :9081 (Hive)    |           | :9083 HTTP      |
+--------+            +--------+--------+           | :50063 gRPC     |
                               |                    +--------+--------+
                               | GraphQL                     ^
                               v                             | gRPC
                      +-----------------+   GetVehicle       |
                      | booking-service | --CreateHold-------+
                      | :9084 HTTP      |   ReleaseHold
                      +-----------------+
```

| 服务 | `STACK=python` | `STACK=java` | 库 |
|---|---|---|---|
| `graphql-gateway` | `9081` | `8081` | 无 |
| `fleet-service` | HTTP `9083`、gRPC `50063` | `8083`、`50053` | `fleet.db`：`locations`、`vehicles`、`vehicle_holds`、`class_rates`（P6） |
| `booking-service` | HTTP `9084` | `8084` | `booking.db`：`reservations` |
| `user-service`（gRPC 从 P5 起） | HTTP `9082`、gRPC `50062` | `8082`、`50052` | `user.db`：`users` |
| `payment-service`（P7） | HTTP `9086`（只有 `/healthz`）、gRPC `50065` | `8086`、`50055` | `payment.db`：`ledger_entries`，只追加 |

- 一个服务一个进程：`fleet-service` 的 HTTP 和 gRPC 在同一个进程里（gRPC server 在 FastAPI 的 lifespan 里起停）。
- `booking-service` 在 P1 没有人通过 gRPC 调它，所以不开 gRPC 端口（`50064` 留着）。
- `booking` 找 `fleet` 的地址来自环境变量 `FLEET_GRPC_TARGET`，默认 `localhost:50063`。P5 起 `booking` 也找 `user`（`GetCustomer` 查驾照、`FindCustomerByEmail` 按邮箱找单），地址是 `USER_GRPC_TARGET`，默认 `localhost:50062`。

### 4.2 订一辆车

`createReservation(vehicleId, pickupAt, returnAt)` 在 `booking-service` 里按这个顺序走，前一步失败就不走后一步：

1. **本地检查**（不出进程）：时间合不合法，见 4.5。
2. **`GetVehicle`**（gRPC）：车存在吗，日租金多少。不存在 → `VEHICLE_NOT_FOUND`。
3. **算价**：`pricing.quote(daily_rate_cents, pickup_at, return_at)`，纯函数。
4. **生成 `reservation_id`**（UUID）。先有 id 再占车，这样占车这一步可以安全重试。
5. **`CreateHold`**（gRPC）：`fleet` 原子地检查并插入。有重叠 → `VEHICLE_UNAVAILABLE`。
6. **插入 `Reservation`**，状态 `CONFIRMED`，带确认号和价格。
   - 这一步失败：调 `ReleaseHold(reservation_id)` 把车放掉，再把错误抛出去。

- **时间预算**：网关等 10 秒。驾照检查（P5）、第 2 步和第 5 步共用一个 4 秒的 deadline，剩下的留给第 6 步（SQLite 等写锁最多 5 秒）。第 6 步等到数据库连接和写锁以后再看一次时间：从开始算超过 9 秒就不提交，走"这一步失败"那条路。否则网关已经回了 504，订单却还能提交成功，顾客拿不到确认号。
- `CreateHold` 没有回答（连不上或超时）：hold 可能已经写进去了，所以再调一次 `ReleaseHold`（最多 1 秒）。

- **P7 的第 5.5 步，预授权**：占到车以后、写订单以前，用 key `<订单 id>:auth:1` 调 payment 的 `Authorize`，最多等 3 秒。
  - 被拒 → `PAYMENT_DECLINED`；没有回答或连不上 → 对同一个 key 调 `Void`（先到也有效），再答 `PAYMENT_TIMEOUT`。两种都放车。
  - 第 6 步失败：放车和作废预授权同时做，各最多 1 秒。
- **P7 的其他检查**：选项在本地检查；还车门店在第 2 步之后问 `GetLocation`；`expectedTotalCents` 在占到车以后比，不同就放车、答 `PRICE_CHANGED`。

- **确认号**：`SQ-` 加 6 位，字符集 `ABCDEFGHJKMNPQRSTUVWXYZ23456789`（去掉了容易看错的 `I`、`L`、`O`、`0`、`1`）。随机生成，撞了唯一约束就重新生成。
- **`quote` query** 走第 1 到 3 步，不占车。所以"报价"和"下单的价格"是同一个函数算的，不会不一致。

### 4.3 不重复预订怎么保证

- **Goal**：不变量 I3：同一辆车的两个有效订单时间不重叠，任何并发下都成立。
- **Must hold**："检查有没有重叠"和"插入 hold"之间不能插进别人的写入。
- **Goes wrong**：先 `SELECT` 看有没有重叠，再 `INSERT`。两个请求同时 `SELECT` 都看到空的，然后都插入成功：重复预订。
- **Fix**：让数据库来排队，而不是进程里的锁（进程里的锁在起两个副本时就失效了）。

| 环境 | 做法 |
|---|---|
| `local`（SQLite） | 占车的事务用 `BEGIN IMMEDIATE` 开始：一开始就拿到写锁，别的写事务排队等。然后检查重叠、插入、提交 |
| `dev`（Postgres，P8） | 表上加 exclusion constraint：`EXCLUDE USING gist (vehicle_id WITH =, tstzrange(start_at, end_at) WITH &&)`。数据库自己拒绝重叠的行 |

- 这段逻辑只在一个函数里：`fleet_service/holds.py` 的 `create_hold(...)`。换数据库只改这一个函数。
- `vehicle_holds.reservation_id` 有唯一约束。同一个 `reservation_id` 再来一次：参数相同就直接返回成功（幂等），不插第二条。
- **P8 要注意（P6 起）**：改日期时同一张订单会短暂有新旧两条 hold，而且时间可以重叠（`CreateHold` 的 `replaces`）。上面的 exclusion constraint 会拒绝它：到时加一列订单 id，约束里多写 `reservation WITH <>`（`btree_gist` 支持），同一张订单的两条不算冲突。
- **查可用**（`vehicles(pickupAt, returnAt)`）是普通的读：`NOT EXISTS` 一条重叠的 hold。读到的结果可能马上过期，没关系：真正的裁决在 `CreateHold`。

### 4.4 两步写的顺序

订车和取消都要写两个库（`booking.db` 和 `fleet.db`），没有跨库事务。规则只有一条：**hold 可以比订单多活一会儿，订单不能比 hold 多活。**

| 操作 | 顺序 | 中间崩了会怎样 |
|---|---|---|
| 订车 | 先占车（hold），再写订单 | 留下一条没有订单的 hold：这辆车这段时间白白被占。不好，但不是重复预订 |
| 取消 | 先把订单改成 `CANCELLED`，再放车 | 同上：订单已取消，车还被占着 |
| 没来取车（P5） | 先把订单改成 `NO_SHOW`，再放车；一次调用最多标记 4 秒（从查询开始算，等 SQLite 的锁也算在内），最多 1000 个，同时放 10 辆，剩下的留给下一次 | 同上；记 ERROR，不重试 |
| 改日期、柜台换车（P6） | 先占新的，再改订单（条件：还是 `CONFIRMED`，`hold_key` 没变），最后放旧的；第 2 步改到 0 行就放新的。`booking_service/changes.py` | 多一条 hold，不会少一条 |

- **P7：预授权守同一条规矩**，它也可以比订单多活一会儿，反过来不行。

| 操作 | 预授权在哪一步 | 中间崩了会怎样 |
|---|---|---|
| 订车 | 占车之后、写订单之前 | 没有订单的预授权：每小时的对账作废它 |
| 改日期 | 占新的之后先授权新金额，再改订单，最后作废旧的 | 多一笔预授权，同上 |
| 取消、没来取车 | 改状态的同一个 UPDATE 写 `payment_pending`，然后作废 | 标记还在：每分钟的任务再试 |
| 还车 | 同上，扣 `finalTotalCents`（key `<订单 id>:capture`）；异地还车同时写 `move_pending`，让 fleet 搬车 | 同上；没搬成之前对账不放这条 hold |

- 代码：`booking_service/pending.py`（Java `Pending`）和 `orphans.py`（`Orphans`）。每个调用都是幂等的，重复没有作用。
- 反过来的顺序（先写订单再占车、先放车再改订单）中间崩了，会出现"有效订单没有 hold"，别人就能订走同一辆车。这是 S1，所以不许。
- 孤儿 hold 怎么清（P6，`booking_service/orphans.py`）：`booking-service` 每小时问 `fleet` 要超过 10 分钟的订单 hold（每页 500 条），没有 `CONFIRMED` 或 `ACTIVE` 的订单在用的就放掉。先问 `fleet` 再查自己的表；一轮最多 60 秒，剩下的等下一小时。停用的 hold 不在这个列表里。

### 4.5 报价和时间

```text
days          = ceil((returnAt - pickupAt) / 24h)，最少 1（按实际小时数，跨夏令时切换也一样；2026-12-10 你确认保持）
subtotalCents = days * dailyRateCents
taxCents      = (subtotalCents * 825 + 5000) // 10000      # 8.25%，四舍五入到分，全程整数
totalCents    = subtotalCents + taxCents
```

- **P7 起**：合计是全部分项的和，税算在税前全部分项上；没有折扣、选项和费用时和上面逐分相同。规则写在 `contracts/graphql/booking.graphqls` 的 `LineItem`，分项存在 `reservation_line_items`，改日期时整组换掉。
- **异地还车（P7）**：有还车门店的 hold 在查重叠时当作没有结束时间，直到还车时 `MoveVehicle` 在一个写事务里搬车并让它恢复普通。

- **时间检查**，按这个顺序，第一个不过就返回它：
  1. `returnAt <= pickupAt` → `INVALID_DATES`
  2. `pickupAt < now` → `PICKUP_IN_PAST`
  3. `returnAt - pickupAt > 30 天`（正好 30 天可以）→ `RENTAL_TOO_LONG`
- **`now` 从外面传进来**：`pricing` 和校验函数的参数里有 `now`，resolver 从 context 里的 clock 取。单元测试传固定的时间。
- **`DateTime` scalar**（两个 subgraph 各自定义，写法一样）
  - 输出永远是 `YYYY-MM-DDTHH:MM:SSZ`：UTC、到秒、字面的 `Z`。
  - 输入只接受 RFC 3339 这一种写法：`YYYY-MM-DDTHH:MM:SS`，可带小数秒，结尾是 `Z` 或 `+05:00` 这样的时区（偏移在 -18:00 到 +18:00 之间，和 Java 的 `ZoneOffset` 一致）；进来就转成 UTC。其他写法（没有时区、小写 `z`、空格代替 `T`、周日期）一律拒绝，错误码 `INVALID_DATES`。收这么紧是为了 Java 那边能做到一模一样。
  - 不用 Strawberry 自带的 `DateTime`：它输出 `+00:00`，和 Java 那边对不上。
- **取消**：状态是 `CONFIRMED` 且 `now < pickupAt` 才能取消，否则 `CANNOT_CANCEL`。

### 4.6 错误码

业务错误是 GraphQL error，`extensions.code` 是契约，`message` 只是给人看的。界面和测试只认 `code`。

| `code` | 什么时候 | 谁返回 |
|---|---|---|
| `INVALID_DATES` | `returnAt <= pickupAt`；查车时只给了一个时间；时间写法不合法或不带时区 | fleet、booking |
| `PICKUP_IN_PAST` | 取车时间已过 | booking |
| `RENTAL_TOO_LONG` | 超过 30 天 | booking |
| `VEHICLE_NOT_FOUND` | 车不存在 | booking |
| `VEHICLE_UNAVAILABLE` | 这段时间被别人订了 | booking |
| `RESERVATION_NOT_FOUND` | 确认号不存在 | booking |
| `CANNOT_CANCEL` | 已取消，或取车时间已过 | booking |

- gRPC 这一层用状态码：`NOT_FOUND`、`ALREADY_EXISTS`（有重叠）、`INVALID_ARGUMENT`。`booking` 把它们翻译成上面的 `code`。
- `fleet` 连不上：不是业务错误，返回不带业务 `code` 的 GraphQL error；不许当成"车不可用"。

### 4.7 graphql-gateway

- **用 Hive Gateway**（2026-12-10 定，MIT，npm 包）。Python 和 Java 两套后端共用同一个程序，只是 subgraph 的地址不同。
- **supergraph 从 contract 合成，不从运行中的服务取**：`graphql-gateway/compose.mjs` 读 `contracts/graphql/*.graphqls`，用 `@apollo/composition` 合成 `supergraph.graphql`（不进 git）。
  - 好处：contract 之间合不起来（比如两个 subgraph 对同一个类型说法不一）在启动前就报错。
- **配置**：`/healthz` 做健康检查（`healthCheckEndpoint`）；关掉 landing page 和 GraphiQL，所以除了 `/graphql`、`/healthz` 和 `/readiness` 其余都是 404。
  - `/readiness` 是 Hive Gateway 自带的就绪检查，保留（2026-12-10 定）：它不是业务接口，P8 上云时负载均衡正好用它。
- 2026-12-10 在本机试过：跨 `fleet` 和 `booking` 的一个 query 能合并；subgraph 的 `extensions.code` 原样传到客户端（多一个 `serviceName` 字段）。
- **界面**：Vite 的代理从 `fleet-service` 改成 `graphql-gateway`（`9081`）。浏览器里的代码还是只请求相对路径 `/graphql`。

### 4.8 账号和身份（P2）

P2 让订单属于人。新增一个进程 `user-service`（HTTP `9082`），其余三处各改一点。

```
浏览器 --Authorization: Bearer <token>--> graphql-gateway --原样转发这个 header--> user / fleet / booking
                                                                                  （各自验证 token，不互相调用）
```

- **注册和登录**：`user-service` 管 `users` 表（`id`、`email` 唯一、`password_hash`、`created_at`），自己的库 `user.db`。
  - 邮箱先去掉首尾空白、转小写，再校验和保存，所以 `A@x.com` 和 `a@x.com` 是同一个账号。
  - 密码只存 Argon2id 的哈希（`argon2-cffi`，默认参数）。密码长度 8 到 128 个字符，不限制字符种类。
  - 登录失败只有一种说法（`INVALID_CREDENTIALS`，文字也相同），不透露邮箱是否注册过。邮箱不存在时也跑一次哈希验证，耗时接近。
  - 同一个邮箱并发注册：靠数据库的唯一约束，输的那个得到 `EMAIL_TAKEN`。
- **token**：JWT，HS256（`PyJWT`）。claims 只有 `sub`（用户 id）、`iat`、`exp`（24 小时后）。不放邮箱。
  - 密钥从环境变量 `JWT_SECRET` 读，至少 32 个字符；没有就拒绝启动。仓库里不写任何密钥：`scripts/dev.py` 每次启动随机生成一个传给各服务（你自己设了 `JWT_SECRET` 就用你的）。所以重启 `dev.py` 之后要重新登录。
  - 验证时把算法写死成 `HS256`（挡掉 `alg: none`），要求有 `exp` 和 `sub`。
  - **退出**就是浏览器丢掉 token，服务端没有会话。代价：token 在过期前无法作废。改密码、踢人下线是以后的事。
- **谁验证**：每个需要身份的 subgraph 自己验证（共用 `sequoia_common/auth.py`），不问 `user-service`。
  - `graphql-gateway` 只做一件事：把客户端的 `Authorization` header 原样转给 subgraph。
  - token 缺失、格式不对、过期、签名不对，一律当作"没人登录"：`me` 返回 `null`；需要客户的操作返回 `UNAUTHENTICATED`。不区分原因。
  - P3 的 `api-gateway` 会在入口再验一次，但 subgraph 里的验证不撤（纵深防御）。
- **`booking-service` 的变化**
  - `reservations`、`reservation`、`createReservation`、`cancelReservation` 需要登录；`quote` 不需要。`UNAUTHENTICATED` 排在所有输入校验之前。
  - `customer_id` 从 `"demo"` 换成 token 的 `sub`。所有查询都带 `WHERE customer_id = <我>`。
  - 别人的订单按"不存在"处理：`reservation(code)` 返回 `null`，`cancelReservation` 返回 `RESERVATION_NOT_FOUND`。不告诉对方这个确认号存在。
  - `Reservation.customer: User!` 只返回 `{ id }`；邮箱由 gateway 去 `user` subgraph 取（`User @key(fields: "id")`）。
  - hold 还是全局的：A 订了的车，B 同样订不了（`VEHICLE_UNAVAILABLE`）。
- **界面**
  - token 存在 `localStorage` 的 `sequoia.token`；每个请求带上。页面加载时用 `me` 确认它还有效，无效就清掉。
  - 新路由 `#/login`、`#/register`，可带 `?next=<原来的 hash>`，登录后回去。
  - 没登录点 Reserve 或进 My trips：去登录页，登录后回到原处。登录本身不会替你下单。
  - 任何请求返回 `UNAUTHENTICATED`：清掉 token，去登录页。
- **已知的限制**（P2 接受）
  - subgraph 的端口在本机是直接能访问的，`user` subgraph 的 `_entities` 可以按 id 查到邮箱。P3 起只有 `api-gateway` 对外。
  - 登录没有限流，可以被暴力猜密码。限流是 P3。
  - `localStorage` 里的 token 能被页面上的脚本读到（XSS）。界面不渲染任何用户输入的 HTML。
  - token 的签名有效但 `sub` 指向不存在的用户时，`booking` 的读操作仍把它当客户；P5 起 `createReservation` 会问 `user`，账号不存在就是 `UNAUTHENTICATED`。所以固定 `JWT_SECRET` 时不要只删 `user.db`，三个库一起删（`verify.py` 就是这么做的）。

### 4.9 入口 api-gateway（P3）

P3 在最前面加一层 `api-gateway`（`9080`），界面从此只连它。它做三件事：选路、选上游副本、限流。新增一个小进程 `local-cache`（`9089`）存限流计数。

```
浏览器 -> ui-web(Vite 代理) -> api-gateway :9080 -> graphql-gateway 副本 A :9081
                                   |                graphql-gateway 副本 B :9085
                                   +-- 计数 --> local-cache :9089 <-- 计数 -- user-service（登录限流）
```

- **边界**（`architecture.md` 2.1）：`api-gateway` 只看 HTTP 的 header 和路径，不解析 GraphQL。所以"这是一次登录"它不知道，登录的限流放在 `user-service` 里做，两边共用同一套计数代码和同一个 `local-cache`。
- **2026-12-10 你定的**：转发用 `httpx`；`RedisCounterStore` 留到 P8，P3 只做接口、契约测试和本地实现；`local-cache` 用 HTTP + JSON。

**一个请求在 `api-gateway` 里走的路**

1. **选路**（`RouteMatcher`）：方法和路径对上路由表才往下走，否则 404。
   - `NaivePrefixRouter`（`local` 默认）：表里只有 `POST /graphql`（转给上游）和 `GET /healthz`（自己回答）。
   - `AwsPassthroughRouter`（`dev` 默认）：不查表，全部转给上游；路径规则由 ALB 的 listener 管。
   - 开关：`GATEWAY_ROUTER_STRATEGY=naive_prefix|aws_passthrough`。
2. **大小**：请求体超过 100 KB 返回 413，不读完。
3. **身份**：有 `Authorization` 就用 `sequoia_common.auth` 验一次。合法：记下 `sub`。不合法：把这个 header 去掉再转发（下游按"没人登录"处理，和 P2 的行为一致），不在这里拒绝。
4. **限流**：算出客户端的 key，问计数服务放不放行；不放行返回 429。
5. **选副本**（`UpstreamBalancer`）并用 `httpx` 转发；把上游的状态码、`content-type` 和正文原样返回，加一个 `X-Upstream` header 说明是哪个副本答的（本地排查用）。
   - `NaiveRoundRobinBalancer`（`local` 默认）：副本列表来自 `GATEWAY_UPSTREAMS`（逗号分隔）；轮流选健康的副本。
     - 主动检查：每 2 秒 `GET /healthz`（超时 1 秒），失败一次就标记不健康，成功一次就恢复。
     - 被动检查：转发时连不上（请求还没发出去）就标记不健康，换下一个健康的副本重试一次。请求已经发出去之后的失败不重试（下单不是幂等的）。
     - 没有健康的副本：503，`UPSTREAM_UNAVAILABLE`。上游 10 秒没答：504，`UPSTREAM_TIMEOUT`。
   - `AwsAlbPassthroughBalancer`（`dev` 默认）：只有一个地址 `GATEWAY_UPSTREAM_URL`（ALB 或 ECS 的服务名），不做健康检查，因为 ALB 自己在做。
   - 开关：`GATEWAY_LB_STRATEGY=naive_round_robin|aws_alb_passthrough`。
- **切换策略不改业务代码**：处理请求的函数只认 `RouteMatcher`、`UpstreamBalancer`、`RateLimitCounterStore`、`PolicyProvider` 四个接口；具体用哪个实现在启动时按环境变量绑定一次，绑定处标 `# [SWITCH]`。
- `api-gateway` 自己的错误也是 GraphQL 的形状：`{"errors":[{"message":"...","extensions":{"code":"RATE_LIMITED"}}]}`，界面用同一段代码处理。

**限流：Sliding Window + Burst**

- **规则**：一条策略有两个滑动窗口，两个都没超才放行。
  - 持续：`window_seconds` 秒内最多 `sustained_limit` 次。
  - 突发：1 秒内最多 `burst_limit` 次。
- **算法：滑动日志**。每个 key 存最近的请求时间戳；来一个请求，先丢掉窗口外的，再数窗口内的。
  - 为什么不用固定窗口：窗口交界处可以连着打两倍的量。
  - 为什么不用"两个桶加权"的近似：日志是精确的，而且和 P8 的 Redis 版（有序集合 + Lua）是同一个算法，契约测试可以共用。代价是每个 key 占的内存和限额成正比。
  - **被拒绝的请求不记入**。否则一直重试的客户端永远出不来。
  - 检查和记录必须是一步（原子）：先读后写在并发下会多放。`record_and_allow(key, rules)` 是唯一的入口。
- **计数放哪**（`RateLimitCounterStore`）
  - `LocalCacheCounterStore`（`local` 默认）：HTTP 调 `local-cache` 的 `POST /v1/record`。`local-cache` 进程里一把锁保证原子；时间用 `local-cache` 自己的时钟，这样多个 `api-gateway` 副本看到的是同一个"现在"。
  - `InProcessCounterStore`：进程内的字典，给单元测试和单副本用。多副本时限额会翻倍，所以不是默认。
  - `RedisCounterStore`：P8。届时跑同一套契约测试。
  - 开关：`GATEWAY_RL_STORE=local_cache|redis|in_process`。
  - **计数服务挂了：放行，并记一条 ERROR 日志**。限流是保护，不是功能；不能因为它挂了全站不可用。失败后冷却 5 秒：冷却期内直接放行、不发请求（否则每个请求都白等 1 秒超时）；冷却期过后试一次，成功就恢复计数，失败再冷却。同时在途的计数调用最多 10 个，其余的在 store 里排队；排队的调用拿到名额后会再看一次冷却状态，所以冷却开始前排队的请求不会再去等超时。冷却期过后只有一个调用去探测，探测有结果之前其他调用直接放行。
  - **连接池分开**（P3-9）：转发、健康检查、计数调用各用自己的 `httpx` 连接池；计数调用 10 个保活连接（比 100 个快，实测）。1 秒超时只算连接、发送和等回答，等本地连接池空出来不算，所以客户端自己开很多连接不会被当成计数服务挂了。
- **策略从哪来**（`PolicyProvider`）：启动时从一个 JSON 文件读进内存（`InMemoryPolicyStore`），每个请求只读内存，不走网络。
  - `FilePolicyAdapter`（`local`）：每 2 秒看一次文件有没有变，变了就整体替换内存里的策略（热更新）。文件坏了保留旧策略并记 ERROR。
  - `EtcdPolicyAdapter`、`ZookeeperPolicyAdapter`：只留接口（host、port、`watch(callback)`），P8 再接。
- **本地的三条策略**

| 策略 | key | 持续 | 突发 | 谁执行 |
|---|---|---|---|---|
| `anonymous` | `ip:<对端地址>` | 6000 次 / 60 秒 | 600 次 / 秒 | `api-gateway` |
| `user` | `user:<token 的 sub>` | 600 次 / 60 秒 | 100 次 / 秒 | `api-gateway` |
| `login` | `login:<规范化后邮箱的 SHA-256 十六进制>`（定长，254 字符的邮箱也放得进 `local-cache` 256 字符的 key） | 10 次 / 60 秒 | 10 次 / 秒 | `user-service` |

- 对端地址是真实的 TCP 对端：`api-gateway` 用 uvicorn 的 `--no-proxy-headers` 启动（`scripts/dev.py` 的 `api_gateway_cmd`），否则本机来的 `X-Forwarded-For` 会改写 `request.client.host`，匿名限流可以被伪造的头绕过。`verify.py phase P3` 里的 `probes/xff_spoof.py` 检查这一点。

  - `anonymous` 在本地放得很宽，因为整套测试和你的浏览器都从同一个地址来。`X-Forwarded-For` 在本地不认（可以伪造）；P8 在 ALB 后面再认。
  - `login`：成功和失败都算一次；超过后连正确的密码也拒绝，返回 GraphQL 错误 `RATE_LIMITED`（HTTP 200，和其他业务错误一样）。一个请求里用别名塞多个 `login` 也是一个一个算。
    - 代价：别人可以故意把你的邮箱打满，让你 60 秒登不上。P2 评审要求的是挡住暴力猜密码，这个代价接受。
  - `api-gateway` 的 429 带 `Retry-After`（秒，向上取整）。

**本地怎么跑**

- `scripts/dev.py` 起：`local-cache`、三个 subgraph、两个 `graphql-gateway` 副本（`9081`、`9085`）、`api-gateway`、`ui-web`（代理改到 `9080`）。
- **杀掉一个副本的检查**放在 `verify.py phase P3` 里（它管着进程）：停掉 `9085`，连发 50 个请求全部成功且都由 `9081` 回答；再把它起回来，几秒内两个副本又都在回答。
- **已知的限制**（P3 接受）
  - subgraph 和 `graphql-gateway` 的端口本机仍然能直接访问，绕过 `api-gateway` 的限流。登录限流在 `user-service` 里，绕不过。
  - `api-gateway` 本地只起一个副本；"多个副本共用计数"用测试证明（两个应用实例连同一个 `local-cache`，限额不翻倍）。
  - `local-cache` 的计数只在内存里，重启清零。

## 5. 服务规则

每条都有测试或评审守着。

1. **GraphQL only**：对外只有 `/graphql`；`/healthz` 是唯一的普通 HTTP 路由。
2. **Contract first**：服务实际提供的 schema 和 `contracts/graphql/` 逐字段一致。验收测试用 introspection 对照。
3. **一个服务一个库**：服务之间不读对方的表；要数据就走 gRPC（同步命令）或 Federation（界面聚合）。
4. **钱是整数美分**：字段名以 `Cents` 结尾，类型 `Int`。
5. **时间是 UTC**：API 里是 ISO-8601 字符串；业务逻辑不直接读系统时钟，时钟从外面传进来（测试才能控制"现在"）。
6. **种子数据是确定的**：同样的代码每次启动得到同样的门店和车，id 也一样。
7. **两套后端只差端口**：Python `9080-9089` / `50062-50065`，Java `8080-8089` / `50052-50055`。
8. **业务错误带 `extensions.code`**：清单在 4.6 和 contract 文件头。新的错误先加进 contract。

## 6. 测试和反馈闭环

### 6.1 三层测试

| 层 | 在哪 | 谁写 | 测什么 | 怎么跑 |
|---|---|---|---|---|
| 单元 | `2python/tests/unit/`、`ui-web/src/**/*.test.ts`、`1java/**/src/test/` | implementer | 一个函数、一个 resolver，不起服务 | `python scripts/verify.py logic` |
| e2e | `tests/e2e/` | implementer、修 bug 时 | 起真服务，走 HTTP 和浏览器 | `python scripts/verify.py` |
| 验收 | `tests/acceptance/P<n>/` | Planner，锁定 | 这个阶段"做完的标志" | `python scripts/verify.py phase P<n>` |

- e2e 和验收测试是**黑盒**：只知道 URL，不 import 任何后端代码。
  - `STACK=python`（默认）测 `9080` 段，`STACK=java` 测 `8080` 段。同一份测试就是 parity 检查。
- API 测试用 pytest + httpx；界面测试用 Playwright。

### 6.2 不变量（Playtester 每次写操作之后都检查）

| # | 不变量 | 哪个阶段起 |
|---|---|---|
| I1 | 任何 query 返回的 `Vehicle.location` 都是 `locations` 里的一个 | P0 |
| I2 | 带筛选的结果是不带筛选结果的子集，且每一条都符合筛选条件 | P0 |
| I3 | 同一辆车的两个有效订单时间不重叠 | P1 |
| I4 | 订单的 `totalCents` 等于按公式重新算的结果 | P1 |
| I5 | 取消或结束的订单不占用车 | P1 |
| I6 | 任何两个账号的 `reservations` 没有相同的确认号 | P2 |
| I7 | 账号 B 用账号 A 的确认号查 `reservation` 得到 `null` | P2 |

另有三个脚本在 `scripts/probes/`（P3 起）：`failover.py` 由 `verify.py phase P3` 调用（停掉副本 B，50 个请求全部 200 且都由副本 A 回答，再启动，10 秒内两个副本都回答）；`rate_limit.py`（新账号突发，数 200 和 429、查 `Retry-After`、量恢复时间、另一个账号不受影响）；`latency.py`（找车列表和报价各 200 次，打印 p50、p95、p99，p95 超过 300 ms 退出 1，N7；不进 `verify.py`）。后两个由 Playtester 手动运行。

### 6.3 探索清单（Playtester 至少试这些）

- 不存在的 id、错的枚举值、超长字符串、负数和极大的数。
- 同一个 mutation 连发两次；两个重叠的预订同时发。
- 还车早于取车、取车在过去、租期为 0。
- 界面：筛选条件乱序切换、刷新、后退、把窗口缩到手机宽度。
- 边缘（P3 起）：跑 `scripts/probes/rate_limit.py` 和 `scripts/probes/latency.py`。

### 6.4 严重程度和报告格式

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

## 7. 命令和依赖

### 7.1 命令契约

| 命令 | 内容 | 用在哪 |
|---|---|---|
| `python scripts/verify.py logic` | 类型检查 + 单元测试，不起服务 | Stop hook，几十秒 |
| `python scripts/verify.py` | 上面 + 起本地全套 + `tests/e2e/` | 每个任务完成的判定 |
| `python scripts/verify.py phase P<n>` | 上面 + `tests/acceptance/P0` 到 `P<n>` | 阶段末 |
| `python scripts/dev.py` | 起本地全套，Ctrl+C 全停 | 你自己用、Playtester |

- 两个脚本都认 `STACK=python|java`，默认 `python`。
- 用 Python 写而不是 shell：你的机器是 Windows，两套后端也都需要 Python 来跑测试。

### 7.2 预先批准的依赖

清单以外的要问你。

| 用在哪 | 包 |
|---|---|
| `2python` 运行 | `fastapi`、`uvicorn`、`strawberry-graphql`、`sqlalchemy`、`aiosqlite`、`grpcio`、`grpcio-tools`、`protobuf`；P2 起 `argon2-cffi`、`PyJWT`；P3 起 `httpx` 也用在运行时（都是 2026-12-10 批准） |
| `2python` 测试 | `pytest`、`pytest-asyncio`、`httpx` |
| `ui-web` | `react`、`react-dom`、`vite`、`@vitejs/plugin-react`、`typescript`、`vitest`、`@types/react`、`@types/react-dom` |
| 根目录测试 | `@playwright/test` |
| `graphql-gateway`（P1） | `@graphql-hive/gateway`、`@apollo/composition`、`graphql` |
| `1java`（P4） | Spring Boot 3.5.x、Netflix DGS 10.x、Spring Data JPA、`grpc-java`、SQLite JDBC（xerial）、JUnit 5；2026-12-13 加批：`hibernate-community-dialects`、protobuf Gradle 插件（D2），`spring-security-crypto`、`bcprov-jdk18on`、`jjwt`（D1） |

- **2026-12-13 批准（D1）**：`1java` 的 `spring-security-crypto`、`bcprov-jdk18on`、`jjwt`（密码哈希和 JWT）。
- **还没批准、到时候问**：Postgres 和 Redis 的驱动（P3 / P8）；界面的 GraphQL client 和 UI 组件库（现在用 `fetch` 和手写 CSS，够用就不加）。

## 8. Where This Fits

- **定位**：`architecture.md` 是"盒子和线"；本文是盒子里的数据和规则，以及怎么知道它是对的。
- **值得的时间**：读一遍第 3 到 6 节；每个阶段开工前看一眼第 3 节有没有要改的。
- **我应该能说出**
  - "不重复预订靠 fleet 里的 hold 表，只有 fleet 能写，检查和插入在一个事务里。"
  - "验收测试是黑盒的，所以同一套测试同时证明 Java 和 Python 行为一致。"
  - "订的是具体的车，所以以后加车主模式不用动预订链路。"
  - "两步写没有跨库事务，所以定顺序：hold 可以比订单多活，订单不能比 hold 多活。崩在中间只会白占一辆车，不会重复预订。"
  - "SQLite 上用 `BEGIN IMMEDIATE` 让写事务排队；Postgres 上用 exclusion constraint 让数据库自己拒绝重叠。"

## 9. References

- [Apollo Federation 2 subgraph spec](https://www.apollographql.com/docs/federation/subgraph-spec/)
- [Strawberry Federation](https://strawberry.rocks/docs/guides/federation)
- [Netflix DGS Federation](https://netflix.github.io/dgs/federation/)
- [SQLite transactions: `BEGIN IMMEDIATE`](https://www.sqlite.org/lang_transaction.html)
- [Hive Gateway](https://the-guild.dev/graphql/hive/docs/gateway)
- [PostgreSQL exclusion constraints](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-EXCLUSION)
