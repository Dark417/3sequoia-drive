# P6 Plan（提案）：车队

> 状态：**已批准**（2026-12-15，用户在 Jarvis `261215-0816-seq-p6-plan` 确认：按提案；D1 到 D8 全部 A）。任务在 `docs/Tasks.md` 第 8 节和 `tasks.json`。P6 的代码在 PR #12 合并后从 `main` 开新 lane 写。
> 原状态：提案（2026-12-15，Claude Code 云端会话写）。
> 来源：`docs/Roadmap.md` 的 P6；`docs/Requirements.md` 的 F1.6、F1.7、F4.3、F6.1 到 F6.4；现在的 `contracts/` 和两个 stack 的 `fleet`、`booking` 代码。

## Index

- [1. 目标和范围](#1-目标和范围)
- [2. 两个容易做错的地方](#2-两个容易做错的地方)
  - [2.1 改日期：先占新的，最后放旧的](#21-改日期先占新的最后放旧的)
  - [2.2 按级别订：不能只数数量](#22-按级别订不能只数数量)
- [3. Features](#3-features)
- [4. 数据模型和 API 的改动](#4-数据模型和-api-的改动)
- [5. 决策卡](#5-决策卡)
- [6. 顺序和规模](#6-顺序和规模)
- [7. 阶段出口](#7-阶段出口)
- [8. 风险](#8-风险)
- [9. Where This Fits](#9-where-this-fits)
- [10. References](#10-references)

---

## 1. 目标和范围

- **一句话**：车队经理（Admin）自己管车、门店、价格和维修；客户能按级别订车，能改日期。
- **两个 stack 一起做**，和 P5 一样：先改合同，锁 `tests/acceptance/P6/`，再写 `2python`，再写 `1java`。
- **不做**：付款、选项、异地还车、周租折扣（P7）；车主的车（P9）；动态定价（Requirements 第 4 节）。
- **开工条件**：PR #12 合并后，从 `main` 开新 lane。P6 不依赖卡 P5-F1-T2（D7 选 A 时）。

## 2. 两个容易做错的地方

### 2.1 改日期：先占新的，最后放旧的

就像换酒店房间：先拿到新房间的钥匙，再退旧房间。

- **Must hold**：有效订单的日期在任何时刻都有 hold（Design Doc 4.4：hold 可以多活，订单不能比 hold 多活）。
- **错的做法 1**：先放旧 hold，再占新的。新日期被占时，旧日期可能也被别人抢走了，"原订单不变"做不到。
- **错的做法 2**：在 `fleet` 里一步把 hold 改到新日期，再改订单。第二步失败时，订单还是旧日期，旧日期却没有 hold：别人能订走，重复预订。
- **对的做法**，三步：

| 步 | 在哪 | 做什么 | 崩在这步之后 |
|---|---|---|---|
| 1 | fleet | 加一条新 hold；查重叠时忽略这张订单自己的旧 hold | 多一条孤儿 hold |
| 2 | booking | `UPDATE ... WHERE status = 'CONFIRMED' AND hold_key = <旧>`，写新日期和新 `hold_key` | 旧 hold 成了孤儿 |
| 3 | fleet | 放旧 hold | 完成 |

- 第 2 步改到 0 行（同时有人取消、交车或也在改日期）：放掉第 1 步的新 hold，返回错误。
- **同一个办法也用来换车**（按级别订，柜台换一辆），所以只写一次。
- **代价**：崩在中间会留下孤儿 hold，车白白被占一段时间。这个问题 P1 就有，卡 D8 问要不要现在清。

### 2.2 按级别订：不能只数数量

- **直觉的做法**：DFW 有 2 辆 SUV，同一时刻订出去不超过 2 单就行。**有按车订的订单时，这是错的。**

```text
           Mon   Tue   Wed   Thu   Fri
SUV 1      [booked ]
SUV 2                        [booked ]
class?     [ - - - one SUV, all week - - - ]
```

- 每一天最多 2 单，数量没超；但没有一辆 SUV 整周有空。按数量会收下这单，取车后交不出车。
- **结论**：接单时必须确认"有一辆具体的车整段有空"。卡 D1 决定怎么做。

## 3. Features

### P6-F1 找车的排序和筛选（F1.6）

- **Story**：作为客户，我按价格排序，按座位数和变速箱筛选，和已有的筛选一起用。
- **验收**
  - 价格升序、降序；同价按 id，结果稳定。不传排序时还是按 id（P0 的锁定测试不变）。
  - 座位数是"至少 N 座"；变速箱是 Automatic 或 Manual；所有筛选用 AND 组合。
  - 筛选和排序写进 URL，刷新后还在。

### P6-F2 Admin 管车（F6.1）

- **Story**：作为 Admin，我加一辆车、改它的信息、下架它。
- **验收**
  - 加车后马上能搜到、能订。字段不合法是 `INVALID_VEHICLE`，什么都不存。
  - 下架后搜不到，也订不了，包括"先搜到、下架后才点预订"：检查在 `CreateHold` 的同一个写事务里。
  - 下架不影响已有订单：订单照样显示这辆车，能取车、还车、取消。
  - 下架可以撤销（重新上架）。不删行：旧订单要引用它。
  - 有未来订单的车不能改级别和门店：`VEHICLE_HAS_BOOKINGS`。其他字段随时能改。
  - 权限：没登录 `UNAUTHENTICATED`；Customer 和 Staff 都是 `FORBIDDEN`。

### P6-F3 门店（F6.2）

- **Story**：作为 Admin，我加门店，改它的营业时间。
- **验收**：新门店出现在筛选里；`code` 重复是 `LOCATION_CODE_TAKEN`；营业时间存下来并显示在详情页。是否强制见卡 D5。

### P6-F4 定价（F6.3）

- **Story**：作为 Admin，我给"DFW 的 SUV"定一个日租金。
- **验收**
  - 定价后，搜索、详情、报价、新订单用的都是新价；已有订单的价格一分不变。
  - 取消这个定价后，回到每辆车自己的价（卡 D3）。
  - 同一个价格从 `fleet` 一处算出：GraphQL 和 gRPC `GetVehicle` 必须一样。

### P6-F5 维修停用（F6.4）

- **Story**：作为 Admin，我把一辆车从周一到周三标成维修，这几天没人能订。
- **验收**
  - 停用期内搜不到、订不了；停用期外照常。结束或删除停用后马上能订。
  - 和订单抢同一段时间时只有一个成功：停用也是 `vehicle_holds` 的一行，走同一个重叠检查。
  - 停用期里已有订单时怎么办见卡 D4。

### P6-F6 改日期（F4.3）

- **Story**：作为客户，取车之前我把周五改成周六；改不了的话原订单不动。
- **验收**
  - 成功：日期和天数、金额一起变（价格规则见卡 D2），确认号不变，旧日期能被别人订。
  - 新日期被占：`VEHICLE_UNAVAILABLE`，订单逐字段不变，旧 hold 还在。
  - 新旧日期有重叠（往后推一天）能成功：自己的旧 hold 不算冲突。
  - 日期规则和下单一样（`INVALID_DATES`、`PICKUP_IN_PAST`、`RENTAL_TOO_LONG`、`LICENSE_EXPIRED`）；不是 `CONFIRMED` 或取车时间已过：`CANNOT_CHANGE`。
  - 并发：同一单同时改日期和取消，结束后没有多余的 hold，也没有"有效订单没有 hold"。

### P6-F7 按级别订（F1.7）

- **Stories**
  - 作为客户，我订"DFW 的 Midsize"，看到"Toyota Camry or similar"和总价。
  - 作为 Staff，交车时我能换成同门店、同级别的另一辆空车。
- **验收**
  - 某级别订满后再订：`CLASS_UNAVAILABLE`；取消一单后又能订。
  - N 辆车、并发 20 单按级别订同一段时间：恰好 N 单成功，没有两单拿到同一辆。
  - 按车订和按级别订混在一起也成立（上面 2.2 的例子是一条测试）。
  - 换车只对按级别订的单有效；换的车必须同门店、同级别、整段有空。
  - 界面：按级别订的单显示"级别 + or similar"，交车后显示具体的车。

### P6-F8 Admin 页面

- **验收**：Playwright 走一遍：加车 → 定价 → 客户订到 → 下架 → 搜不到。Staff 和 Customer 打开 `#/admin` 看到"没有权限"。新元素的 `data-testid` 在合同任务里定稿。
- 顺手补一个 P5 留下的缺口：`My trips` 在还车后显示最终金额（含晚还费）。现在只显示下单价。

## 4. 数据模型和 API 的改动

> 只加，不改已有字段。下面按推荐选项写；选了别的，这一节跟着改。

| 位置 | 改动 |
|---|---|
| `fleet.vehicles` | 加 `retired_at`（空 = 在用） |
| `fleet.locations` | 加 `opening_hours`（文字，可空） |
| `fleet.class_rates`（新表） | `location_id`、`vehicle_class`、`daily_rate_cents`；前两列一起唯一 |
| `fleet.vehicle_holds` | 加 `kind`（默认 `RESERVATION`；停用是 `MAINTENANCE`）。`reservation_id` 的唯一约束不动：它从 P6 起就是"hold 的 key"，第一条等于订单 id，改日期后的是 `<订单 id>#<随机>`（F0-T1 定稿时改的，原来写的是 `#2`、`#3`；原因见 Tasks 8.3），所以一张订单可以短暂有两条 hold，不用重建表 |
| `booking.reservations` | 加 `hold_key`（现在生效的那条 hold；空 = `id`）、`booked_class`（空 = 按车订） |
| `fleet.graphqls` | `vehicles` 加参数 `minSeats`、`transmission`、`sort`；`classOffers(locationId, pickupAt, returnAt)`；Admin 的 mutation：`addVehicle`、`updateVehicle`、`retireVehicle`、`restoreVehicle`、`addLocation`、`updateLocation`、`setClassRate`、`clearClassRate`、`addMaintenance`、`endMaintenance`；Admin 的列表查询（含下架的车和停用） |
| `booking.graphqls` | `quoteClass`、`createClassReservation(locationId, vehicleClass, pickupAt, returnAt)`、`changeReservationDates(confirmationCode, pickupAt, returnAt)`；`pickUp` 加可选参数 `vehicleId`；`Reservation.bookedClass` |
| `fleet.proto` | `CreateHoldRequest` 加 `replaces`（查重叠时忽略的那条旧 hold 的 key，空 = 没有）；新 RPC `CreateClassHold`（挑车和占车在一个写事务里，返回车和日租金）、`GetClassOffer` |
| `fleet-service` 的鉴权 | 现在它完全不看 token。加 `JWT_SECRET` 和 `admin_only`，复用 `sequoia_common.auth` 和 Java `common` 里已有的代码，不手写 |

- **`Reservation.vehicle` 保持非空**：卡 D1 选 A 才行。选 B 要把它改成可空，这是改已有接口，P1 到 P5 的锁定测试和界面都要动。

## 5. 决策卡

| 卡 | 问题 | 选项（成本） | 推荐 |
|---|---|---|---|
| D1 级别订单什么时候有车 | 怎么保证交得出车 | A：下单时系统悄悄分一辆，占住；客户只看到"or similar"，交车时 Staff 可以换（复用现有 hold，不重复预订的证明不变）。B：下单只占"级别的一个名额"，交车才分车（字面上的 F1.7；每次接单要重新算全部订单能不能排开，`vehicle` 变可空，约多一倍工作量） | **A**。代价：偶尔会拒绝一单，其实挪一挪别的单就能接 |
| D2 改日期后的价格 | 用哪个日租金 | A：下单时的日租金 × 新天数。B：今天的日租金重算整单。C：原来的天数用旧价，多出的天数用新价 | **A**。合同已写"以后改价不影响订单"，客户也好理解 |
| D3 级别定价和单车价 | 哪个优先 | A：有级别定价就用它，没有就用车自己的价；按级别订又没有级别定价时，用这家店这个级别里最低的单车价。B：定价时直接改写这些车的价格（不加表；撤销不了，新加的车不跟） | **A**。P9 车主的车有自己的价，也用得上 |
| D4 停用期里已有订单 | 怎么办 | A：拒绝，列出冲突的确认号，人去处理。B：允许，订单留着，柜台再想办法。C：自动把按级别订的单换到别的车，换不了再拒绝 | **A**。C 可以以后加 |
| D5 营业时间 | 要不要强制 | A：只显示文字，不限制取车时间。B：强制；要给门店加时区，推翻假设 A6（时间一律 UTC、不处理门店时区） | **A** |
| D6 第一个 Admin | 怎么来 | A：`SEED_ADMIN_EMAIL`，和 `SEED_STAFF_EMAIL` 一样，只在 `local`。B：Staff 账号兼任 | **A** |
| D7 Admin 改别人的角色 | P6 做吗 | A：不做（Requirements 没有这一条）。B：做；要先答卡 P5-F1-T2（`User.role`） | **A** |
| D8 孤儿 hold 的清理 | 现在做吗 | A：P6 加一个对账任务：每小时找出没有有效订单的 hold，超过 10 分钟的放掉（约 2 个 task）。B：继续当已知问题 | **A**。改日期让出现孤儿的地方从 3 处变成 5 处 |

## 6. 顺序和规模

```text
F0 contract + locked tests
 |
 +--> F1 search ------------------------------+
 |                                            |
 +--> F2 vehicles --> F3 locations            |
 |        |                                   +--> F8 Admin UI --> exit
 |        +--> F4 rates --+                   |
 |                        +--> F7 class ------+
 +--> hold_key --+--> F6 dates --+            |
                 +--> F5 maintenance ---------+
```

- 约 20 到 24 个 task（P5 是 15 个）。这是估计，不是测量。
- **太大的话可以切**：P6-a = F1 到 F5 加对应页面（Admin 管车队）；P6-b = F6、F7（客户侧）。两段各自能演示。建议不改阶段编号，分两个 PR。

## 7. 阶段出口

- `python scripts/verify.py phase P6` 和 `STACK=java python scripts/verify.py phase P6` 都过；P0 到 P5 的锁定测试一个字不改。
- `scripts/probes/parity.py` 加 P6 的步骤，零差异。
- 两个新 probe：并发按级别订（恰好 N 单成功）；改日期和取消同时来（没有缺的 hold，没有多的 hold）。
- Roadmap 的三条：下架或停用的车搜不到；级别订满后再订被拒绝；改日期失败时原订单原样保留。

## 8. 风险

| 风险 | 等级 | 怎么办 |
|---|---|---|
| 取消、`NO_SHOW` 现在按订单 `id` 放 hold；改过日期的订单要按 `hold_key` 放，漏改一处就留下孤儿 hold | 🟡 | 取消和 `NO_SHOW` 两处都改成读 `hold_key`；验收测试：改日期后取消，新日期能被别人订 |
| `fleet-service` 启动时只建表，不补列（P5 只给 `user` 和 `booking` 加了补列） | 🟡 | 合同任务之后的第一个 fleet 任务先接上已有的补列代码（`add_missing_columns`、Java `SqliteColumns`），用 P5 的旧库做测试 |
| P0 锁定测试要求"每家门店至少有一辆车" | 🟡 | P6 的测试排在 P0 之后跑，但它们加的门店也要有车，或放进自己的库 |
| P8 的 Postgres exclusion constraint 会拒绝同一张订单的新旧两条 hold | 🟡 | P8 加一列订单 id，约束里写 `<那一列> WITH <>`（`btree_gist` 支持）：同一张订单的两条不算冲突。P6 只记进 Design Doc 4.3，不写 Postgres 代码 |
| 上一位客户晚还时，hold 已结束但车不在店里 | 🟡 | 按级别订的单可以换车；按车订的单还是靠人处理。P6 不自动延长 hold |

## 9. Where This Fits

- **在全局里**：P6 之后租车行有了后台；P7 的价格直接建在 `class_rates` 上，P9 的车主挂车复用 `addVehicle` 和停用。
- **值得的时间**：批卡 10 到 15 分钟，重点看 D1、D2、D4。
- **我应该能说出**："改日期是三步：先占新的，再改订单，最后放旧的。崩在哪一步都只会多一条 hold，不会少一条。"
- **还有**："按级别卖车不能只数数量，因为每辆车已有的订单把空档切碎了。"

## 10. References

- [Design Doc](../Design%20Doc.md) 4.3 和 4.4：hold 的原子性和写的顺序
- [PostgreSQL: btree_gist](https://www.postgresql.org/docs/current/btree-gist.html)：exclusion constraint 里的 `<>`
- [SQLite: BEGIN IMMEDIATE](https://www.sqlite.org/lang_transaction.html)：为什么检查和插入之间插不进别人的写入
