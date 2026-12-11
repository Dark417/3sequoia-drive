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
| `User` | user | `email`、`passwordHash`、`role` | P2 |

- **不重复预订靠 `VehicleHold`，而且只有 `fleet-service` 能写它。**
  - `booking` 订车时通过 gRPC 让 `fleet` 插入一条 hold；`fleet` 在一个事务里检查重叠再插入。
  - 两段时间重叠的定义：`a.start < b.end AND b.start < a.end`（半开区间，前一个人 10 点还、后一个人 10 点取不算重叠）。
  - 具体怎么保证原子见 4.3。
- **订单存的是下单那一刻的价格**（`dailyRateCents` 到 `totalCents` 五个字段）。以后车的日租金变了，老订单不变。
- **`Reservation.customerId`**：P1 一律是固定值 `demo`；P2 换成登录的人。列现在就有，P2 不用改表。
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
| `fleet-service` | HTTP `9083`、gRPC `50063` | `8083`、`50053` | `fleet.db`：`locations`、`vehicles`、`vehicle_holds` |
| `booking-service` | HTTP `9084` | `8084` | `booking.db`：`reservations` |

- 一个服务一个进程：`fleet-service` 的 HTTP 和 gRPC 在同一个进程里（gRPC server 在 FastAPI 的 lifespan 里起停）。
- `booking-service` 在 P1 没有人通过 gRPC 调它，所以不开 gRPC 端口（`50064` 留着）。
- `booking` 找 `fleet` 的地址来自环境变量 `FLEET_GRPC_TARGET`，默认 `localhost:50063`。

### 4.2 订一辆车

`createReservation(vehicleId, pickupAt, returnAt)` 在 `booking-service` 里按这个顺序走，前一步失败就不走后一步：

1. **本地检查**（不出进程）：时间合不合法，见 4.5。
2. **`GetVehicle`**（gRPC）：车存在吗，日租金多少。不存在 → `VEHICLE_NOT_FOUND`。
3. **算价**：`pricing.quote(daily_rate_cents, pickup_at, return_at)`，纯函数。
4. **生成 `reservation_id`**（UUID）。先有 id 再占车，这样占车这一步可以安全重试。
5. **`CreateHold`**（gRPC）：`fleet` 原子地检查并插入。有重叠 → `VEHICLE_UNAVAILABLE`。
6. **插入 `Reservation`**，状态 `CONFIRMED`，带确认号和价格。
   - 这一步失败：调 `ReleaseHold(reservation_id)` 把车放掉，再把错误抛出去。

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
- **查可用**（`vehicles(pickupAt, returnAt)`）是普通的读：`NOT EXISTS` 一条重叠的 hold。读到的结果可能马上过期，没关系：真正的裁决在 `CreateHold`。

### 4.4 两步写的顺序

订车和取消都要写两个库（`booking.db` 和 `fleet.db`），没有跨库事务。规则只有一条：**hold 可以比订单多活一会儿，订单不能比 hold 多活。**

| 操作 | 顺序 | 中间崩了会怎样 |
|---|---|---|
| 订车 | 先占车（hold），再写订单 | 留下一条没有订单的 hold：这辆车这段时间白白被占。不好，但不是重复预订 |
| 取消 | 先把订单改成 `CANCELLED`，再放车 | 同上：订单已取消，车还被占着 |

- 反过来的顺序（先写订单再占车、先放车再改订单）中间崩了，会出现"有效订单没有 hold"，别人就能订走同一辆车。这是 S1，所以不许。
- 孤儿 hold 怎么清：P1 不清（记为已知问题）。`ReleaseHold` 是幂等的，所以 P5 加一个对账任务按 `reservation_id` 扫一遍就行。

### 4.5 报价和时间

```text
days          = ceil((returnAt - pickupAt) / 24h)，最少 1（按实际小时数，跨夏令时切换也一样；2026-12-10 你确认保持）
subtotalCents = days * dailyRateCents
taxCents      = (subtotalCents * 825 + 5000) // 10000      # 8.25%，四舍五入到分，全程整数
totalCents    = subtotalCents + taxCents
```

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
  - token 的签名有效但 `sub` 指向不存在的用户时，`booking` 仍把它当客户（`booking` 不查 `user` 的库，这是设计）。所以固定 `JWT_SECRET` 时不要只删 `user.db`，三个库一起删（`verify.py` 就是这么做的）。

## 5. 服务规则

每条都有测试或评审守着。

1. **GraphQL only**：对外只有 `/graphql`；`/healthz` 是唯一的普通 HTTP 路由。
2. **Contract first**：服务实际提供的 schema 和 `contracts/graphql/` 逐字段一致。验收测试用 introspection 对照。
3. **一个服务一个库**：服务之间不读对方的表；要数据就走 gRPC（同步命令）或 Federation（界面聚合）。
4. **钱是整数美分**：字段名以 `Cents` 结尾，类型 `Int`。
5. **时间是 UTC**：API 里是 ISO-8601 字符串；业务逻辑不直接读系统时钟，时钟从外面传进来（测试才能控制"现在"）。
6. **种子数据是确定的**：同样的代码每次启动得到同样的门店和车，id 也一样。
7. **两套后端只差端口**：Python `9080-9089` / `50062-50064`，Java `8080-8089` / `50052-50054`。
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

### 6.3 探索清单（Playtester 至少试这些）

- 不存在的 id、错的枚举值、超长字符串、负数和极大的数。
- 同一个 mutation 连发两次；两个重叠的预订同时发。
- 还车早于取车、取车在过去、租期为 0。
- 界面：筛选条件乱序切换、刷新、后退、把窗口缩到手机宽度。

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
| `2python` 运行 | `fastapi`、`uvicorn`、`strawberry-graphql`、`sqlalchemy`、`aiosqlite`、`grpcio`、`grpcio-tools`、`protobuf`；P2 起 `argon2-cffi`、`PyJWT`（2026-12-10 批准） |
| `2python` 测试 | `pytest`、`pytest-asyncio`、`httpx` |
| `ui-web` | `react`、`react-dom`、`vite`、`@vitejs/plugin-react`、`typescript`、`vitest`、`@types/react`、`@types/react-dom` |
| 根目录测试 | `@playwright/test` |
| `graphql-gateway`（P1） | `@graphql-hive/gateway`、`@apollo/composition`、`graphql` |
| `1java`（P4） | Spring Boot 3、Netflix DGS、Spring Data JPA、`grpc-java`、SQLite JDBC、JUnit 5 |

- **还没批准、到时候问**：Java 这边密码哈希和 JWT 的库（P4，对应 Argon2 和 jjwt）；Postgres 和 Redis 的驱动（P3 / P8）；界面的 GraphQL client 和 UI 组件库（现在用 `fetch` 和手写 CSS，够用就不加）。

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
