# P9 Plan（提案）：车主挂车

> 状态：**已批准**（2026-12-15，用户："按你默认推荐的模式进行选择，开始做"，收件箱 17:15；所有卡都选推荐项）。任务在 `docs/Tasks.md` 第 11 节。
> 原状态：提案（2026-12-15，Claude Code 云端会话写，收件箱 2026-12-15 12:20 第 6 条）。批准前不写任务、不写代码。
> 来源：[Roadmap](../Roadmap.md) 的 P9；[Requirements](../Requirements.md) 的 F8.1 到 F8.4。假设 P6、P7 已做完。P8 不是前提。

## Index

- [1. 目标和范围](#1-目标和范围)
- [2. 最容易做错的地方](#2-最容易做错的地方)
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

- **一句话**：普通用户挂自己的车，别人能搜到、能订；车主可以自动接受，也可以手动。
- **两个 stack 一起做**。
- **不做**：评价和收入（P10）；车主和客人聊天；车主身份验证；照片上传；地图搜索。

## 2. 最容易做错的地方

**`PENDING`：订单在等车主点头，这段时间车算谁的？** 就像餐厅说"我问一下有没有位子"：问的时候，那张桌子不能给别人。

- **Must hold**：`PENDING` 期间 hold 已经占住。车主点"接受"时，车一定还在。
- **错的做法**：等车主接受了再占车。接受时可能已被别人订走，客人白等。
- **三件事会同时发生**：车主接受、车主拒绝、超时任务。只能有一个赢。

```text
             accept (before expires_at)
 PENDING ------------------------------> CONFIRMED
    |  decline / guest cancels / timeout
    v
 DECLINED | CANCELLED | EXPIRED   --> void payment, release hold
```

- **Fix**：每一步都是一条带条件的 UPDATE：`WHERE status = 'PENDING' AND expires_at > now`。
  - 超时任务的条件反过来：`expires_at <= now`。两边不会同时成立。
  - 所以任务晚跑一分钟，也不会让过期的请求被接受。
- **崩在中间**：状态已改、车没放。和取消一样，交给对账任务清。

## 3. Features

### P9-F1 挂车（F8.1）

- **Story**：作为登录的人，我填车的信息、取车地点、日租金，车就挂上了。
- **验收**
  - 挂上后马上能搜到。校验规则和 Admin 加车相同，共用代码。
  - 只能改自己的车；别人的车是 `VEHICLE_NOT_FOUND`，不透露它是谁的。
  - 下架不影响已有订单；有未来订单时不能改取车地点。
  - 没有手机号的人不能挂车：`PROFILE_INCOMPLETE`。

### P9-F2 可租日历（F8.2）

- **Story**：作为车主，我把下周标成不可租。
- **验收**
  - 默认每天可租，车主标出不可租的日子（卡 D2）。
  - 不可租也是 `vehicle_holds` 的一行，和订单抢同一天时只有一个成功。
  - 已有订单的日子标不了，返回冲突的日期。

### P9-F3 混排搜索（F8.3）

- **Story**：作为客户，我在同一个列表里看到公司的车和车主的车，卡片上写明是谁的。
- **验收**
  - 加筛选：全部、公司、车主。不传就是全部。
  - 按级别订（P6）只分公司的车，永远不分车主的车。
  - Admin 的级别定价不影响车主的车。
  - 公开的只有车主的显示名；邮箱和电话不公开。

### P9-F4 接受和拒绝（F8.4）

- **Stories**
  - 作为车主，我选"自动接受"或"手动接受"。
  - 作为客人，我看到"等车主确认，最晚到几点"。
- **验收**
  - 自动：和公司的车一样，直接 `CONFIRMED`。
  - 手动：`PENDING`，占住车，预授权；接受后 `CONFIRMED`。
  - 拒绝、超时、客人取消：车一分钟内能被别人订，预授权释放。
  - 并发：接受和取消同时来 50 次，每次恰好一个赢。
  - 不能订自己的车：`OWN_VEHICLE`。

### P9-F5 车主交车和收车

- **Story**：作为车主，我自己记里程和油量，完成交接。
- **验收**：车主只能操作自己车的订单；规则和柜台相同。Staff 操作不了车主的车（卡 D5）。

### P9-F6 页面

- **验收**：Playwright 用两个账号走一遍：A 挂车 → B 搜到并请求 → A 接受 → A 交车 → A 收车。

## 4. 数据模型和 API 的改动

> 只加，不改已有字段。按推荐选项写。

| 位置 | 改动 |
|---|---|
| `fleet.vehicles` | `owner_id`（空 = 公司）、`instant_book`（默认真） |
| `fleet.locations` | `owner_id`（空 = 公司门店）；车主的取车地点也是一行，`locations` 查询不返回它 |
| `fleet.vehicle_holds` | `kind` 加一个值 `OWNER_BLOCK` |
| `booking.reservations` | `owner_id`（下单时存下来）、`expires_at` |
| `fleet.graphqls` | `Vehicle.ownerType`、`Vehicle.owner`；`vehicles(ownerType)`；`listMyVehicle`、`updateMyVehicle`、`retireMyVehicle`、`blockDates`、`unblockDates`、`myVehicles` |
| `booking.graphqls` | 状态加 `PENDING`、`DECLINED`、`EXPIRED`；`hostReservations`、`acceptReservation`、`declineReservation` |
| `user.graphqls` | `User.displayName`：公开，只有名字的第一个词 |
| `fleet.proto` | `GetVehicleResponse` 加 `owner_id`、`instant_book` |

- **没有 `HOST` 角色**：是不是车主，看车是不是他的，不看 token。谁都能挂车，所以角色没有意义。
- **`Vehicle.location` 保持非空**：所以车主的取车地点也存成一个 location。

## 5. 决策卡

| 卡 | 问题 | 选项（成本） | 推荐 |
|---|---|---|---|
| D1 取车地点 | 车主的车在哪 | A：车主填城市和地址；下单确认后客人才看到详细地址。B：只能从现有门店里选（最省事） | **A**。B 不像 Turo |
| D2 日历 | 默认开还是关 | A：默认可租，车主标不可租（复用停用的代码）。B：默认不可租，车主标可租 | **A** |
| D3 等多久 | `PENDING` 的期限 | A：24 小时，或取车前 1 小时，取早的；离取车不到 2 小时不能请求手动接受的车。B：固定 8 小时 | **A** |
| D4 预授权的时间 | 什么时候刷卡 | A：请求时就预授权。B：接受时才授权；可能接受了却刷卡失败 | **A** |
| D5 Staff 能不能碰车主的车 | 权限 | A：不能，只有车主。B：能，当客服用 | **A**。Admin 可以下架违规的车 |
| D6 新车要不要审核 | 挂上就公开吗 | A：马上公开，Admin 能下架。B：Admin 审核后才公开 | **A**。没有真实用户，审核是空转 |
| D7 车主取消已确认的订单 | 允许吗 | A：允许到取车前，预授权全额释放，记下是车主取消的。B：不允许 | **A**。车真的会坏 |
| D8 选项和异地还车 | 车主的车有没有 | A：都没有，只有租金和税。B：车主自己定选项价格 | **A** |

## 6. 顺序和规模

```text
F0 contract + locked tests
 |
 +--> F1 listing --+--> F2 calendar --+
                   +--> F3 search ----+--> F6 UI --> exit
                   +--> F4 pending --> F5 hand-over --+
```

- 估计 20 到 24 个 task，没有测量过。F4 最难，先做它的 probe。

## 7. 阶段出口

- `verify.py phase P9` 在两个 stack 上都过；之前的锁定测试不改。
- `parity.py` 加 P9 的步骤，零差异。
- 新 probe：接受、拒绝、取消、超时同时来，恰好一个赢；结束后没有孤儿 hold 和孤儿预授权。
- 权限矩阵测试：每个 mutation × 车主、客人、别人、Staff、没登录。

## 8. 风险

| 风险 | 等级 | 怎么办 |
|---|---|---|
| 越权：改 id 就能动别人的车 | 🔴 | 归属检查写进 SQL 的 `WHERE owner_id = :me`，不先查再判断；权限矩阵测试 |
| 个人信息泄露（地址、电话） | 🔴 | 详细地址只在 `CONFIRMED` 之后、只给这张订单的客人 |
| 车主的车混进已有测试的结果 | 🟡 | 测试自己挂的车在结束时下架；种子数据不加车主的车 |
| 车主长期不回，占着车 | 🟡 | 超时加上"最近接受率"可以后做；先靠 D3 |

## 9. Where This Fits

- **在全局里**：从 Hertz 变成 Hertz + Turo。A1（订具体的车）这个早期决定在这里回本。
- **值得的时间**：批卡 10 分钟，重点 D1、D3、D4。
- **我应该能说出**："等待确认的时候车就要占住，不然车主接受的是一辆已经没了的车。"
- **还有**："接受和超时抢同一行，条件互斥，所以不需要分布式锁。"

## 10. References

- [P6 Plan](P6%20Plan.md)：停用复用 hold、改日期的三步
- [P7 Plan](P7%20Plan.md)：预授权和释放
- [OWASP: Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/)
