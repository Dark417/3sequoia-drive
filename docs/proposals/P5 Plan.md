# P5 Plan（提案）：柜台

> 状态：**已批准**（2026-12-14，用户在 Jarvis `261214-1601-seq-p5-plan` 确认：按提案；D1 A、D2 A、D3 A、D4 C、D5 A、D6 A、D7 A）。任务在 `docs/Tasks.md` 第 7 节和 `tasks.json`。P5 的代码在 PR #2 合并后从 `main` 开新 lane 写。
> 原状态：提案（2026-12-14，Claude Code 云端会话写）。
> 来源：`docs/Roadmap.md` 的 P5、`docs/Requirements.md` 的 F3.4、F3.5、F5.1 到 F5.5、`docs/Design Doc.md` 第 3 节的状态机。

## Index

- [1. 目标和范围](#1-目标和范围)
- [2. Features](#2-features)
- [3. 数据模型和 API 的改动](#3-数据模型和-api-的改动)
- [4. 决策卡](#4-决策卡)
- [5. 阶段出口](#5-阶段出口)
- [6. Where This Fits](#6-where-this-fits)

---

## 1. 目标和范围

- **一句话**：一个订单能从预订走到还车结束；柜台员工（Staff）能找订单、交车、收车；晚还加收；没来取车的订单自动标 `NO_SHOW` 并放出车。
- **两个 stack 一起做**（Roadmap P4 之后的规矩）：每个 task 的检查都跑 `python scripts/verify.py` 和 `STACK=java python scripts/verify.py`；`scripts/probes/parity.py` 加上 P5 的步骤，零差异。
- **不做**：Admin 页面（P6）、付款（P7）、改订单日期（P6）、按车型级别订（P6）。

## 2. Features

### P5-F1 角色和个人资料（F3.4、F3.5）

- **Stories**
  - 作为客户，我填姓名、电话、驾照号和到期日；驾照过期时我订不了车，看到原因。
  - 作为 Staff，我进得了柜台页面；普通客户进不去，也调不了柜台的 mutation。
- **验收**
  - `updateProfile` 存下四个字段；`me` 返回它们。
  - 驾照到期日早于取车日：`createReservation` 返回 `LICENSE_EXPIRED`，不占车（fleet 没有 hold）。
  - Customer 的 token 调 Staff 的 mutation：`FORBIDDEN`；没登录：`UNAUTHENTICATED`。
  - token 里带 `role`；改了角色要重新登录才生效（见卡 D2）。

### P5-F2 找订单（F5.1）

- **Story**：作为 Staff，我按确认号或客户邮箱找到订单，看到车、门店、客户和状态。
- **验收**：`staffReservations(confirmationCode | email)` 两种都能找；邮箱不区分大小写；别的门店的订单也能看到（见卡 D3）；Customer 调用是 `FORBIDDEN`。

### P5-F3 交车和收车（F5.2、F5.3）

- **Stories**
  - 交车：我记下里程和油量，订单从 `CONFIRMED` 变 `ACTIVE`。
  - 收车：我记下里程和油量，订单从 `ACTIVE` 变 `COMPLETED`，算出最终金额。
- **验收**
  - 合法跳转只有 `CONFIRMED → ACTIVE → COMPLETED`；其余每一种跳转都被拒绝（`INVALID_TRANSITION`），状态不变。
  - 还车里程小于交车里程：`INVALID_READING`。油量是 0 到 8 的整数（八分之几）。
  - 两个 Staff 同时交同一单：只有一个成功（和 P1 的不重复预订同一种写法：条件更新，`WHERE status = 'CONFIRMED'`）。
  - 最终金额 = 下单价 + 晚还费（F4）；不还原价，不多收。

### P5-F4 晚还（F5.4）

- **Story**：作为公司，我对晚还的人按小时加收，晚太久按整天收。
- **验收**：用 `tests/unit` 的表格覆盖：准时、晚 1 分钟、晚 59 分钟、晚 1 小时、晚到封顶小时数、晚到 1 天以上、跨夏令时。数字按卡 D1。

### P5-F5 没来取车（F5.5）

- **Story**：作为公司，过了取车时间一段时间还没来的订单自动标 `NO_SHOW`，车放出来给别人订。
- **验收**
  - 宽限期（卡 D4）过后，订单变 `NO_SHOW`，fleet 的 hold 释放；同一时段这辆车能再订。
  - 宽限期内交车照常。
  - 先改状态再放车（和取消同一个顺序，Design Doc 4.4）；放车失败只留下孤儿 hold，不会重复预订。
  - 由谁触发见卡 D5。

### P5-F6 柜台页面（UI）

- **Story**：作为 Staff，我在一个页面里找单、交车、收车，看到最终金额。
- **验收**：Playwright 走一遍完整流程（订 → 交 → 收）；Customer 打开 `#/staff` 看到"没有权限"；所有新元素有 `data-testid`（清单放进 Tasks）。

## 3. 数据模型和 API 的改动

> 都是加，不改已有字段（interfaces are add-only）。合同先改：`contracts/graphql/*.graphqls` 在 planner 的单独提交里改，再锁验收测试。

| 位置 | 改动 |
|---|---|
| `user.users` | 加 `role`（`CUSTOMER` / `STAFF` / `ADMIN`，默认 `CUSTOMER`）、`full_name`、`phone`、`license_number`、`license_expires_on`（日期） |
| `booking.reservations` | 加 `picked_up_at`、`returned_at`、`odometer_out`、`odometer_in`、`fuel_out`、`fuel_in`、`late_fee_cents`、`final_total_cents`；状态多 `ACTIVE`、`COMPLETED`、`NO_SHOW` |
| `user.graphqls` | `User` 加 `role`、`profile`；`Mutation.updateProfile(input)`；错误码 `FORBIDDEN`、`INVALID_PROFILE` |
| `booking.graphqls` | `ReservationStatus` 加三个值；`Reservation` 加上面的字段；`Mutation.pickUp(confirmationCode, odometer, fuel)`、`returnVehicle(...)`；`Query.staffReservations(confirmationCode, email)`；错误码 `INVALID_TRANSITION`、`INVALID_READING`、`LICENSE_EXPIRED`、`FORBIDDEN` |
| token | claims 加 `role`；两边的 `Tokens` / `auth` 一起改（先等 P4-F4-T6 的决定，避免改两遍） |
| booking 要知道驾照 | booking 在 `createReservation` 时问 user：gRPC `GetCustomer`（新的 proto，user-service 第一次开 gRPC 端口 50052 / 50062）；或者把驾照到期日放进 token（卡 D6） |
| seed | 一个 Staff 账号的创建方式（卡 D7） |

## 4. 决策卡

| 卡 | 问题 | 选项（成本） | 推荐 |
|---|---|---|---|
| D1 晚还 | 怎么收 | A：宽限 29 分钟，之后每小时收日租的 1/6，满 6 小时按一整天（Hertz、Enterprise 的常见做法，便宜）；B：一分钟起按小时收，满 24 小时按天；C：只按整天 | A |
| D2 角色放在哪 | token 里还是每次查 | A：token 带 `role`，改角色要重新登录（零额外调用）；B：每个 Staff 请求问 user-service（实时，多一跳 gRPC） | A（P5 没有在线改角色） |
| D3 门店范围 | Staff 只看自己门店吗 | A：看所有门店（简单，P6 再分）；B：Staff 绑一个门店，只看那里的（要加 `user.location_id`） | A |
| D4 宽限期 | 多久算 no-show | A：取车时间后 24 小时；B：营业结束时；C：可配置，默认 24 小时 | C |
| D5 谁标 no-show | 触发方式 | A：booking-service 里每分钟跑一次的后台任务（两个 stack 各写一个）；B：Staff 手动点；C：读的时候顺便判断（读路径上有写） | A，加一个 Staff 手动按钮兜底 |
| D6 booking 怎么知道驾照 | 跨服务读 | A：gRPC `GetCustomer`（新 proto，user 开 gRPC）；B：放进 token（简单，但驾照更新要重新登录） | A：和 fleet 的模式一致，P6 以后也要用 |
| D7 第一个 Staff | 怎么来 | A：环境变量 `SEED_STAFF_EMAIL` 启动时提升这个账号；B：一个只在 local 能跑的脚本；C：Admin 页面（P6 才有） | A（只在 `local`） |

## 5. 阶段出口

- `python scripts/verify.py phase P5` 和 `STACK=java python scripts/verify.py phase P5` 都过；`tests/acceptance/P5/` 先锁再写代码。
- `scripts/probes/parity.py` 加 P5 步骤后零差异。
- 新 probe：并发交车（两个 Staff 同时交一单，只有一个成功）。
- 试用：`READY` 写清怎么用 Staff 账号走一遍。

## 6. Where This Fits

- **在全局里**：P5 是租车行业务的第一块"员工侧"；P6 车队、P7 价格都建在这个状态机和角色上。
- **值得的时间**：批卡 10 分钟；P5 本身按 P1 的规模，约 6 个 feature、20 个 task。
- **我应该能说出**："订单状态只能沿着 `CONFIRMED → ACTIVE → COMPLETED` 走，每一步是一条带旧状态条件的 UPDATE，所以并发只有一个赢。"
