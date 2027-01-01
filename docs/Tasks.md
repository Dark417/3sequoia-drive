# Sequoia Drive Tasks：P0 到 P6

> 把 Roadmap 的 P0（找车）和 P1（预订）拆成一个 task 一个 commit 的清单，给 implementer 照着做。
> 和 `.agents/state/tasks.json` 一致。P4 起编号是三级（`P4-F1-T1`）。

## Index

- [0. 通用约定](#0-通用约定)
- [1. 共享的形状](#1-共享的形状)
- [2. P0 找车](#2-p0-找车)
- [3. P1 预订](#3-p1-预订)
  - [3.1 端口和环境变量](#31-端口和环境变量)
  - [3.2 界面的 data-testid（P1 新增）](#32-界面的-data-testidp1-新增)
- [4. P2 账号](#4-p2-账号)
  - [4.1 端口和环境变量（P2 新增）](#41-端口和环境变量p2-新增)
  - [4.2 界面的 data-testid（P2 新增）](#42-界面的-data-testidp2-新增)
- [5. P3 入口](#5-p3-入口)
  - [5.1 端口和环境变量（P3 新增）](#51-端口和环境变量p3-新增)
  - [5.2 api-gateway 自己的响应](#52-api-gateway-自己的响应)
  - [5.3 界面的文字（P3 新增）](#53-界面的文字p3-新增)
- [6. P4 Java](#6-p4-java)
  - [6.1 通用约定（P4）](#61-通用约定p4)
  - [6.2 等你定的事](#62-等你定的事)
- [7. P5 柜台](#7-p5-柜台)
  - [7.1 用户定下的规则（P5 Plan 的决策卡）](#71-用户定下的规则p5-plan-的决策卡)
  - [7.2 通用约定（P5）](#72-通用约定p5)
- [8. P6 车队](#8-p6-车队)
  - [8.1 用户定下的规则（P6 Plan 的决策卡）](#81-用户定下的规则p6-plan-的决策卡)
  - [8.2 通用约定（P6）](#82-通用约定p6)
  - [8.4 等用户定的决策卡](#84-等用户定的决策卡2026-12-15评审-13-第-3-条以及-p7-的一处冲突)
- [9. 给实现者的风险清单](#9-给实现者的风险清单)
- [10. P7 价格和付款](#10-p7-价格和付款)
- [11. P9 车主的车](#11-p9-车主的车)
  - [11.1 界面的 data-testid（P9 新增）](#111-界面的-data-testidp9-新增p9-f0-t1)
- [12. P10 评价和收入](#12-p10-评价和收入)
- [13. P8 前半：Postgres、Redis、镜像](#13-p8-前半postgresredis镜像)
  - [13.1 Postgres 和 Redis 的约定](#131-postgres-和-redis-的约定p8-f0-t1-定锁定测试按它写)

---

## 0. 通用约定

- **每个 task**：一个 commit，commit message 以任务号开头；commit 前 `python scripts/verify.py` 通过。
- **代码规则**：最少的代码解决问题；不加没要求的功能；只用一次的东西不抽象。
- **不许改**：`contracts/**`、`tests/acceptance/**`。觉得它们错了，写进 `notes` 然后停。
- **依赖**：只用 [Design Doc](Design%20Doc.md) 7.2 清单里的。版本写下限（`>=`），不锁死。
- **Python 环境**：仓库根目录的 `.venv`，`pip install -e "2python[dev]"`。脚本里一律用 `sys.executable`，不写死 `python3`。
- **跨平台**：脚本要在 Windows 和 Linux 上都能跑。找 `npm` 用 `shutil.which("npm")`；路径用 `pathlib`。

## 1. 共享的形状

### 1.1 端口（P0 用到的）

| 服务 | `STACK=python` | `STACK=java` |
|---|---|---|
| `fleet-service` HTTP | `9083` | `8083` |
| `ui-web` | `5173` | `5173` |

- P0 没有 gateway：`ui-web` 的 dev server 把 `/graphql` 代理到 `fleet-service`。P1 改成代理到 `graphql-gateway`，P3 改成 `api-gateway`。浏览器里的代码永远只请求相对路径 `/graphql`。

### 1.2 种子数据

- 唯一来源：`contracts/seed/fleet.json`（4 个门店、20 辆车，id 固定）。两套后端都读这一个文件。
- 规则：启动时建表；`locations` 表是空的才导入。`scripts/verify.py` 起服务之前先删掉本地数据库文件，保证每次从种子开始。

### 1.3 界面的 `data-testid`

验收测试只靠这些找元素。文字格式也是契约的一部分。

| testid | 元素 | 文字格式 |
|---|---|---|
| `location-select` | `<select>` | 第一项 `All locations`；其余 `<name> (<code>)`，如 `Plano (PLN)`，按 code 排序 |
| `class-select` | `<select>` | 第一项 `All classes`；其余 `Economy`、`Compact`、`Midsize`、`Fullsize`、`SUV`、`Luxury`、`Minivan`、`Truck` |
| `result-count` | 文字 | `20 vehicles`、`1 vehicle`、`0 vehicles` |
| `vehicle-card` | 每辆车一个 | |
| `vehicle-name` | 卡片内 | `2024 Toyota Camry` |
| `vehicle-class` | 卡片内 | 同 `class-select` 的写法 |
| `vehicle-seats` | 卡片内 | `5 seats` |
| `vehicle-rate` | 卡片内 | 整数美元 `$52/day`；否则两位小数 `$34.50/day` |
| `vehicle-location` | 卡片内 | `DFW Airport (DFW)` |
| `empty-state` | 没有结果时 | `No vehicles match these filters.` |
| `error-state` | 请求失败时 | `Could not load vehicles. Please try again.` |

- 页面的 `<h1>` 是 `Sequoia Drive`。
- 加载中既不显示 `empty-state` 也不显示 `error-state`。

## 2. P0 找车

依赖顺序：P0-1 → P0-2 → P0-3 → P0-4。全部 `tier: normal`。

### P0-1

**检查命令和本地启动脚本，加上只有 `/healthz` 的 `fleet-service`。**

- `2python/pyproject.toml`：项目名 `sequoia-drive-python`，`requires-python >= 3.11`，运行依赖和 `[project.optional-dependencies] dev` 按 Design Doc 7.2；包用 setuptools 自动发现（`fleet_service*`）；pytest 配置 `asyncio_mode = "auto"`。
- `2python/fleet_service/main.py`：FastAPI `app`，`GET /healthz` 返回 `{"status": "ok"}`。
- `2python/tests/unit/test_healthz.py`：用 `httpx.ASGITransport` 测 `/healthz`，不起端口。
- `scripts/dev.py`
  - `start_stack(stack)`：一个 context manager。起这一套的所有服务（P0：`fleet-service`；`ui-web/package.json` 存在才起界面），等每个都能访问（`/healthz` 返回 200；界面返回 200），退出时全部停掉。
  - 某个端口已经有东西在响应：直接用它，不重复起，退出时也不停它。
  - 起服务：`[sys.executable, "-m", "uvicorn", "fleet_service.main:app", "--port", "9083"]`，`cwd=2python`。界面：`npm run dev -- --port 5173 --strictPort`，`cwd=ui-web`，环境变量 `GRAPHQL_TARGET=http://localhost:9083`。
  - 30 秒内没起来：打印那个服务的输出，退出码非 0。
  - 直接运行 `python scripts/dev.py`：起全套，打印每个服务的 URL 和一行 `ready`，等 Ctrl+C。
  - `STACK=java` 现在直接报错"1java is not implemented yet (P4)"。
- `scripts/verify.py`
  - `logic`：`pytest 2python/tests/unit -q`；`ui-web/package.json` 存在则再跑 `npm run typecheck` 和 `npm test`（都在 `ui-web` 里）。
  - 不带参数：`logic`，然后删掉 `2python/.data/`，`start_stack`，跑 `pytest tests/e2e -q`（目录里没有 `test_*.py` 就跳过）和 `npx playwright test tests/e2e --pass-with-no-tests`（`ui-web/package.json` 存在才跑）。
  - `phase P<n>`：上面的全部，再对 `P0` 到 `P<n>` 每个目录跑 `pytest tests/acceptance/P<k> -q` 和 `npx playwright test tests/acceptance/P<k>`。
  - `--api-only`：跳过所有 Playwright 步骤（界面还没做出来时用）。
  - 每一步打印 `== <步骤名>`；第一个失败就停，退出码非 0；全部通过打印 `VERIFY OK`。
  - pytest 退出码 5（没有收集到测试）当作通过。
- `tests/e2e/test_smoke.py`：`fleet-service` 的 `/healthz` 返回 200（端口按 `STACK` 选，写法照 `tests/acceptance/conftest.py`）。
- **Check**：`python scripts/verify.py --api-only`。

### P0-2

**`fleet-service` 的数据层：表、连接、种子。**

- `2python/fleet_service/models.py`：SQLAlchemy 2.0 declarative。`Location(id, code unique, name, city, state)`、`Vehicle(id, make, model, year, vehicle_class, seats, transmission, daily_rate_cents, location_id FK)`，`Vehicle.location` 关系。`vehicle_class` 和 `transmission` 存字符串（枚举的名字）。
- `2python/fleet_service/db.py`：async engine 和 session factory。URL 取环境变量 `FLEET_DB_URL`，默认 `sqlite+aiosqlite:///<2python>/.data/fleet.db`（目录不存在就建）。`init_db()`：建表，然后在 `locations` 为空时导入种子。
- `2python/fleet_service/seed.py`：读 `contracts/seed/fleet.json`，按文件里的 id 插入。路径从本文件位置算，不依赖当前目录。
- `main.py`：用 FastAPI 的 lifespan 在启动时调 `init_db()`。
- 单元测试（内存 SQLite）：导入后 4 个门店、20 辆车；再调一次 `init_db()` 数量不变；每辆车的 `location` 能取到。
- **Check**：`python scripts/verify.py --api-only`。

### P0-3

**`fleet-service` 的 GraphQL：和 `contracts/graphql/fleet.graphqls` 逐字段一致的 Federation v2 subgraph。**

- `2python/fleet_service/schema.py`：Strawberry Federation。
  - `Location` 和 `Vehicle` 都带 `@key(fields: "id")` 和 `resolve_reference`。
  - `VehicleClass`、`Transmission` 枚举。
  - `Query.locations`（按 `code` 排序）、`Query.vehicles(locationId, vehicleClass)`（按 `id` 排序，两个筛选是 AND）、`Query.vehicle(id)`。
  - `id` 不是数字、或者找不到：`vehicle` 返回 `null`，`vehicles(locationId: ...)` 返回空列表。不抛错。
  - 筛选在 SQL 里做，不是取出全部再在 Python 里过滤。
  - `Vehicle.location` 不许 N+1：查车时一起把门店取出来。
- `main.py`：把 GraphQL 挂在 `/graphql`（只接受 POST 即可）。
- 单元测试：直接执行 schema（不起端口），覆盖三个 query、两个筛选和它们的组合、未知 id。
- `tests/e2e/test_smoke.py` 加一条：`{ locations { code } }` 返回 4 个。
- **Check**：`python scripts/verify.py phase P0 --api-only`（`tests/acceptance/P0/test_fleet_api.py` 全过）。

### P0-4

**`ui-web`：找车页面。**

- Vite + React + TypeScript，放在 `ui-web/`。`package.json` 的 scripts：`dev`、`build`、`typecheck`（`tsc --noEmit`）、`test`（`vitest run`）。
- `vite.config.ts`：把 `/graphql` 代理到环境变量 `GRAPHQL_TARGET`（默认 `http://localhost:9083`）。
- `src/graphql.ts`：一个 `gql<T>(query, variables)`，用 `fetch` POST 到 `/graphql`；HTTP 不是 2xx 或响应里有 `errors` 就抛错。不引入 GraphQL client 库。
- `src/format.ts`：`formatRate(cents)`、`formatClass(vehicleClass)`、`formatLocation(location)`、`formatCount(n)`，规则见 1.3。配 `src/format.test.ts`。
- `src/BrowsePage.tsx`：
  - 进页面取 `locations` 和 `vehicles`。
  - 两个筛选改变时，带着 `locationId` 和 `vehicleClass` 重新请求 `vehicles`（筛选在服务端做）。
  - 快速连续切换筛选时，只显示最后一次请求的结果。
  - 三种状态：加载中、`error-state`、列表（空时 `empty-state`）。
  - 卡片：照片位（一个带车型级别首字母的色块即可，不用真图）、1.3 里的各字段。
- 样式：手写 CSS，一个文件；卡片网格，窄屏变单列。不引入 UI 库。
- 更新 `ui-web/README.md`：怎么跑、`GRAPHQL_TARGET` 怎么选后端（代替原来的 `VITE_GRAPHQL_URL` 表）。
- `tests/e2e/smoke.spec.ts`：打开首页，至少看到一张 `vehicle-card`。
- **Check**：`python scripts/verify.py phase P0`（`browse.acceptance.spec.ts` 也全过）。

## 3. P1 预订

设计在 [Design Doc](Design%20Doc.md) 第 4 节，先读它。依赖顺序：P1-1 → P1-2 → P1-3 → P1-4 → P1-5 → P1-6；P1-7 在 P1-4 之后任何时候。P1-8、P1-9 是 2026-12-10 试用之后加的修复任务。P1-10、P1-11 是同一天阶段评审第 1 轮之后加的。P1-12、P1-13 是评审第 2 轮通过之后，把留下的 S3 修掉。

### 3.1 端口和环境变量

| 服务 | `STACK=python` | `STACK=java` | 环境变量 |
|---|---|---|---|
| `graphql-gateway` | `9081` | `8081` | |
| `fleet-service` | HTTP `9083`、gRPC `50063` | `8083`、`50053` | `FLEET_DB_URL`、`FLEET_GRPC_PORT` |
| `booking-service` | HTTP `9084` | `8084` | `BOOKING_DB_URL`、`FLEET_GRPC_TARGET`（默认 `localhost:50063`） |
| `ui-web` | `5173` | `5173` | `GRAPHQL_TARGET`（P1-4 起默认 `http://localhost:9081`） |

- 每个服务都用 `--host localhost` 起（同时听 `127.0.0.1` 和 `::1`）。原因见 `scripts/dev.py` 里的注释。
- `scripts/verify.py` 起服务前删掉 `2python/.data/`，所以 `fleet.db` 和 `booking.db` 每次都从空的开始。

### 3.2 界面的 `data-testid`（P1 新增）

P0 的那一张表（1.3）继续有效。页面用 hash 路由，不引入路由库：`#/` 找车，`#/vehicles/<id>?pickupAt=<ISO>&returnAt=<ISO>` 详情，`#/trips` 我的行程。

| testid | 在哪 | 元素和文字 |
|---|---|---|
| `nav-browse`、`nav-trips` | 每一页的页头 | 链接，文字 `Browse`、`My trips` |
| `pickup-input`、`return-input` | 找车页 | `<input type="datetime-local">`，按浏览器时区理解，发给后端时转成 UTC |
| `search-dates` | 找车页，两个时间都填了且合法时 | `3 days`、`1 day`（和报价同一个算法：不足一天按一天） |
| `date-hint` | 找车页，只填了一个时间时 | `Choose both pickup and return times to see availability.`；列表照常显示 |
| `date-error` | 找车页，还车不晚于取车时 | `Return must be after pickup.`；此时不请求后端，不显示任何 `vehicle-card`，也不显示 `error-state` |
| `vehicle-card` | 找车页 | 整张卡片可以点，进这辆车的详情页，带上当前的两个时间（没填就不带） |
| `detail-name` | 详情页 | `2024 Chevrolet Tahoe` |
| `detail-location` | 详情页 | `DFW Airport (DFW)` |
| `detail-specs` | 详情页 | 车型、座位、变速箱：`SUV · 8 seats · Automatic` |
| `detail-address` | 详情页 | 门店所在城市和州：`Dallas, TX` |
| `detail-dates` | 详情页，URL 里有时间时（下单前） | 取车和还车时间，浏览器时区，如 `Jun 10, 2042, 9:00 AM to Jun 13, 2042, 9:00 AM`；不含 `UTC` 或 `Z` |
| `quote-days` | 详情页，有时间时 | `3 days`、`1 day` |
| `quote-subtotal`、`quote-tax`、`quote-total` | 详情页，有时间时 | 永远两位小数：`$345.00` |
| `quote-hint` | 详情页，URL 里没有时间时 | `Choose pickup and return times to see the price.`；此时没有 `reserve-button` |
| `reserve-button` | 详情页，报价取到之后 | 按钮 `Reserve` |
| `reserve-error` | 详情页，下单失败时 | `VEHICLE_UNAVAILABLE`：`This vehicle was just booked for these dates.`；其他：`Could not complete the reservation. Please try again.`。留在详情页 |
| `confirmation-code`、`confirmation-status`、`confirmation-total` | 下单成功后（同一页换成确认内容即可） | `SQ-7K3M9P`、`Confirmed`、`$373.46` |
| `confirmation-dates` | 下单成功后 | 同 `detail-dates` 的格式 |
| `trip-row` | 行程页，每个订单一行，新的在前 | |
| `trip-code`、`trip-vehicle`、`trip-dates`、`trip-status`、`trip-total` | 行内 | 确认号；`2024 Chevrolet Tahoe`；取车和还车时间（格式自定）；`Confirmed` 或 `Cancelled`；`$373.46` |
| `trip-location` | 行程页，行内 | 门店，和 `vehicle-location` 同格式：`DFW Airport (DFW)` |
| `app-error` | 任何页面渲染时抛错 | 页头和导航还在，正文显示 `Something went wrong. Please go back and try again.` |
| `cancel-button` | 行内，只在 `Confirmed` 时有 | 按钮 `Cancel`；点了之后这一行变成 `Cancelled`，按钮消失 |
| `trips-empty` | 行程页，没有订单时 | `You have no trips yet.` |

### P1-1

**`fleet-service`：`DateTime` scalar、hold 表和原子占车、按时间查可用。**（`tier: hard`）

- `contracts/graphql/fleet.graphqls` 已经改好：多了 `scalar DateTime`，`vehicles` 多了 `pickupAt`、`returnAt` 两个参数。
- `DateTime` scalar：规则见 Design Doc 4.5。放在 `2python/sequoia_common/scalars.py`（新包，`booking_service` 在 P1-3 也用它；记得加进 `pyproject.toml` 的包发现）。
  - 解析和格式化各是一个纯函数，配单元测试：`Z`、`+05:00`、带小数秒的输入；不带时区的被拒绝；输出到秒、带 `Z`。
- `models.py`：`VehicleHold(id, vehicle_id FK, start_at, end_at, reservation_id unique)`。时间按 UTC 存。
- `holds.py`
  - `create_hold(session_factory, vehicle_id, start_at, end_at, reservation_id)`：按 Design Doc 4.3。SQLite 上这个事务必须以 `BEGIN IMMEDIATE` 开始。车不存在、有重叠，各抛一个自己的异常类型。同一个 `reservation_id` 且参数相同：直接返回。
  - `release_hold(session_factory, reservation_id)`：删掉；没有也算成功。
  - SQLite 的 busy timeout 至少 5 秒（默认值就是，别改小）。
- `schema.py`：`vehicles` 接受两个时间参数。两个都给：用 `NOT EXISTS` 在 SQL 里排除有重叠 hold 的车。只给一个，或 `returnAt <= pickupAt`：GraphQL error，`extensions.code` 是 `INVALID_DATES`。
- 单元测试
  - 重叠判定的边界：完全相同、部分重叠、包含、首尾相接（不算重叠）、不同的车互不影响。
  - **并发**：两个独立的 engine 指向同一个临时文件库（模拟两个副本），各自同时发起 10 个重叠的 `create_hold`，恰好 1 个成功。
  - 幂等：同一个 `reservation_id` 调两次，表里只有一条。
  - `release_hold` 之后同一段时间能再占。
- **Check**：`python scripts/verify.py phase P0 --api-only`（P0 的 contract 对照测试现在会检查新参数）。

### P1-2

**gRPC：代码生成，`fleet-service` 的 gRPC server。**

- `contracts/proto/fleet/v1/fleet.proto` 已经写好。
- `scripts/gen_proto.py`：用 `grpc_tools.protoc` 把 `contracts/proto/**/*.proto` 生成到 `2python/sequoia_proto/`，导入路径是 `sequoia_proto.fleet.v1.fleet_pb2` 和 `fleet_pb2_grpc`。
  - 生成的代码不进 git（加进 `.gitignore`）。`scripts/verify.py` 和 `scripts/dev.py` 在最前面调用它；`pyproject.toml` 的包发现包含 `sequoia_proto*`。
  - 生成的 `_pb2_grpc.py` 里的 import 路径不对的话，在脚本里改写那一行，不要手改生成物。
- `fleet_service/grpc_server.py`：`grpc.aio` 实现三个 RPC，调 `holds.py`。状态码按 proto 文件头的注释。时间字符串用 P1-1 的解析函数。
- `main.py`：lifespan 里起 gRPC server（端口 `FLEET_GRPC_PORT`，默认 `50063`，听 `localhost`），退出时停。
- `scripts/dev.py`：`fleet-service` 多一个环境变量即可，不多起进程。
- 单元测试：进程内起 gRPC server（端口 0），用真的 client 调：`GetVehicle` 存在和不存在；`CreateHold` 成功、重叠得 `ALREADY_EXISTS`、车不存在得 `NOT_FOUND`、时间不合法得 `INVALID_ARGUMENT`；`ReleaseHold` 两次都 OK。
- **Check**：`python scripts/verify.py phase P0 --api-only`。

### P1-3

**`booking-service`：报价、订单、Federation subgraph、调 `fleet` 的 gRPC client。**（`tier: hard`）

- 包 `2python/booking_service/`，结构照 `fleet_service`。库 `BOOKING_DB_URL`，默认 `2python/.data/booking.db`。
- `pricing.py`：`quote(daily_rate_cents, pickup_at, return_at)` 和 `validate_times(pickup_at, return_at, now)`，纯函数，公式和顺序见 Design Doc 4.5。单元测试覆盖：1 秒、正好 24 小时、24 小时加 1 秒、正好 30 天、30 天加 1 秒、半分钱进位、三种时间错误的先后。
- `models.py`：`Reservation`，字段见 Design Doc 第 3 节。`confirmation_code` 唯一；`customer_id` 一律 `"demo"`。
- `fleet_client.py`：包一层 gRPC stub，把状态码翻译成自己的异常。channel 在 lifespan 里建一次，放进 `app.state`。
- `schema.py`：和 `contracts/graphql/booking.graphqls` 逐字段一致。
  - `Vehicle` 是只有 `id` 的 stub（`@key(fields: "id", resolvable: false)`）。
  - `createReservation`：严格按 Design Doc 4.2 的六步和 4.4 的顺序。`cancelReservation`：先改状态并提交，再 `ReleaseHold`。
  - 业务错误：GraphQL error 带 `extensions.code`（Design Doc 4.6）。`fleet` 连不上时不许返回 `VEHICLE_UNAVAILABLE`。
  - clock 从 context 取（`app.state.clock`，默认 `datetime.now(timezone.utc)`）；单元测试换成固定时间。
  - `reservations` 只返回 `customer_id == "demo"` 的，`createdAt` 倒序，再按 `id`。
- `main.py`：`/graphql`（POST）、`/healthz`，没有别的路由。
- `scripts/dev.py`：在 `fleet-service` 之后起 `booking-service`（`9084`，`--host localhost`）。
- 单元测试：schema 直接执行，`fleet` 用进程内的真 gRPC server（复用 P1-2 的测试夹具）或一个假的 client。至少覆盖：下单成功；第 6 步失败时 `ReleaseHold` 被调用；取消后状态和 hold；取车时间已过不能取消（固定 clock）；每个错误码。
- `tests/e2e/`：加一条直接打 `9084` 的冒烟测试（`quote` 能算）。
- **Check**：`python scripts/verify.py phase P0 --api-only`。P1 的验收测试要到 P1-4 有了 gateway 才能跑。

### P1-4

**`graphql-gateway`：Hive Gateway，从 contract 合成 supergraph；界面改连它。**

- 新目录 `graphql-gateway/`：`package.json`（依赖只有 `@graphql-hive/gateway`、`@apollo/composition`、`graphql`）、`compose.mjs`、`gateway.config.ts`、`README.md`。
  - `compose.mjs`：读 `contracts/graphql/fleet.graphqls` 和 `booking.graphqls`，用 `composeServices` 合成，写到 `graphql-gateway/supergraph.graphql`（不进 git）。subgraph 的地址从环境变量 `FLEET_URL`、`BOOKING_URL` 取。合成有错就打印并以非 0 退出。
  - `gateway.config.ts`：`supergraph: './supergraph.graphql'`、`healthCheckEndpoint: '/healthz'`、`landingPage: false`、`graphiql: false`。
  - 启动：`npx hive-gateway supergraph --host localhost --port 9081`。
  - 这一套 2026-12-10 在本机验证过能用（Design Doc 4.7）。
- `scripts/dev.py`：`booking-service` 之后先跑 `compose.mjs`，再起 gateway，等 `/healthz`。界面的 `GRAPHQL_TARGET` 改成 gateway 的地址。`ui-web/vite.config.ts` 的默认值也改成 `http://localhost:9081`。
- `README.md` 和 `AGENTS.md` 的 Install 一行加上 `cd graphql-gateway && npm install`；`README.md` 第 2 节的目录加上 `graphql-gateway/`。
- `tests/e2e/`：一条经过 gateway 的冒烟测试：一个 query 同时取 `locations` 和 `reservations`。
- **Check**：`python scripts/verify.py phase P1 --api-only`（`tests/acceptance/P1/test_booking_api.py` 全过，31 条）。

### P1-5

**`ui-web`：找车页选时间，详情页和报价，下单，确认。**

- testid 和文字见 3.2。验收测试 `tests/acceptance/P1/booking.acceptance.spec.ts` 里前 5 条里和行程页无关的部分在这个任务后应该能过；整份文件在 P1-6 后全过。
- `src/graphql.ts`：出错时抛出的 Error 带上 `code`（`errors[0].extensions.code`），界面按 `code` 选文字。
- `src/format.ts`：`formatMoney(cents)`（永远两位小数）、`formatDays(n)`；配测试。把本地时间转成 UTC ISO（到秒、带 `Z`）的函数也放这里并配测试。
- hash 路由：一个小的 `useHashRoute()`，不引入库。`App.tsx` 放页头和三个页面的切换。
- 找车页：两个时间都填且合法才带着它们请求 `vehicles`；`date-error` 时不请求。
- 详情页：`vehicle(id)` 和 `quote(...)` 一次请求取回（gateway 会分给两个 subgraph）。
- **Check**：`python scripts/verify.py phase P0`（P0 的界面测试不能坏；P1 的界面测试到 P1-6 才要求全过）。

### P1-6

**`ui-web`：我的行程，取消。**

- `#/trips`：`reservations { ... vehicle { make model year } }`，一行一个订单；`cancel-button` 调 `cancelReservation`，成功后这一行就地更新。
- 取消失败（`CANNOT_CANCEL` 等）：在这一行显示 `Could not cancel this trip.`，不整页报错。
- **Check**：`python scripts/verify.py phase P1`（界面验收 6 条全过）。

### P1-7

**给 Playtester 的探测脚本。**

- `scripts/probes/invariants.py`：对着 gateway 检查 Design Doc 6.2 的 I1 到 I5（I3：把 `reservations` 里所有 `CONFIRMED` 的按车分组，两两不重叠；I4：每个订单按公式重算；I5：已取消订单的车在它那段时间查得到，除非另有有效订单占着）。违反就打印并以非 0 退出。
- `scripts/probes/double_booking.py --vehicle <id> --n <并发数>`：对同一辆车同一段随机的未来时间并发下单，打印成功和失败各几个，然后跑一遍 `invariants.py`。
- 两个脚本都只走 HTTP，认 `STACK`。不放进 `verify.py`（它们是试用工具，不是测试）。
- `setup/claude/agents/playtester.md` 里加一行告诉它有这两个脚本。
- **Check**：`python scripts/verify.py phase P1`；并且手动跑一次 `double_booking.py --n 20`，把输出贴进 `notes`。

### P1-8

**修试用报告 `reports/playtest/261210-1812/Report.md` 的 F1（S2）、F2、F5、F7：界面的时间显示和找车页的日期校验。**

- **第一步先写会失败的回归测试**，再改代码：`tests/e2e/timezone.spec.ts`，浏览器时区 `America/Chicago`。在找车页填取车 09:00、还车三天后 09:00，进一辆车的详情页，下单，打开我的行程。断言 `detail-dates`、`confirmation-dates`、这个订单的 `trip-dates` 都含有 `9:00 AM`，并且都不含 `UTC` 或 `Z`。
- **F1：时间按浏览器时区显示**（Requirements A6）。
  - `src/format.ts` 加 `formatInstant(iso)`：`Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })`，结果形如 `Jun 10, 2042, 9:00 AM`。`formatRange(pickupIso, returnIso)`：`<取车> to <还车>`。配单元测试（测试里固定时区，或只断言和 `Intl` 同参数的输出一致）。
  - 新 testid：详情页有时间时显示 `detail-dates`；确认内容里显示 `confirmation-dates`；`trip-dates` 改用同一个函数。三处都是 `formatRange` 的输出。
  - 把这两个新 testid 加进本文 3.2 的表（这是允许你改 `docs/Tasks.md` 的唯一一处）。
- **F2**：`trip-dates` 用了 `formatInstant` 之后，带秒的时间也是同一种格式，不再出现 `Z`。
- **F5：找车页的日期校验补全**，和后端的规则一致（Design Doc 4.5）。`date-error` 的文字按这个顺序取第一个命中的；命中时不请求后端、不显示 `vehicle-card`、不显示 `error-state`、不显示 `search-dates`：
  1. 还车不晚于取车：`Return must be after pickup.`（已有，不变）
  2. 取车时间已过：`Pickup must be in the future.`
  3. 超过 30 天：`Rentals can be at most 30 days.`
  - 只填了一个时间：显示新的 `date-hint`，文字 `Choose both pickup and return times to see availability.`，列表照常显示全部车。
  - 校验是一个纯函数（参数里带 `now`），配单元测试。
- **F7**：确认内容里的 "See my trips" 链接用和页头导航一致的样式，不是浏览器默认的蓝色下划线。
- **不修 F6**（确认后刷新详情页又能看到 Reserve）：再点会得到"刚被订走"，数据不会错；记入 `PROGRESS.md` 的已知问题。
- **Check**：`python scripts/verify.py phase P1`。

### P1-9

**修试用报告的 F3、F4：超大的 id 和不合法的 `DateTime` 不许漏出内部报错，也不许报成"连不上"。**

- **第一步先写会失败的回归测试**（`tests/e2e/test_bad_inputs.py`，走 gateway），再改代码：
  - `vehicle(id: "99999999999999999999")` 返回 `null`，没有 `errors`。
  - `vehicles(locationId: "99999999999999999999")` 返回空列表，没有 `errors`。
  - 用这个 id 调 `quote` 和 `createReservation`：`extensions.code` 是 `VEHICLE_NOT_FOUND`。
  - 任何响应的 `message` 里都不出现 `SQLite`、`Traceback`、`not reachable`。
  - 不合法的时间（`"garbage"`、不带时区的 `"2040-05-01T10:00:00"`、`"0000-01-01T00:00:00Z"`）调 `quote`：有 `errors`，`data.quote` 没有值，`message` 里不出现上面三个词，也不是"连不上"那一类。
- **id**：数字串超出 64 位有符号整数范围，一律当作"找不到"。`fleet_service/schema.py` 的 `_to_int` 和 gRPC 的 `GetVehicle` / `CreateHold` 都走同一个解析函数。
- **`DateTime`**：`sequoia_common/scalars.py` 的解析对任何不合法的输入只抛一种干净的错误（文字形如 `Invalid DateTime: expected ISO-8601 with an offset`），不让 `ValueError`、`OverflowError` 原样漏出去。
  - 如果能让这个错误带上 `extensions.code = "INVALID_DATES"` 并且经过 gateway 之后还在，就带上，并在回归测试里断言；如果 graphql-core 在变量解析阶段把 `extensions` 丢掉了，就不强求，在 `notes` 里写明实际看到的响应。
- **`booking` 里"`fleet` 连不上"的判断**：只有 gRPC 的 `UNAVAILABLE` 和 `DEADLINE_EXCEEDED` 才算连不上；`fleet` 返回的其他意外状态码是另一条不带业务 `code` 的错误，文字不说"not reachable"。
- **F4**：详情页对 `VEHICLE_NOT_FOUND` 显示 `Vehicle not found.`，对时间类的错误显示后端 `code` 对应的一句话（`INVALID_DATES`：`Return must be after pickup.`；`PICKUP_IN_PAST`：`Pickup must be in the future.`；`RENTAL_TOO_LONG`：`Rentals can be at most 30 days.`），其余才是通用的那一句。
- **Check**：`python scripts/verify.py phase P1`。

### P1-10

**修评审 `reports/eval/P1.md`（第 1 轮）里界面的问题：两个 S2，四个 S3。**

- Planner 已经把会失败的验收测试写好了（`tests/acceptance/P1/booking.acceptance.spec.ts`：第一条测试里新增的 `detail-address`、`detail-specs`、`trip-location` 断言；新增的 "a detail link with bad dates ..." 四条和 "a link to a vehicle that does not exist says so"）。先跑一遍看它们失败，再改。
- **S2 详情页白屏**：URL 里的时间解析不出来（`garbage`、`nope`）时，渲染里调用 `formatRange` 抛了 `RangeError`，整页消失。
  - 详情页先自己检查 URL 里的两个时间：解析不出来，或不带时区，就直接显示 `detail-error`，文字 `These dates are not valid. Go back and choose them again.`，不请求报价。
  - `formatInstant` 对不合法的输入返回空字符串，不抛错；配单元测试。
  - 后端返回的时间类错误照旧按 `code` 显示（P1-9 的那张表）。
  - 给整个应用加一个 React error boundary：任何页面渲染时抛错，页头和导航还在，正文显示 `Something went wrong. Please go back and try again.`（testid `app-error`）。
- **S2 行程页没有门店**（F4.1）：`reservations` 的 query 多取 `vehicle { location { code name } }`；每行多一个 `trip-location`，文字和 `vehicle-location` 一样的格式：`DFW Airport (DFW)`。
- **S3 详情页参数不全**（F1.5）：多取 `transmission` 和 `location { city state }`。
  - `detail-specs`：`SUV · 8 seats · Automatic`（车型级别用 `formatClass`，变速箱 `Automatic` / `Manual`）。
  - `detail-address`：`Dallas, TX`。
- **S3 已经开始的行程还显示 Cancel**：`pickupAt <= now` 的行不显示 `cancel-button`。判断是一个带 `now` 参数的纯函数，配单元测试。状态文字不变（`ACTIVE` 等状态是 P5 的事）。
- **S3 `tests/e2e/timezone.spec.ts` 偶尔会失败**：它取随机的一天，在 `America/Chicago` 下跨过 11 月第一个周日（冬令时切换）时 3 天会变成 73 小时，`search-dates` 就成了 `4 days`。把测试里的日期固定成 `2042-06-10`（和试用报告一致），并在测试开头用 API 取消这辆车这个时间上已有的订单（或换一辆没被订的车），保证重复跑不冲突。
- 把新的 testid（`detail-specs`、`detail-address`、`trip-location`、`app-error`）加进本文 3.2 的表。
- **Check**：`python scripts/verify.py phase P1`。连跑两遍。

### P1-11

**修评审第 1 轮里后端的 S3。**

- **先写会失败的测试**，再改：
  - `tests/e2e/test_bad_inputs.py` 加：`fleet-service` 的 `/docs`、`/redoc`、`/openapi.json` 都是 404（`booking-service` 同样检查一遍）。
  - 同一个文件加：`createReservation(vehicleId: "007", ...)` 和 `quote(vehicleId: "007", ...)` 返回 `VEHICLE_NOT_FOUND`；`vehicle(id: "007")` 返回 `null`；`"+7"`、`" 7"`、`"7.0"` 同样。
  - `2python/tests/unit/test_scalars.py` 加：下面"`DateTime` 输入"一条列出的接受和拒绝的例子。
- **`fleet-service` 关掉 FastAPI 自带的文档路由**：`docs_url=None, redoc_url=None, openapi_url=None`，和 `booking-service` 一样。
- **id 必须是规范写法**：`sequoia_common/ids.py` 的 `parse_id` 只接受 `0` 或不以 `0` 开头的纯数字串（正则 `0|[1-9][0-9]*`），并且不超过 64 位有符号整数。其余一律当作找不到。
- **`DateTime` 输入收紧成 RFC 3339**，为了 P4 时 Java 能做到逐字节一致的行为。只接受这一种形状（正则）：`^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$`。
  - 接受：`2040-05-01T10:00:00Z`、`2040-05-01T10:00:00.123Z`、`2040-05-01T10:00:00+05:30`、`2040-05-01T05:00:00-05:00`。
  - 拒绝：小写 `z` 或 `t`、空格代替 `T`、没有秒（`2040-05-01T10:00Z`）、周日期（`2040-W18-2T10:00:00Z`）、没有时区、`+0530`（没有冒号）、不存在的日期（`2040-02-30T10:00:00Z`）、年份 `0000`。
  - 小数秒截断到秒（已有的行为，保持）。
  - 界面发出的时间已经是 `YYYY-MM-DDTHH:MM:SSZ`，不受影响；验收测试用到的 `isoformat()` 输出（`2040-05-01T10:00:00-05:00`）也在接受范围内。
- **gateway 的 `/readiness`**：Hive Gateway 自带，不关。这是 Planner 的决定，已经写进 Design Doc 4.7，你不用处理。
- **Check**：`python scripts/verify.py phase P1`。

### P1-12

**修评审第 2 轮和试用第 2 轮留下的界面 S3（N1、N2、N3）。每条先写会失败的测试，再改。**

- **N1 手改 URL 里的日期，提示文不对题**：`#/vehicles/1?pickupAt=2071-02-30T10:00:00Z&returnAt=...` 这类界面自己查不出、后端拒绝的时间，现在显示 `Return must be after pickup.`。
  - 规则：详情页先在本地比较两个时间的先后（已有的 `validateDates`）。本地判断顺序没问题、后端仍返回 `INVALID_DATES` 时，显示 `These dates are not valid. Go back and choose them again.`。
  - `isInstant` 加严：小数秒超过 9 位、年份 `0000` 直接判不合法。配单元测试（10 位小数、`02-30`、年份 `0000`）。`02-30` 浏览器自己认不出来，走上面那条后端的路。
  - 测试：`tests/e2e/` 里加一条浏览器测试，打开 `02-30` 的链接，断言 `detail-error` 的文字。
- **N2 行程页开着时取车时间过了，Cancel 还在**：点了只显示 `Could not cancel this trip.`。
  - 取消返回 `CANNOT_CANCEL` 时：这一行显示 `This trip has already started and can no longer be cancelled.`，并且 `cancel-button` 消失（不用等刷新）。其他失败照旧显示 `Could not cancel this trip.`。
  - 测试：`tests/e2e/` 里加一条浏览器测试，用 Playwright 的 `page.clock`（或拦截 `/graphql` 的取消请求返回 `CANNOT_CANCEL`）复现，断言文字和按钮消失。
- **N3 取车时间过了点 Reserve，提示"请重试"**：`createReservation` 返回的 `PICKUP_IN_PAST`、`RENTAL_TOO_LONG`、`INVALID_DATES` 用和报价同一张表的固定文字（`Pickup must be in the future.` 等），不要显示 `Please try again`。`VEHICLE_UNAVAILABLE` 的文字保持现状。
  - 测试：单元测试覆盖"错误码到文字"的函数；浏览器测试拦截 `createReservation` 返回 `PICKUP_IN_PAST`，断言文字。
- 不改 `contracts/**` 和 `tests/acceptance/**`。新测试结束前清掉自己建的订单，或用拦截不落库。
- **Check**：`python scripts/verify.py phase P1`。

### P1-13

**修评审第 2 轮留下的后端和测试 S3。每条先写会失败的测试，再改。**

- **`DateTime` 的时区偏移范围**：Planner 已经在两个 contract 里写明"偏移在 -18:00 到 +18:00 之间（含）"。这是 Java `ZoneOffset` 的范围，P4 时两套后端才能一致。
  - `sequoia_common/scalars.py` 的 `parse_datetime`：偏移的绝对值超过 18:00（如 `+18:01`、`-23:59`），或分钟大于 59，一律拒绝，错误码 `INVALID_DATES`。`+18:00`、`-18:00`、`+14:00`、`-00:00` 接受。
  - 测试：`2python/tests/unit/test_scalars.py` 和 `tests/e2e/test_bad_inputs.py` 加 `+18:01`、`+23:59`、`-18:01`（拒绝）和 `+18:00`、`-18:00`（接受）。
- **`DateTime` 的说明文字和 contract 不一致**：服务端 schema 里 `DateTime` 的 description 改成和 contract 逐字相同（从 `contracts/graphql/fleet.graphqls` 抄，两个 subgraph 用同一份）。
  - 测试：`tests/e2e/` 里加一条，introspection 取 `DateTime` 的 description，和 contract 文件里的那段比较（去掉首尾空白后相等）。`fleet` 和 `booking` 都查。
- **错误文字过时**：`Invalid DateTime: expected ISO-8601 with an offset` 改成 `Invalid DateTime: expected RFC 3339 with an offset`。改掉引用旧文字的测试断言。错误码不变。
- **`tests/e2e/timezone.spec.ts` 会取消不是它建的订单**：现在它取消所有取车在 2042-06-10 到 06-19 的 `CONFIRMED` 订单。改成只处理它要订的那一辆车：只取消这辆车上和它的时间段重叠的订单；测试结束时取消它自己建的订单。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P1`。连跑两遍。

## 4. P2 账号

设计在 [Design Doc](Design%20Doc.md) 4.8，先读它。Contract：`contracts/graphql/user.graphqls`（新）、`contracts/graphql/booking.graphqls`（P2-5 开工前 Planner 会加 `Reservation.customer` 和 `UNAUTHENTICATED`）。验收测试：`tests/acceptance/P2/`（56 条 API，10 条浏览器；试用第 1 轮之后加过一批）。

顺序：P2-1 → P2-2 → P2-3 → P2-4 → P2-5 → P2-6。P2-7、P2-8 是 2026-12-10 试用第 1 轮之后加的修复任务。P2-9、P2-10 是评审通过之后，把留下的 S3 修掉。这个顺序是故意的：先让所有调用方都带上 token（界面、测试），最后才让 `booking-service` 强制要求登录，中间每一步 P0 和 P1 的验收测试都保持通过。

依赖（2026-12-10 你批准）：`argon2-cffi`、`PyJWT`。

### 4.1 端口和环境变量（P2 新增）

| 服务 | `STACK=python` | `STACK=java` | 环境变量 |
|---|---|---|---|
| `user-service` | HTTP `9082` | `8082` | `USER_DB_URL`、`JWT_SECRET` |
| `booking-service` | 不变 | 不变 | 多一个 `JWT_SECRET` |
| `graphql-gateway` | 不变 | 不变 | 多一个 `USER_URL` |

- `JWT_SECRET`：至少 32 个字符；`user-service` 和 `booking-service` 没有它就拒绝启动，错误信息说清楚缺什么。
- `scripts/dev.py`：环境里有 `JWT_SECRET` 就用，没有就 `secrets.token_hex(32)` 生成一个，传给这两个服务。不把它打印出来，不写进任何文件。

### 4.2 界面的 `data-testid`（P2 新增）

token 存在 `localStorage` 的 key `sequoia.token`（验收测试直接写这个 key 来登录）。两个表单都加 `noValidate`，校验以后端返回的 code 为准。

| testid | 在哪 | 元素和文字 |
|---|---|---|
| `nav-login` | 页头，没登录时 | 链接 `Log in`，去 `#/login` |
| `nav-user` | 页头，登录后 | 当前用户的邮箱；token 还没确认是谁时不显示，`me` 因网络错误失败时显示 `Signed in` |
| `nav-logout` | 页头，登录后 | 按钮 `Log out`；点了之后清掉 token，回到找车页 |
| `login-email`、`login-password`、`login-submit` | `#/login` | 输入框和按钮 `Log in` |
| `login-error` | `#/login`，登录失败时 | `INVALID_CREDENTIALS`：`Email or password is incorrect.`；其他：`Could not log in. Please try again.` |
| `link-register` | `#/login` | 链接 `Create an account`，去 `#/register`（带着同一个 `next`） |
| `register-email`、`register-password`、`register-submit` | `#/register` | 输入框和按钮 `Create account` |
| `register-error` | `#/register`，注册失败时 | `INVALID_EMAIL`：`Enter a valid email address.`；`WEAK_PASSWORD`：`Password must be 8 to 128 characters.`；`EMAIL_TAKEN`：`This email is already registered.`；其他：`Could not create the account. Please try again.` |
| `link-login` | `#/register` | 链接 `Log in`，去 `#/login`（带着同一个 `next`） |

- 登录或注册成功：有 `next` 就去 `next`，没有就去找车页。
- 没登录时点 `reserve-button`：去 `#/login?next=<当前的 hash，编码过>`，不发下单请求。
- 没登录时进 `#/trips`：直接显示登录表单（去 `#/login?next=%23%2Ftrips` 即可）。
- 退出时如果正在 My trips，屏幕上不能留下任何 `trip-row`。

### P2-1

**`sequoia_common/auth.py`：密码哈希和 token，纯函数，带单元测试。**

- `2python/pyproject.toml` 加 `argon2-cffi>=23.1`、`PyJWT>=2.8`；`pip install -e "2python[dev]"` 装上。
- `hash_password(password) -> str`、`verify_password(hash, password) -> bool`（Argon2id，`argon2-cffi` 默认参数；哈希不合法或不匹配都返回 `False`，不抛错）。
- `issue_token(user_id: str, secret: str, now: datetime) -> str`：HS256，claims `sub`、`iat`、`exp = iat + 24h`。`now` 从外面传。
- `verify_token(token: str | None, secret: str, now: datetime) -> str | None`：返回 `sub`，任何问题都返回 `None`（缺失、不是 JWT、签名错、过期、缺 `sub` 或 `exp`、`alg` 不是 HS256）。算法写死 `algorithms=["HS256"]`；过期按传进来的 `now` 判断，不读系统时钟。
- `bearer(header_value: str | None) -> str | None`：从 `Authorization` 的值里取 token；只认 `Bearer <token>`（`Bearer` 大小写不敏感），其他返回 `None`。
- `load_secret() -> str`：读 `JWT_SECRET`，没有或短于 32 个字符就抛一个说清楚原因的错误。
- `normalize_email(raw) -> str | None`：去首尾空白、转小写；不符合 `^[^@\s]+@[^@\s]+\.[^@\s]+$` 或超过 254 个字符返回 `None`。
- 单元测试 `2python/tests/unit/test_auth.py`：往返；过期前一秒和过期那一秒；改一个字符的签名；`alg: none`；另一个密钥签的；没有 `sub`；`bearer` 的各种写法；邮箱的边界；密码哈希每次不同但都能验证。
- **Check**：`python scripts/verify.py logic`。（这一步 `user-service` 还不存在，验收测试的登录夹具要到 P2-2 才能用。）

### P2-2

**`user-service`：注册、登录、`me`，Federation subgraph。**

- 新包 `2python/user_service/`（`main.py`、`schema.py`、`models.py`、`db.py`），结构照 `booking_service`。记得加进 `pyproject.toml` 的 `packages.find.include`。
- 库 `2python/.data/user.db`（`USER_DB_URL` 可改）。表 `users`：`id` 自增整数（对外是字符串）、`email` 唯一、`password_hash`、`created_at`（`UtcDateTime`）。
- Schema 严格照 `contracts/graphql/user.graphqls`：`me`、`register`、`login`、`User @key(fields: "id")`（实现 `resolve_reference`，gateway 用它按 id 取邮箱）、`AuthPayload`。
- 规则照 Design Doc 4.8 和 contract 开头的注释：
  - `register` 的检查顺序：`INVALID_EMAIL`、`WEAK_PASSWORD`（按字符数，8 到 128）、`EMAIL_TAKEN`。并发注册同一个邮箱靠唯一约束，捕获 `IntegrityError` 返回 `EMAIL_TAKEN`。
  - `login`：邮箱先规范化；找不到用户时也对一个固定的假哈希跑一次 `verify_password`；两种失败的 code 和 message 完全相同。
  - `me`：从请求的 `Authorization` 取 token，验证通过且用户存在才返回，否则 `null`。
  - Argon2 哈希是 CPU 活，别堵住事件循环（`anyio.to_thread` 或同步 resolver）。
- 只有 `/graphql` 和 `/healthz`；关掉 FastAPI 的文档路由。
- `scripts/dev.py`：加 `user-service`（`9082`，`--host localhost`），按 4.1 生成并传 `JWT_SECRET`（`booking-service` 也传，它 P2-5 才用）。`tests/e2e/test_smoke.py` 加一条 `user-service` 的冒烟测试。
- 先跑 `tests/acceptance/P2/test_accounts_api.py -k "users or healthz or schema or subgraph"` 看失败，再做。做完后这个文件里只用 `users` 夹具的测试都应该通过（用 `anon_gw`、`anon_booking` 的要等 P2-3、P2-5）。
- **Check**：`python scripts/verify.py phase P1 --api-only`。（P1 的浏览器验收从这次 Planner 提交起要通过 gateway 注册用户，P2-3 才行。）

### P2-3

**`graphql-gateway`：合成第三个 subgraph，把 `Authorization` 转给 subgraph。**

- `compose.mjs` 加 `user`（`contracts/graphql/user.graphqls`，地址 `USER_URL`，默认 `http://localhost:9082`）。`dev.py` 传 `USER_URL`，并且 `user-service` 在 gateway 之前启动。
- `gateway.config.ts`：把客户端请求的 `Authorization` header 原样转给每个 subgraph（Hive Gateway 的 `propagateHeaders.fromClientToSubgraphs`）。没有这个 header 时不要发一个空的。先查 `node_modules/@graphql-hive/gateway` 里的类型和文档确认写法，不要凭记忆。
- 测试（`tests/e2e/`）：通过 gateway 注册，再带 token 查 `me`，拿回同一个用户；不带 token `me` 是 `null`。
- 做完后 `tests/acceptance/P2/test_accounts_api.py` 里 `test_register_signs_in[anon_gw]`、`test_me_is_null_when_nobody_is_signed_in[anon_gw]` 通过。
- **Check**：`python scripts/verify.py phase P1`（含浏览器）。

### P2-4

**`ui-web`：注册、登录、退出；带 token 发请求；没登录时点预订去登录。**

- 按 4.2 的表和 Design Doc 4.8 的"界面"一段做。不加依赖，不加路由库。
- `graphql.ts`：有 token 就加 `Authorization: Bearer <token>`。任何响应的 code 是 `UNAUTHENTICATED`：清掉 token，去 `#/login?next=<当前 hash>`。
- 一个很小的 auth 状态（React context 或一个 hook 即可）：启动时有 token 就查一次 `me`；`me` 是 `null` 就清掉 token。页头据此显示 `nav-login` 或 `nav-user` + `nav-logout`。
- `next` 只接受以 `#/` 开头的值，其他的忽略（不要变成开放跳转）。
- 单元测试：`next` 的校验；错误码到文字的函数。
- 这一步 `booking-service` 还不强制登录，所以"没登录不能下单"是界面自己拦的。
- **Check**：`python scripts/verify.py phase P1`，并且 `tests/acceptance/P2/accounts.acceptance.spec.ts` 里标题不以 `isolation:` 开头的 5 条通过（`isolation:` 的 3 条要等 P2-5）。
  - 跑法：一个终端 `python scripts/dev.py`，另一个 `npx playwright test tests/acceptance/P2 --grep-invert "isolation:"`。跑完把 `dev.py` 停掉，确认端口空了。

### P2-5

**`booking-service`：订单属于登录的人。（`tier: hard`：这是权限检查，错了就是越权。）**

- Planner 已经改好 `contracts/graphql/booking.graphqls`：`Reservation.customer: User!`、`User @key(fields: "id", resolvable: false)`、错误码 `UNAUTHENTICATED`。
- 每个请求从 `Authorization` 取身份（`sequoia_common.auth`，密钥 `load_secret()`，启动时就读，缺了拒绝启动），放进 GraphQL context。时钟照旧从 context 取。
- `reservations`、`reservation`、`createReservation`、`cancelReservation`：没有身份就返回 `UNAUTHENTICATED`，并且排在所有输入校验和对 `fleet` 的调用之前。`quote` 不需要身份。
- `customer_id` 用 token 的 `sub`。**每一条**读写订单的 SQL 都带 `customer_id = <我>`：
  - `reservation(code)`：别人的返回 `null`。
  - `cancelReservation`：别人的返回 `RESERVATION_NOT_FOUND`。那条有条件的 `UPDATE` 也要带 `customer_id`，不能只靠前面的查询。
  - `reservations`：只有我的。
- `Reservation.customer` 返回 `User(id=customer_id)`；`booking` 不存也不查邮箱。
- 把所有现在不带 token 调 `booking` 的地方改成先注册一个用户再带 token：`tests/e2e/*`（Python 和浏览器）、`scripts/probes/*`（P2-6 会再加强，这里先让它们能跑）。不许删断言。
- 单元测试：越权的三条路径各一条（查、列、取消），直接对 resolver 或仓储层，证明少了 `customer_id` 条件测试就会失败。
- **Check**：`python scripts/verify.py phase P2`。连跑两遍。

### P2-6

**Playtester 的探索脚本认识"人"。**

- `scripts/probes/invariants.py`：接受一组账号（脚本自己注册 2 到 3 个），对每个账号检查原有的 I1 到 I5（现在 `reservations` 只返回自己的），再加：
  - **I6**：任何两个账号的 `reservations` 没有相同的确认号。
  - **I7**：账号 B 用账号 A 的每个确认号查 `reservation` 都是 `null`。
  - 重叠检查（I1）要跨账号做：把各账号的 `CONFIRMED` 订单合在一起，同一辆车不能有重叠。
- `scripts/probes/double_booking.py`：N 个请求来自 N 个不同的账号（各自的 token），仍然恰好 1 个成功。
- 新脚本 `scripts/probes/cross_account.py`：A 下单；B 试着查、列、取消（经 gateway 和直接对 `booking`）；不带 token、带坏 token 各试一遍。全部被拒才退出 0，并打印每一步的结果。
- 纯检查函数配单元测试（照 `test_probe_invariants.py` 的做法：喂手工造的坏数据，证明它会失败）。
- `docs/Design Doc.md` 6.2 的不变量表加 I6、I7（这一处文档可以改）。
- **Check**：`python scripts/verify.py phase P2`，并且起着 stack 时三个脚本都退出 0。

### P2-7

**修试用 `reports/playtest/261210-2159/Report.md` 里界面的问题：F1（S2）、F2、F4、F5。**

- Planner 已经加了会失败的验收测试（`tests/acceptance/P2/accounts.acceptance.spec.ts` 最后两条：`375 px ...` 和 `logging out in one tab ...`）。先跑一遍看它们失败。
- **F1（S2）窄屏上 Log out 被挤出屏幕**：375 px 宽、登录着的时候，`nav-logout` 必须完整在屏幕内，页面不能横向滚动；邮箱再长也一样。
  - 做法自定，建议：页头允许换行；`nav-user` 设 `min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap`，完整邮箱放进 `title`。`nav-user` 的文字内容仍然是完整邮箱（其他测试按文字断言）。
- **F2 一个标签页退出，另一个还登录着**：`auth.ts` 监听 `storage` 事件，`sequoia.token` 在别的标签页被删掉或改了，本页的登录状态跟着变；被删掉时如果正在 My trips，屏幕上不留 `trip-row`（去找车页或登录页都行）。
- **F4 浏览器发不出去的 token**（含非 Latin-1 字符，或几百 KB）：现在 `me` 请求抛错被吞掉，界面半登录。规则：token 不是三段 `A-Za-z0-9_-` 用 `.` 连起来、或长度超过 4096，直接当作没有 token 并清掉，不发请求。配单元测试。
  - `me` 因为网络错误失败时保留 token（已有的行为，不改）。
- **F5 `next` 指向登录页或注册页**：`safeNext` 对 `#/login`、`#/register` 开头的值返回空（去找车页）。已登录的人直接打开 `#/login` 或 `#/register`：去 `next`（合法时）或找车页。配单元测试。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P2`。

### P2-8

**修试用里后端的 S3：F3、F6、F7。**

- Planner 已经改了 `contracts/graphql/user.graphqls`（邮箱规则）并在 `tests/acceptance/P2/test_accounts_api.py` 加了例子。先跑一遍看失败。
- **F3 邮箱规则太松**：`normalize_email` 改成（去首尾空白、转小写之后）只接受：
  - 全部是可见 ASCII 字符，总长不超过 254；
  - 恰好一个 `@`；
  - `@` 前面：1 到 64 个字符，取自 `a-z 0-9 . _ % + -`，不以 `.` 开头或结尾，没有连续的 `..`；
  - `@` 后面：至少两段，用 `.` 分开；每段 1 到 63 个字符，取自 `a-z 0-9 -`，不以 `-` 开头或结尾；最后一段至少 2 个字母且全是字母。
  - 所以 NUL、零宽空格、从右到左控制符、`example..com`、结尾的点、`<script>` 都是 `INVALID_EMAIL`。单元测试把试用报告 `reg.log` 里被错收的例子都加上。
- **F6 token 的 `sub` 必须是规范的 id**：`verify_token` 之后再过一遍 `sequoia_common.ids.parse_id`（`0|[1-9][0-9]*`，不超过 2^63-1）；不合规范的 `sub`（`"01"`、50 位数字、`"abc"`）一律当作没人登录。放在 `sequoia_common/auth.py` 里做一次（比如 `verify_token` 自己检查），`user-service` 和 `booking-service` 都受益。
  - `me` 遇到不存在的用户 id 返回 `null`，不能把数据库错误抛给客户端。
  - 单元测试：用测试密钥签这些 `sub`，证明两个服务的身份解析都得到"没人"。
- **F7 gateway 的 CORS**：现在对任何 `Origin` 都回显并带 `allow-credentials: true`。界面和 gateway 同源（Vite 代理），不需要 CORS：在 `gateway.config.ts` 里关掉（先查 `@graphql-hive/gateway` 的类型确认写法）。
  - 测试（`tests/e2e/`）：带 `Origin: https://evil.example` 请求 gateway，响应里没有 `access-control-allow-origin`；预检请求 `OPTIONS` 同样没有。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P2`。

### P2-9

**修评审 `reports/eval/P2.md` 和试用第 2 轮留下的界面 S3（N1、N2、N3、过期响应清掉新登录）。每条先写会失败的浏览器测试（`tests/e2e/`，用 Playwright 的 route 延迟或中断请求），再改。**

- **N2 还在路上的登录覆盖了别的标签页刚登录的人**：`AuthPage` 提交时记下当时的 token（或一个递增的会话序号）；响应回来时如果会话已经变了（别的标签页登录了、或本页已经登录），丢掉这次响应，不写 token。
  - 测试：两个 page，同一个 context。page 1 的 login 请求延迟 2 秒；page 2 这期间用 B 登录；等 page 1 的响应回来后，两个页面的 `nav-user` 都还是 B。
- **N1 token 被别的标签页换掉后，页头没有邮箱但还能下单**：登录状态里"有 token 但还不知道是谁"的期间，`reserve-button` 不可点（`disabled`）；`me` 取到邮箱后恢复。`me` 因为网络错误失败时，页头显示 `nav-user`，文字 `Signed in`，按钮保持不可点，并在 5 秒后重试 `me`（成功后恢复）。
  - 测试：登录后把 `me` 请求中断（`route.abort`），从第二个 page 换 token；第一个 page 的 `reserve-button` 是 disabled。
- **N3 登录后第一次按返回没反应**：登录或注册成功后用 `location.replace` 去 `next`（替换掉历史里的登录页），所以从详情页去登录再回来，按一次返回就离开详情页。
  - 测试：找车页 → 详情页 → Reserve → 登录 → 回到详情页；`page.goBack()` 一次后在找车页。
- **过期的 `UNAUTHENTICATED` 清掉了新登录**：`gql()` 发请求时记下用的 token；收到 `UNAUTHENTICATED` 时只有当前 token 还是那一个才清掉并跳登录页。
  - 测试：用旧 token 发的请求延迟返回 `UNAUTHENTICATED`（route 拦截），这期间登录新用户；新登录保留。单元测试也行，如果浏览器里不好造。
- 把 `nav-user` 的 `Signed in` 写进本文 4.2 的表。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P2`。连跑两遍。

### P2-10

**修评审留下的后端 S3。每条先写会失败的测试，再改。**

- **N4 Kelvin 符号被当成 `k`**：`normalize_email` 先去首尾空白，再检查全部是可见 ASCII，然后才转小写。`"\u212a@example.com"`、`"a@example.\u212aom"` 是 `INVALID_EMAIL`。单元测试，加一条 `tests/e2e/` 的 API 测试。
- **业务错误被记成整段 traceback**：`booking-service`、`user-service`、`fleet-service` 里，带 `extensions.code` 的 `GraphQLError`（业务错误）不打 traceback；每个记一行 INFO：`business error <CODE> on <operation or field>`，不带参数值（不记确认号、邮箱、token）。没有 code 的意外错误照旧打完整 traceback。
  - 做法提示：Strawberry 的 schema 可以覆盖 `process_errors`。
  - 测试：单元测试用 `caplog`，触发 `RESERVATION_NOT_FOUND` 和 `INVALID_CREDENTIALS`，断言日志里没有 `Traceback`、没有确认号和邮箱；触发一个意外错误，断言 traceback 还在。
- **`exp` 没有上限**：`verify_token` 要求 `iat` 存在且是整数，`exp - iat` 不超过 24 小时，`iat` 不晚于 `now` + 60 秒。不满足的当作没人登录。单元测试。
- **合法签名但用户不存在的 token**：不改代码（`booking` 不查 `user` 的库，这是设计）。在 `docs/Design Doc.md` 4.8 的"已知的限制"里加一条：token 的 `sub` 指向不存在的用户时 `booking` 仍把它当客户；所以固定 `JWT_SECRET` 时不要只删 `user.db`，三个库一起删（`verify.py` 就是这么做的）。这一处文档可以改。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P2`。

## 5. P3 入口

设计在 [Design Doc](Design%20Doc.md) 4.9 和 [architecture](architecture.md) 第 3 节，先读它们。验收测试：`tests/acceptance/P3/`（27 条 API，2 条浏览器）。"杀掉一个副本"由 `verify.py phase P3` 自己检查（P3-6）。

顺序：P3-1 → P3-2 → P3-3 → P3-4 → P3-5 → P3-6。P3-7、P3-8 是 2026-12-11 试用（`reports/playtest/261211-0123/Report.md`）之后加的修复任务。P3-9 是阶段评审第 1 轮（`reports/eval/P3.md`）之后加的。界面到 P3-6 才改成连 `api-gateway`，所以之前每一步 P0 到 P2 的验收测试都保持通过。

依赖（2026-12-10 你批准）：`httpx` 从测试依赖挪到运行依赖。不加别的。

### 5.1 端口和环境变量（P3 新增）

| 服务 | `STACK=python` | `STACK=java` | 环境变量 |
|---|---|---|---|
| `api-gateway` | `9080` | `8080` | `GATEWAY_ROUTER_STRATEGY`（`naive_prefix`）、`GATEWAY_LB_STRATEGY`（`naive_round_robin`）、`GATEWAY_UPSTREAMS`（逗号分隔）或 `GATEWAY_UPSTREAM_URL`、`GATEWAY_RL_STORE`（`local_cache`）、`LOCAL_CACHE_URL`、`GATEWAY_RL_POLICY_FILE`、`JWT_SECRET` |
| `graphql-gateway` 副本 B | `9085` | `8085` | 同副本 A |
| `local-cache` | `9089` | `8089` | |
| `user-service` | 不变 | 不变 | 多一个 `LOCAL_CACHE_URL` |
| `ui-web` | 不变 | 不变 | `GRAPHQL_TARGET` 默认改成 `http://localhost:9080`（P3-6） |

括号里是 `local` 的默认值。策略文件的默认位置是包里的 `sequoia_common/policies.json`。

### 5.2 `api-gateway` 自己的响应

| 情况 | 状态码 | `extensions.code` | 其他 |
|---|---|---|---|
| 路由表里没有 | 404 | `NOT_FOUND` | |
| 请求体超过 100 KB | 413 | `PAYLOAD_TOO_LARGE` | |
| 超过限额 | 429 | `RATE_LIMITED` | header `Retry-After: <秒>` |
| 没有健康的上游 | 503 | `UPSTREAM_UNAVAILABLE` | |
| 请求已发给上游后连接断了（不重试） | 502 | `UPSTREAM_ERROR` | 连不上（还没发出去）才换一个副本重试一次 |
| 上游 10 秒没答 | 504 | `UPSTREAM_TIMEOUT` | |

正文都是 `{"errors":[{"message":"...","extensions":{"code":"..."}}]}`，`content-type: application/json`。转发成功的响应带 `X-Upstream: <上游地址>`。

### 5.3 界面的文字（P3 新增）

| testid | 情况 | 文字 |
|---|---|---|
| `login-error` | 登录返回 `RATE_LIMITED` | `Too many attempts. Please wait a minute and try again.` |
| 各页已有的错误位置 | 任何请求收到 429 | `Too many requests. Please wait a moment and try again.` |

### P3-1

**限流的核心：滑动日志、规则、计数接口、进程内实现、契约测试。（`tier: hard`：算法错了后面全错。）**

- 新模块 `2python/sequoia_common/ratelimit.py`：
  - `Rule(limit: int, window_ms: int)`；`Decision(allowed: bool, retry_after_ms: int)`（放行时 `retry_after_ms` 是 0；拒绝时是"最早什么时候再来能过"，至少 1）。
  - `SlidingWindowLog`：纯数据结构，不读时钟。`record_and_allow(key, rules, now_ms) -> Decision`：对每条规则丢掉 `now_ms - window_ms` 及更早的时间戳，数剩下的；所有规则都 `< limit` 才记入一条并放行；拒绝时什么都不记。内存里每个 key 最多留最长窗口内的时间戳；空了的 key 删掉。
  - 窗口是左开右闭：恰好 `window_ms` 之前的那一次不算在内。
  - `RateLimitCounterStore`（Protocol）：`async record_and_allow(key: str, rules: Sequence[Rule]) -> Decision`。
  - `InProcessCounterStore(clock)`：一把锁包住 `SlidingWindowLog`；时钟从外面传。
  - `Policy(name, sustained_limit, window_seconds, burst_limit)`，`policy.rules()` 给出两条 `Rule`（持续的、1 秒突发的）。
- **契约测试** `2python/tests/unit/ratelimit_contract.py`（不以 `test_` 开头，给别的实现复用）：一组接受 `store` 和"把时钟拨快"的函数的测试。`test_ratelimit_inprocess.py` 用进程内实现跑它。至少覆盖：
  - 限额内全放行，第 `limit + 1` 个拒绝，`retry_after_ms` 正好是最早那条滑出窗口的时间；
  - 窗口滑过后恢复；窗口交界不会放过两倍（在 `t=0.9` 打满，`t=1.1` 只能再过 0 个，直到最早的滑出）；
  - 被拒绝的不记入（打满后连打 100 次拒绝，窗口一过立刻能过）；
  - 两条规则同时生效（突发没超但持续超了，反过来也是）；
  - 不同的 key 互不影响；
  - 并发：100 个协程同时来、限额 10，恰好 10 个放行。
- `SlidingWindowLog` 另有纯单元测试（边界时间戳、内存清理）。
- **Check**：`python scripts/verify.py logic`。

### P3-2

**`local-cache` 服务和 `LocalCacheCounterStore`。**

- 新包 `2python/local_cache/`：FastAPI，只有 `GET /healthz` 和 `POST /v1/record`。
  - 请求 `{"key": "...", "rules": [{"limit": 10, "window_ms": 60000}]}`，响应 `{"allowed": true, "retry_after_ms": 0}`。
  - 内部一个 `InProcessCounterStore`，时钟是进程自己的（单调时钟换算成毫秒即可）。
  - 输入不合法（没有 key、没有规则、`limit` 或 `window_ms` 不是正整数、规则超过 8 条、key 超过 256 个字符）返回 422。
  - 关掉文档路由。
- `httpx` 挪到 `pyproject.toml` 的运行依赖。
- `sequoia_common/ratelimit.py` 加 `LocalCacheCounterStore(base_url, client)`：用 `httpx.AsyncClient`（连接池复用，超时 1 秒）。
  - **计数服务出错（连不上、超时、非 200）：返回放行，并记一条 ERROR 日志**（每 10 秒最多一条，别刷屏）。
- 测试：
  - `LocalCacheCounterStore` 通过 `httpx.ASGITransport` 连进程内的 `local_cache` 应用，跑 P3-1 的契约测试（时钟拨快靠给应用注入假时钟）。
  - 两个 `LocalCacheCounterStore` 实例连同一个应用：限额不翻倍。
  - 服务不可用时放行并有 ERROR 日志。
- `scripts/dev.py`：最先启动 `local-cache`（`9089`，`--host localhost`）。`tests/e2e/test_smoke.py` 加一条冒烟测试。
- **Check**：`python scripts/verify.py phase P2`。

### P3-3

**`api-gateway`：选路、选副本、转发。（`tier: hard`）**

- 新包 `2python/api_gateway/`（`main.py`、`routing.py`、`balancing.py`、`proxy.py`、`config.py`）。按 Design Doc 4.9"一个请求走的路"的第 1、2、3、5 步做（第 4 步限流是 P3-4）。响应格式照本文 5.2。
- `RouteMatcher`：`NaivePrefixRouter`、`AwsPassthroughRouter`。`UpstreamBalancer`：`NaiveRoundRobinBalancer`（主动健康检查 2 秒一次、被动标记、连不上时换一个副本重试一次）、`AwsAlbPassthroughBalancer`。按环境变量在启动时绑定一次，绑定处标 `# [SWITCH]`。处理请求的函数里不许出现具体实现的名字。
  - 轮询是严格轮流：两个健康副本、一个客户端串行发 10 次，各 5 次（验收测试这样断言）。健康检查不占轮次。
- 身份：合法的 token 原样转发；不合法的去掉 `Authorization` 再转发。`JWT_SECRET` 用 `load_secret()`。
- 转发：`httpx.AsyncClient` 一个实例复用；只转发 `content-type`、`accept`、`authorization`；加 `X-Request-Id`（没有就生成）；上游的状态码、`content-type`、正文原样返回，加 `X-Upstream`。请求体边读边数，超过 100 KB 立刻 413。
- 单元测试（上游用 `httpx.MockTransport` 或进程内的假应用）：
  - 两个路由策略各自的行为；两个均衡策略各自的行为；切换环境变量后同一个请求处理函数不变。
  - 一个副本连不上：这次请求仍然成功，之后不再选它；健康检查恢复后重新加入。
  - 请求已发出后上游断开：不重试，返回 502 或 504（自定，写进 5.2 的表；这一处文档可以改）。
  - 全部不健康：503。坏 token：转发出去的请求没有 `Authorization`。
- `scripts/dev.py`：`graphql-gateway` 起两个副本（`9081`、`9085`，同一个 supergraph，只 `prepare` 一次），再起 `api-gateway`（`9080`，`GATEWAY_UPSTREAMS` 指向两个副本，`GATEWAY_RL_STORE` 先不管）。`ui-web` 这一步还是连 `9081`。
- `start_stack` 改成 yield 一个对象，带 `stop(name)` 和 `start(name)`（P3-6 的副本检查要用）；`verify.py` 相应改一行。
- 做完后 `tests/acceptance/P3/test_edge_api.py` 里这些通过：`test_healthz`（`local-cache` 那半已经有了）、`test_only_the_route_table_is_served`、`test_the_whole_product_works_through_the_edge`、`test_business_errors_pass_through_unchanged`、`test_a_bad_token_is_nobody_not_an_error`、`test_oversized_bodies_are_refused`、`test_requests_alternate_between_two_upstream_replicas`。报告里列出通过和没通过的。
- **Check**：`python scripts/verify.py phase P2`。

### P3-4

**`api-gateway` 的限流：策略、key、429。（`tier: hard`）**

- 新文件 `api_gateway/policy.py`、`api_gateway/ratelimit.py`，默认策略文件 `sequoia_common/policies.json`（Design Doc 4.9 表里的 `anonymous` 和 `user` 两条；`login` 也写在里面，由 `user-service` 读同一种格式，见 P3-5）。
- `PolicyProvider`（Protocol：`get(name) -> Policy`）；`InMemoryPolicyStore`（`replace(policies)` 整体替换，读不加锁也安全）；`FilePolicyAdapter`（每 2 秒看文件的修改时间，变了就解析并 `replace`；解析失败保留旧的并记 ERROR）；`EtcdPolicyAdapter`、`ZookeeperPolicyAdapter` 只有构造函数（host、port）和 `watch(callback)`，调用时抛 `NotImplementedError("P8")`。适配器和内存存储之间只通过 `watch(callback)` 这一个口子。
- key：有合法 token 用 `user:<sub>` 和 `user` 策略；否则 `ip:<对端地址>` 和 `anonymous` 策略。不认 `X-Forwarded-For`。`GET /healthz` 不限流。
- 计数：`GATEWAY_RL_STORE=local_cache`（默认，`LOCAL_CACHE_URL`）或 `in_process`。在转发之前问；拒绝时返回 429、`Retry-After`（`retry_after_ms` 向上取整到秒，至少 1）、5.2 的正文，并且不转发。
- 单元测试：key 的选择；429 的格式；被限流的请求没有到上游；策略文件热更新（改文件后 3 秒内新限额生效）；坏文件保留旧策略；两个 `api-gateway` 应用实例共用一个 `local-cache` 应用时限额不翻倍。
- `scripts/dev.py` 给 `api-gateway` 传 `LOCAL_CACHE_URL`。
- 做完后 `test_a_burst_over_the_limit_gets_429_and_recovers_and_others_are_not_affected` 和 `test_refused_requests_are_not_counted` 通过。
- **Check**：`python scripts/verify.py phase P2`。

### P3-5

**`user-service`：同一个邮箱 60 秒内最多 10 次登录。**

- Contract 已由 Planner 加了 `RATE_LIMITED`（`contracts/graphql/user.graphqls` 开头的注释，读它）。
- `login` resolver：邮箱规范化成功后、查库和验密码之前，调 `record_and_allow("login:<email>", login 策略的规则)`。不放行就返回 `RATE_LIMITED`（GraphQL 错误，文字固定，不带邮箱）。邮箱不合法的不限流（照旧 `INVALID_CREDENTIALS`）。
- 策略从和 `api-gateway` 同一种 JSON 读（`sequoia_common` 里放一个读策略文件的函数，两边共用；默认文件可以共用一份，位置自定，别让 `user_service` 去 import `api_gateway`）。计数用 `LocalCacheCounterStore`（`LOCAL_CACHE_URL`，出错放行）。
- `scripts/dev.py` 给 `user-service` 传 `LOCAL_CACHE_URL`。
- 单元测试用 `InProcessCounterStore` 和假时钟：第 11 次被拒；正确密码也被拒；60 秒后恢复；被拒的不记入；别的邮箱不受影响；日志里不出现邮箱。
- 做完后 `tests/acceptance/P3/test_edge_api.py` 里 6 条登录相关的测试通过。
- **Check**：`python scripts/verify.py phase P2`，再加上起着 stack 时 `pytest tests/acceptance/P3 -q` 全部通过（27 条）。

### P3-6

**界面只连 `api-gateway`；副本检查进 `verify.py`；探索脚本。**

- `ui-web`：Vite 代理的默认目标和 `dev.py` 传的 `GRAPHQL_TARGET` 改成 `api-gateway`（`9080`）。`gql()` 认 HTTP 429 和 `RATE_LIMITED`，文字照本文 5.3。单元测试。
- `verify.py`：`phase` 的编号 ≥ 3 时，验收测试之后加一步"upstream failover"：
  1. `stack.stop("graphql-gateway-b")`；
  2. 通过 `9080` 连发 50 个 `{ __typename }`：全部 200，`X-Upstream` 全是副本 A；
  3. `stack.start("graphql-gateway-b")`，10 秒内再发的请求里两个副本都出现；
  4. 任何一步不对就失败并说明哪一步。逻辑放在 `scripts/probes/failover.py` 里（纯检查函数配单元测试），`verify.py` 调它。
- 新探索脚本：
  - `scripts/probes/rate_limit.py`：一个新账号打一阵突发，统计 200 和 429 的数量、`Retry-After`、恢复时间；另一个账号同时不受影响。不符合策略就退出 1。
  - `scripts/probes/latency.py`：通过 `9080` 各发 200 次找车列表和报价，打印 p50、p95、p99；p95 超过 300 ms 退出 1（N7）。不进 `verify.py`（机器忙时会抖），给 playtester 用。
- `docs/Design Doc.md` 6.2 / 6.3 加上这三个脚本（这一处文档可以改）；`README.md` 的启动说明里把界面背后的入口改成 `api-gateway`。
- **Check**：`python scripts/verify.py phase P3`。连跑两遍。

### P3-7

**修试用 `reports/playtest/261211-0123/Report.md` 的 F1（S2）：`local-cache` 挂了或卡住时，每个请求慢 1 秒，每次登录慢 2 秒。**

- 证据：`reports/playtest/261211-0123/requests/cache_down.txt`。原因：`sequoia_common/ratelimit.py` 的 `LocalCacheCounterStore` 每次调用都重新等满 1 秒超时。
- **第一步，先写会失败的单元测试**（`2python/tests/unit/`，假的 `httpx` transport 和可注入的时钟，不真的睡）：
  1. 一次调用失败之后，冷却期内的调用直接放行，**不发请求**（数 transport 收到的请求数）。
  2. 冷却期过后再试一次：成功就恢复正常计数（限额重新生效）；失败就再冷却。
  3. 失败时仍然放行、仍然最多每 10 秒一条 ERROR 日志（现有行为不变）。
- **第二步，修**：`LocalCacheCounterStore` 失败后进入冷却（5 秒，类常量），冷却期内 `record_and_allow` 直接返回放行。时钟从构造函数传入（默认 `time.monotonic`）。不加依赖，不加配置项。
  - 每次调用的超时保持 1 秒不变（突发时计数服务会排队，调低了会误判成故障、5 秒不限流）。所以每个冷却期结束后的第一个请求仍可能等 1 秒，这是接受的。
- `docs/Design Doc.md` 4.9 "计数服务挂了" 那一行补一句冷却的行为（这一处文档可以改）。
- 起着 stack 手动确认并把结果写进 `notes`：停掉 `local-cache`（`9089`）后，通过 `9080` 连发 20 个 `{ __typename }`，除第一个外每个都在 100 ms 以内；重新启动后 10 秒内限流恢复。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P3`。

### P3-8

**修同一份试用报告里的 S3：F2、F3、F4、F7。每一条先写会失败的单元测试，再修。**

- **F2 声明的长度超限**：`api-gateway` 收到 `Content-Length` 大于 102400 的请求，不读请求体，直接回 413（和现在读超时的 413 同一个响应体）。`Content-Length` 不是合法非负整数：400 或沿用现有处理，不能 500。
  - 不在范围内：空闲连接的超时（见 `PROGRESS.md` 已知问题）。
- **F3 入口的错误都是 GraphQL 形状**：路由表以外的任何请求（包括 `TRACE`、未知方法、`HEAD`）和现在未命中路由的请求得到同样的状态码和同样的 `{"errors":[{"extensions":{"code":...}}]}`；不再出现 FastAPI 默认的 `{"detail":...}`。不新增错误码。
  - 解析不了的请求行（`POST *`、absolute-form）如果到不了应用层就不管，在 `notes` 里说明。
- **F4 超长的 `sub`**：`sequoia_common.ids.parse_id`（或 `verify_token`）对超过 19 位的数字串先按长度拒绝，再转整数。签名正确、`sub` 是 4301 位或 5000 位数字的 token：`verify_token` 返回 None，`api-gateway` 当作匿名（200，`me` 为 null），`booking-service` 不 500。
- **F7 规范化不了的邮箱**（非 ASCII、开尔文符号 `K`）：`login` 对 `normalize_email` 失败的输入直接返回 `INVALID_CREDENTIALS`，不做 Argon2 校验（这样的邮箱不可能有账号，所以不泄露任何信息，也不再白花 CPU）。单元测试证明没有调用哈希校验。
- 不改 `contracts/**` 和 `tests/acceptance/**`。如果某条和验收测试或 contract 冲突：那一条不做，在 `notes` 里写明，其余照做。
- **Check**：`python scripts/verify.py phase P3`。

### P3-9

**修阶段评审第 1 轮的 E1（S2）：一个登录用户开 300 个连接，能突破限额，还让别的客户端收到 503。顺带修 E3。`tier: hard`。**

- 评审的测量（`reports/eval/P3.md`）：一个用户、300 个连接、3000 个 `{ __typename }`：675 到 743 个 200（限额是 60 秒 600 个），29 到 100 个 503；旁观的客户端收到过 503 和断开的连接，最慢 5.6 秒。`local-cache` 没停过，但 `api-gateway` 的日志里出现了 `local-cache unavailable`。60 和 150 个连接时是对的。
- **推测的原因（没证实，先复现再下结论）**：`api_gateway/main.py` 里转发、计数调用、健康检查共用一个 `httpx.AsyncClient`（默认连接池 100 个连接、保活 20 个）。连接多了以后：
  - 计数调用排队等连接，超过 1 秒当成 `local-cache` 挂了，放行，并触发 P3-7 的 5 秒冷却（对所有 key 都不限流）；
  - 健康检查同样等不到连接，把健康的副本标成不健康，于是 503。
- **第一步，先写会失败的测试**：`tests/e2e/` 里一条黑盒测试（只走 HTTP，新注册的账号，所以不影响别的测试）：一个用户用 300 个并发连接发 3000 个 `{ __typename }`，同时一个旁观的账号每 0.2 秒发一个请求。断言：
  1. 这个用户得到的 200 不超过 600 个；其余都是 429；没有任何 5xx，没有连接错误；
  2. 旁观者每个请求都是 200。
  - 在现在的代码上跑一遍，确认它因为上面的现象失败（把输出贴进 `notes`）。
- **第二步，定位并修**。方向（按测量结果取舍，最少的改动）：
  - 计数调用和健康检查各用自己的连接（不和转发抢连接池）；连接池的保活数量够用，不反复重建连接；
  - 等连接池本身不应被当成"计数服务挂了"；
  - 不加依赖，不加配置项，`[SWITCH: ...]` 标记和三个策略接口保持不变。
  - 如果原因不是连接池：把量到的证据写进 `notes`，按实际原因修；修不了就 `blocked` 并写明量到了什么。
- **E3**：`sequoia_common/ratelimit.py` 放行时的日志 `e or type(e).__name__` 永远取到 `e`（空字符串），改成总是带上异常类型名。配单元测试。
- `docs/Design Doc.md` 4.9 如果写了"共用一个连接池"之类的话，照改（这一处文档可以改）。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P3`，连跑两遍。

## 6. P4 Java

目标见 [Roadmap](Roadmap.md) 的 P4：`1java` 做出 P0 到 P3 的全部内容，同一套验收测试在 `STACK=java` 下全过，测试文件一个字不改。计划第 2 版（2026-12-13 晚）：规划会话写第 1 版，同晚做了一轮外部资料复审（报告和采纳情况：`reports/research/P4 Plan Review 2026-12-13.md`），按复审结论改成 5 个 feature、19 个 task（含 D3 加的 CI）。编号三级：`P4-F<feature>-T<task>`。

| Feature | 做完的标志 | 任务 | 等什么 |
|---|---|---|---|
| F1 骨架、契约、找车 | `STACK=java python scripts/verify.py phase P0` 通过 | T1 到 T4 | D0、D2 已定 |
| F2 预订 | `... phase P1` 连过 3 遍 | T1 到 T4 | |
| F3 账号 | `... phase P2` 通过 | T1 到 T3 | D1 已定：A |
| F4 入口 | `... phase P3` 连过 2 遍（含停副本、伪造 `X-Forwarded-For`） | T1 到 T5 | |
| F5 收尾 | 两个 stack 都通过，响应逐项对过，文档同步，CI | T1 到 T3 | D3 已定：加 CI |

顺序和并行：F1 是串行的（T1 → T2 → T3 → T4）。F1-T3 之后有三条互不碰文件的线：F2（`fleet-service`、`booking-service`）、F4-T1 到 T4（`local-cache`、`api-gateway`）、F3-T1（`user-service`，等 D1）。共享文件（`settings.gradle`、版本清单、`scripts/dev.py`、`graphql-gateway/` 的配置）只在 F1-T2、F2-T4、F3-T3 里改；别的任务需要改它们时，写进 `notes` 交给这三个任务。现在只有一条 lane，按 `tasks.json` 的依赖顺序做即可。

### 6.1 通用约定（P4）

- **技术栈**：Java 21、Netflix DGS、Spring Data JPA、`grpc-java`、SQLite JDBC（xerial）、JUnit 5；Gradle 多模块，一个服务一个模块，公共代码一个模块（`common`）。版本线按 D0：Spring Boot 3.5.x（最后一个开源的 3.x）+ DGS 10.x + 直接用 `grpc-java`（不用任何 gRPC starter），服务启停用 `SmartLifecycle`。清单以外的依赖不加：需要就写决策卡，把任务标 `blocked`。
- **对照物是 `2python` 的行为，不是它的代码结构**：对外的 GraphQL、gRPC、HTTP 响应、错误码、日志含义一致即可，Java 里按 Java 的习惯写。
- **守住测试**：不改 `contracts/**`、`tests/acceptance/**`、`tests/e2e/**`。每个任务提交前跑 `git diff --exit-code d967746 -- contracts tests/acceptance tests/e2e`，有输出就是失败（`d967746` 是 P4 开工前的 commit）。测试因为 Java 的行为不同而失败时，改 Java。
- **端口和环境变量**：`architecture.md` 的表（`api-gateway` 8080、`graphql-gateway` 8081 和副本 B 8085、`user` 8082、`fleet` 8083、`booking` 8084、`local-cache` 8089；gRPC 5005x）。环境变量名和 `2python` 完全一样。
- **启动**：`scripts/dev.py` 的 `_services("java")` 先 `gradlew bootJar`（Windows 用 `gradlew.bat`），再 `java -jar` 起进程，不用 `bootRun`。哪个服务做完了就加哪个。`verify.py logic` 在 `STACK=java` 下跑 `gradlew test`。
- **SQLite（Java）**：
  - 方言不在 Hibernate core 里，要 `hibernate-community-dialects`（D2）；`ddl-auto=none`，表结构和 `2python` 建出来的逐列一致（单元测试比 `sqlite_master`）。
  - xerial 的事务默认是 DEFERRED：读升级成写时会直接 `SQLITE_BUSY`，等待时间管不到它。写库的连接用 `transaction_mode=IMMEDIATE`，每个连接都设 `busy_timeout`（5 秒起），写连接池保持很小（1 到 4）。
  - IMMEDIATE 对这个数据源的所有事务生效，只读事务也会排队。读多的服务可以分读、写两个数据源；先量再定。
- **两边必须一样的细节**（都在 F1-T3 的 `common` 里做成一处，带从 `2python` 取的样例）：
  - `DateTime`：输入只收 RFC 3339、偏移在 ±18:00 内；输出格式和 `sequoia_common/scalars.py` 的 `format_datetime` 逐字符一样。
  - id 是十进制字符串；金额是整数分。
  - 业务错误是 GraphQL error 加 `extensions.code`（清单在 `booking.graphqls` 头部）；DGS 默认放进 `extensions` 的别的字段不能让验收测试失败。
  - 坏 JSON、空 query、不认识的方法：HTTP 状态码和响应体按 5.2 节。
  - `_entities` 找不到实体时返回 `null`，不是报错。
- **密码和 token**：`2python` 用 `argon2-cffi` 的默认参数（`m=65536, t=3, p=4`，salt 16 字节，hash 32 字节），Java 生成哈希时显式写同样的参数，不用库的默认值。`JWT_SECRET` 两边都要求至少 32 个字符。`sub` 是字符串，`iat`、`exp` 是整数秒。
- **入口（`api-gateway`）**：转发、健康检查、计数调用各用自己的 HTTP client 和超时（P3-9 的教训）。建议写法：Spring MVC 加虚拟线程，JDK `HttpClient`；限流器里的锁用 `ReentrantLock`（Java 21 上 `synchronized` 会钉住载体线程）。量出来不行再换，并写一行 `docs/decisions.md`。
- P3 评审修过的 8 条（`reports/review/Codex Review P3.md`）在 Java 里一开始就要对，F4-T5 逐条配测试。
- Linux 和 Windows 都要能跑：相对路径、`/`，不写盘符。

### 6.2 等你定的事

回答方式：Jarvis 里对应的那一轮；规划会话把答案写进 `.agents/state/INBOX.md`。

**D0：Spring Boot 的版本线。已定（2026-12-13）：B，Boot 3.5.x + DGS 10.x + `grpc-java`**

- 为什么现在定：骨架第一行就要写版本。复审查到的情况（外部资料，规划会话没有独立核实）：Spring Boot 3.5 的开源支持在 2026-06-30 结束；DGS 10.x 对应 Boot 3，11 起对应 Boot 4。Design Doc 7.2 批准的是"Spring Boot 3"。

| 选项 | 是什么 | 代价 |
|---|---|---|
| A（建议） | Spring Boot 4.1.x + DGS 11 + Boot 自带的 gRPC 支持 | 都是在维护的版本；资料比 Boot 3 少，agent 更容易写出 Boot 3 的旧写法 |
| B | Spring Boot 3.5.x（最后一个开源版本）+ DGS 10.x + 直接用 `grpc-java` | 资料最多、最稳；已经没有开源的安全更新，以后还要升一次 |

- 能不能反悔：能，但越晚越贵（升大版本要动每个服务的依赖和配置）。

**D1：Java 的密码哈希和 JWT 用哪个库。已定（2026-12-13）：A**

- 为什么现在定：`user-service` 要验证 `2python` 写的哈希、签出两边互认的 token。

| 选项 | 是什么 | 代价 |
|---|---|---|
| A（建议） | `spring-security-crypto` 的 `Argon2PasswordEncoder`（要 Bouncy Castle）+ `jjwt` | 3 个新依赖；纯 Java；`jjwt` 要求 HS256 密钥至少 32 字节，项目已经这样要求 |
| B | `de.mkammerer:argon2-jvm` + `com.auth0:java-jwt` | 2 个新依赖；哈希走本地库，每个平台一份 |
| C | Bouncy Castle + JDK `Mac` 手写 HS256 | 1 个新依赖；手写 JWT 容易出安全问题 |

- 能不能反悔：能，两个库各藏在一个类后面。
- 在那之前：`api-gateway`（F4-T2）只需要验证 HS256，先用 JDK 的 `Mac` 写在 `TokenVerifier` 接口后面，条件是只收 `alg=HS256`、常量时间比较、校验 `exp`、有 token 样例测试（有效、过期、被改、`alg=none`、`sub` 是整数）。D1 定了以后换掉。

**D2：清单以外的 Java 依赖。已定（2026-12-13）：A，两个都批准**

- `org.hibernate.orm:hibernate-community-dialects`（SQLite 方言，没有它 JPA 连不上 SQLite）和 protobuf 的 Gradle 插件（从 `contracts/proto` 生成 gRPC 代码）。两个都没有不加依赖的替代办法；批准还是不批准。

**D3：要不要加 GitHub Actions。已定（2026-12-13）：A，加成 `P4-F5-T3`**

- 每个 PR 在 Linux 和 Windows 上跑两个 stack 的 `verify.py logic`。好处：云端和 PC 之外多一道自动检查。代价：公开仓库免费；要多维护一个 workflow。批准的话加成 `P4-F5-T3`。

### P4-F1-T1

**先确认环境，再动手。**

- `java -version` 是 21；在 `1java/` 生成 Gradle wrapper；`./gradlew --version` 能跑（Windows 是 `gradlew.bat`）。
- 确认能从 Maven Central 下载（建一个只依赖 JUnit 的空工程 build 一次）。下载不了：任务标 `blocked`，把报错写进 `notes`，不换镜像源。
- 把 JDK、Gradle 的版本写进 `1java/README.md`。这个任务不依赖 D0。
- **Check**：`cd 1java && ./gradlew --version`，外加上面那次 build 成功。

### P4-F1-T2

**Gradle 骨架，所有模块一次登记完。版本按 D0（Boot 3.5.x、DGS 10.x），依赖按 D2。**

- `settings.gradle`、根 `build.gradle`、版本清单（一处写所有版本）；模块 `common`、`fleet-service`、`booking-service`、`user-service`、`local-cache`、`api-gateway`，每个都只有 `/healthz` 和自己的端口。
- `scripts/dev.py`：`_services("java")` 用 `bootJar` 加 `java -jar` 启动已经登记的服务；`verify.py logic` 在 `STACK=java` 下跑 `gradlew test`。
- 之后的任务不再改 `settings.gradle` 和版本清单（要改就回到这里）。
- **Check**：`STACK=java python scripts/verify.py --api-only`（`/healthz` 相关的通过；还没做的部分按 P0-1 当时的做法跳过并写进 `notes`）。

### P4-F1-T3

**契约和公共代码。`tier: hard`。**

- gRPC 代码从 `contracts/proto` 生成（不复制 proto 文件）；DGS 直接读 `contracts/graphql` 的 `.graphqls`。
- `common`：`DateTime` scalar、id、`extensions.code` 的映射、坏请求的响应（6.1 "两边必须一样的细节"）。
- 样例从 `2python` 取：用它的函数生成一批输入和期望输出，存成测试资源，Java 的单元测试逐条对。
- 每个 subgraph 的 `_service { sdl }` 去掉空白和顺序差异后，和 contract 的类型、字段、参数、可空性一致。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F1-T4

**`fleet-service`：数据和 GraphQL。**

- JPA 实体、SQLite、从 `contracts/seed/fleet.json` 灌种子数据；灌两次结果一样。
- 表结构和 `2python` 建出来的一致（单元测试比 `sqlite_master`）。
- DGS Federation v2 subgraph，和 `fleet.graphqls` 逐项一致。
- **Check**：`STACK=java python scripts/verify.py phase P0`。

### P4-F2-T1

**SQLite 的写路径和 `fleet` 的 gRPC：查可用、占用、释放。`tier: hard`。**

- 数据源按 6.1 的 SQLite 一节配置；启动日志打印实际的事务模式和 `busy_timeout`。
- 占用：检查和写入 `vehicle_holds` 在同一个 IMMEDIATE 事务里；输掉的请求返回和 Python 相同的 gRPC status，不是内部错误。`ReleaseHold` 幂等。
- 并发单元测试：20 个线程占同一辆车同一段时间，恰好 1 个成功、19 个是"已被占用"；这个测试连跑 20 遍都过才算过。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F2-T2

**`booking-service` 的内核：订单、状态机、报价。**

- 订单表（和 `2python` 一致）、状态机（P1 到 P3 用到的状态）、报价计算。
- 报价和天数的样例从 `2python` 取（含 73 小时 = 4 天、721 小时超过 30 天、跨夏令时）。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F2-T3

**`booking-service` 的 GraphQL 和 gRPC client。`tier: hard`。**

- DGS subgraph 对齐 `booking.graphqls`，`Vehicle` 用 `@key` 引用（`resolvable: false`）。
- gRPC 调用都带 deadline；每个 status 映射到哪个 `extensions.code` 写成一张表，和 Python 一样。
- 写的顺序：先占用再写订单，先取消再释放；占用成功但写订单失败时释放。用进程内的假 `fleet` server 测这几条路径。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F2-T4

**`graphql-gateway` 的 Java 配置。**

- Hive Gateway 同一个程序跑第二份配置：subgraph 指向 8083、8084，端口 8081。
- `ui-web` 的代理目标由 `STACK` 决定，浏览器代码不改。
- **Check**：`STACK=java python scripts/verify.py phase P1`，连跑 3 遍（并发订车那条不能偶尔失败）。

### P4-F3-T1

**`user-service` 的哈希和 token。`tier: hard`。库按 D1 的 A。**

- Argon2id 和 HS256 各藏在一个类后面；参数按 6.1。
- 互通测试，两个方向都要：`2python` 生成的哈希和 token 存成测试资源，Java 能验；Java 生成的哈希和 token，用一个小 Python 脚本（`scripts/probes/`）验。
- token 的反例：过期、被改、`alg=none`、`sub` 是整数，都要被拒绝。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F3-T2

**`user-service` 的 GraphQL：注册、登录、`me`。**

- 用户表、邮箱规则（和 P2-8 一样）、错误码。
- 登录计数走 `local-cache`（`LOCAL_CACHE_URL`），key 是邮箱的 SHA-256。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F3-T3

**订单属于登录的人。**

- `booking-service` 从请求取用户身份；只返回和取消自己的订单；`Reservation.customer` 用 `@key` 引用 `User`。
- `graphql-gateway` 的 Java 配置加上 `user` subgraph（8082）。
- **Check**：`STACK=java python scripts/verify.py phase P2`。

### P4-F4-T1

**`local-cache`（Java）。**

- 端口 8089，HTTP + JSON；请求和响应的格式、key 长度上限、错误码和 `2python/local_cache` 一样（两个 stack 的服务能互换着连）。
- 滑动窗口计数；过期的 key 要删掉，清理阈值在每轮结束时固定。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F4-T2

**`api-gateway`（Java）：转发和验 token。`tier: hard`。**

- 转发 `/graphql` 和 `/healthz`；自己的响应格式按 5.2（413、GraphQL 形状的 404 等）。
- `TokenVerifier` 接口和 6.2 D1 里说的临时实现；token 样例来自 `2python`。
- 非 ASCII 的请求头不转发，request id 重新生成；不信任转发头。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F4-T3

**`api-gateway`：路由、负载均衡、健康检查。`tier: hard`。**

- `RouteMatcher`（`AwsPassthroughRouter`、`NaivePrefixRouter`）和 `UpstreamBalancer`（`AwsAlbPassthroughBalancer`、`NaiveRoundRobinBalancer`）；`[SWITCH: ...]` 标记和 `architecture.md` 第 3 节一致；环境变量切换。
- 健康检查用自己的 client；副本摘除和恢复。`dev.py` 的 Java stack 加上副本 B（8085）。
- 测试：停掉一个假上游，请求全部走另一个；恢复后两个都有流量。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F4-T4

**`api-gateway`：限流的内核。`tier: hard`。**

- `PolicyProvider`（内存 + 文件热更新，读失败下次再读；留 etcd / ZooKeeper 的适配口）、Sliding Window + Burst、key 的规则，和 `2python/sequoia_common/ratelimit.py` 的行为一致。
- 用进程内的计数存储测；样例（请求序列 → 200 / 429 和 `Retry-After`）从 `2python` 取。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F4-T5

**`api-gateway`：计数存储和放行规则。`tier: hard`。**

- `LocalCacheCounterStore`（自己的 client、自己排队）；`RedisCounterStore` 只留接口和契约测试。
- 计数服务不可用时放行并冷却 5 秒，冷却后只放一个探测；等连接不算故障。
- 同一邮箱 60 秒登录超过 10 次拒绝。
- `reports/review/Codex Review P3.md` 的 8 条逐条有测试。
- **Check**：`STACK=java python scripts/verify.py phase P3`，连跑 2 遍。

### P4-F4-T6

**`api-gateway`：用 `jjwt` 换掉手写的 `HmacTokenVerifier`。**

- D1 已批准 `jjwt`，`user-service` 已经在用。临时的 JDK `Mac` 实现只是 D1 定下来之前的过渡，现在换掉。
- 保留 `TokenVerifier` 接口；137 条 token 样例（`tokens.json`）全部照常通过，包括 `alg=none`、被改、过期、`sub` 是整数。
- 用户规则（2026-12-13）：有框架或库能做的就用，不手写，尤其是安全相关的代码。
- **Check**：`STACK=java python scripts/verify.py logic`。

### P4-F5-T1

**逐项对响应。`tier: hard`。**

- `scripts/probes/parity.py`：一组固定的请求（找车、报价、订、取消、注册、登录、各类错误、坏请求），先打 `STACK=python` 存下响应，再打 `STACK=java`，去掉会变的字段（id、时间、token）后逐项比。
- 验收测试没覆盖到的差异在这里暴露；每个差异改 Java，或者写明为什么可以不同。
- 探测脚本不进 `tests/acceptance`。
- **Check**：`python scripts/probes/parity.py` 退出 0。

### P4-F5-T2

**阶段收尾。**

- 两个 stack 都通过：`python scripts/verify.py phase P3`、`STACK=java python scripts/verify.py phase P3`。
- `STACK=java python scripts/probes/latency.py`：p95 不超过 300 ms（N7）。
- 同步文档：`AGENTS.md` 第 4 节的命令表、`1java/README.md`、`docs/Roadmap.md` 的进度、Design Doc 7.2 的依赖清单。
- 试用（`STACK=java`）和阶段自评，写 `READY (self-check)`；PR 标 `needs-review`，交接，停下。P5 不在这条 branch 上开始。
- **Check**：上面两条 `verify.py` 命令。

### P4-F5-T3

**GitHub Actions（D3）。**

- `.github/workflows/verify.yml`：每个 pull request 在 `ubuntu-latest` 和 `windows-latest` 上跑 `python scripts/verify.py logic`，两个 stack 各一次（`STACK=java` 在 F1-T2 之后才有意义）。
- 只跑 logic（typecheck + unit），不起整个 stack；缓存 pip、npm、Gradle。
- 失败时 PR 上显示红叉；不加自动合并。
- **Check**：在一个 pull request 上看到两个平台都绿（没有 `gh` 的 session：写进 `notes`，交给 PC 确认）。

## 7. P5 柜台

目标见 [Roadmap](Roadmap.md) 的 P5 和 [P5 Plan](proposals/P5%20Plan.md)（2026-12-14 用户批准，Jarvis `261214-1601-seq-p5-plan`）：一个订单能从预订走到还车结束；Staff 找单、交车、收车；晚还加收；没来取车的订单自动 `NO_SHOW` 并放车。**两个 stack 一起做**：每个 feature 先 `2python` 再 `1java`，同一套验收测试。编号三级：`P5-F<feature>-T<task>`。

| Feature | 做完的标志 | 任务 |
|---|---|---|
| F1 契约和验收测试 | `contracts/` 改完，`tests/acceptance/P5/` 锁定（这时是红的） | T1 |
| F2 角色和个人资料（F3.4、F3.5） | 两个 stack 上 `updateProfile`、token 里的 `role`、`LICENSE_EXPIRED`、`FORBIDDEN` 的验收测试通过 | T1 到 T4 |
| F3 晚还费（F5.4） | 两边同一张表格的样例逐条一样 | T1、T2 |
| F4 找单、交车、收车（F5.1 到 F5.3） | 两个 stack 上状态机和金额的验收测试通过 | T1、T2 |
| F5 没来取车（F5.5） | 两个 stack 上宽限期后 `NO_SHOW`、车能再订 | T1、T2 |
| F6 页面 | Playwright 走完 订 → 交 → 收；Customer 看到"没有权限" | T1、T2 |
| F7 收尾 | `verify.py phase P5` 两个 stack 都过；parity 零差异；并发交车 probe | T1 |

### 7.1 用户定下的规则（P5 Plan 的决策卡）

- **D1 晚还费 = A**：迟还 29 分钟以内不收。超过以后：`整天数 = floor(迟还 / 24 h)`，每个整天收一天日租；余下部分按开始的小时数算（不满一小时按一小时），费用 `min(日租, ceil(日租 × 小时数 / 6))`，满 6 小时就是一整天。按真实经过的时间算（UTC），夏令时不影响，和租期天数的算法一致。日租是下单时的 `dailyRateCents`。
- **D2 = A**：token 的 claims 加 `role`（`CUSTOMER` / `STAFF` / `ADMIN`）。改角色要重新登录才生效。Staff 的接口只看 token 里的 `role`，不再问 user-service。
- **D3 = A**：Staff 看所有门店的订单。
- **D4 = C**：宽限期可配置，环境变量 `NO_SHOW_GRACE_HOURS`，默认 24；两个 stack 同名同默认值。
- **D5 = A**：booking-service 里每分钟跑一次的后台任务（两个 stack 各一个），另加 Staff 的手动按钮（mutation）兜底。
- **D6 = A**：booking 在 `createReservation` 时用 gRPC `GetCustomer` 问 user-service（新 proto `contracts/proto/user/v1/user.proto`）；user-service 第一次开 gRPC 端口：`2python` 50062、`1java` 50052。
- **D7 = A**：`SEED_STAFF_EMAIL`：user-service 启动时把这个邮箱的账号提升为 `STAFF`（账号要先注册过；没有就记一条 INFO，不建账号）。只在 `APP_ENV=local` 生效。

### 7.2 通用约定（P5）

- **interfaces are add-only**：只加字段、类型、枚举值、错误码，不改已有的。数据库只加列（默认值让旧行照样能读），两个 stack 建出来的表结构逐列一致。
- **合同先改**：`contracts/**` 和 `tests/acceptance/P5/**` 只在 F1-T1 的 planner 提交里改；之后的任务不许动，觉得错了写进 `notes` 然后停。测试守卫的基准改成 F1-T1 的 commit。
- **状态跳转**：只有 `CONFIRMED → ACTIVE → COMPLETED`、`CONFIRMED → CANCELLED`（已有）、`CONFIRMED → NO_SHOW`。每一步是一条带旧状态条件的 UPDATE（`WHERE status = 'CONFIRMED'`），改到 0 行就是 `INVALID_TRANSITION`（订单存在时）；所以并发只有一个赢。
- **写的顺序**：`NO_SHOW` 和取消一样，先改状态再放车（Design Doc 4.4）；放车失败只留孤儿 hold，记 ERROR，下一轮后台任务不重试（订单已不是 `CONFIRMED`）。
- **错误码**（加到 `booking.graphqls` / `user.graphqls` 头部的清单）：`FORBIDDEN`（登录了但角色不够）、`INVALID_PROFILE`、`LICENSE_EXPIRED`（只看填了的到期日；没填驾照照样能订，用户 2026-12-15 定的 A；也不用改 P1 到 P3 锁定的验收测试）、`INVALID_TRANSITION`、`INVALID_READING`（里程不是非负整数或还车小于交车；油量不是 0 到 8 的整数）。
- **每个实现任务**：两边行为一样，`scripts/probes/parity.py` 在 F7 加步骤；Java 任务跑 `STACK=java`。
- **界面的 data-testid（P5 新增，F1-T1 定稿）**：`profile-name`、`profile-phone`、`profile-license-number`、`profile-license-expires`、`profile-save`、`profile-error`、`staff-search-code`、`staff-search-email`、`staff-search`、`staff-result`、`staff-status`、`staff-odometer`、`staff-fuel`、`staff-pickup`、`staff-return`、`staff-late-fee`、`staff-final-total`、`staff-error`、`staff-no-show`、`staff-forbidden`；定稿时加的：`nav-account`（到 `#/account`，登录后才有）、`nav-staff`（只有 Staff 和 Admin 有）、`profile-saved`、`reserve-license-link`、`staff-empty`（没找到）、`staff-no-show-result`（"N …"，这次标了几单）。状态的文字：`Confirmed`、`Active`、`Completed`、`Cancelled`、`No-show`（`staff-status` 和 `trip-status` 一样）。`staff-status` 到 `staff-final-total` 在每个 `staff-result` 里面；`staff-fuel` 是 `<select>`。

- **端口和环境变量（P5 新增）**：user-service 的 gRPC `USER_GRPC_PORT`（`2python` 50062、`1java` 50052）；booking-service 找它用 `USER_GRPC_TARGET`；`SEED_STAFF_EMAIL` 和 `APP_ENV`（`dev.py` 默认给 `local`）给 user-service；`NO_SHOW_GRACE_HOURS` 给 booking-service。

### P5-F1-T1

**Planner：合同、proto、锁定验收测试。（`tier: hard`）**

- `contracts/graphql/user.graphqls`：`enum Role`；`User.role`、`User.profile: Profile`（`fullName`、`phone`、`licenseNumber`、`licenseExpiresOn`，日期是 `YYYY-MM-DD` 字符串）；`Mutation.updateProfile(input: ProfileInput!): User!`；错误码 `FORBIDDEN`、`INVALID_PROFILE`。
- `contracts/graphql/booking.graphqls`：`ReservationStatus` 加 `ACTIVE`、`COMPLETED`、`NO_SHOW`；`Reservation` 加 `pickedUpAt`、`returnedAt`、`odometerOut`、`odometerIn`、`fuelOut`、`fuelIn`、`lateFeeCents`、`finalTotalCents`（都可空）；`Query.staffReservations(confirmationCode: String, email: String): [Reservation!]!`；`Mutation.pickUp(confirmationCode, odometer, fuel)`、`returnVehicle(confirmationCode, odometer, fuel)`、`markNoShows: Int!`（返回这次标记的数量）；错误码见 7.2。
- `contracts/proto/user/v1/user.proto`：`GetCustomer(id) → {id, email, license_expires_on}`；按邮箱找单要邮箱到 id，同一个 service 加 `FindCustomerByEmail(email)`（找不到返回 `NOT_FOUND` 状态）。
- `tests/acceptance/P5/`：API 测试（每条 7.1、7.2 的规则一条以上，包括并发交车只有一个成功、晚还费表格里的 3 个点、`NO_SHOW` 后车能再订——宽限期用 `NO_SHOW_GRACE_HOURS=0` 的启动参数）和浏览器测试（订 → 交 → 收；Customer 打开 `#/staff` 看到 `staff-forbidden`）。逐行对照 Requirements F3.4、F3.5、F5.1 到 F5.5 和上面的 testid 表。
- `docs/decisions.md` 一行；Progress 的 "Watch out" 写新的测试守卫基准。
- **Check**：`python scripts/verify.py logic`（supergraph 能组出来）；`python scripts/verify.py phase P3` 仍然全过（P5 的测试红是预期的）。

### P5-F1-T2

**`User.role` 进 GraphQL 合同（用户 2026-12-15 选 A，已做）。**

- **问题**：`enum Role` 加进 `user.graphqls` 以后，锁定的 P2 测试 `test_user_schema_matches_contract` 必然报错。
- **A（推荐）**：批准改这一个锁定的测试：照 P1 的同名测试加 3 行 enum 分支。成本：约 10 分钟，两个 stack 各加一个字段。
- **B**：`role: String!`，不用 enum。不动锁定的测试；代价是合同不说明有哪些值，和其他枚举不一致。
- **C**：P5 不要这个字段，页面一直从 token 读。零成本；P6 的 Admin 页面要列出别人的角色时还得再决定。
- **Check**：`python scripts/verify.py phase P3` 和 `STACK=java python scripts/verify.py phase P3`。

### P5-F2-T1

**`2python`：角色、个人资料、token 里的 `role`、`SEED_STAFF_EMAIL`。**

- `user.users` 加 `role`（默认 `CUSTOMER`）、`full_name`、`phone`、`license_number`、`license_expires_on`。
- `updateProfile`：要登录；四个字段都校验（名字和电话非空、长度上限、日期合法），不合法 `INVALID_PROFILE`。`me` 返回 `role` 和 `profile`。
- `sequoia_common/auth`：签发时 claims 加 `role`；校验时 `role` 必须是三个值之一，否则 token 无效（旧 token 没有 `role` 时按 `CUSTOMER`）。api-gateway 只验签名和时间，不看 `role`。
- `SEED_STAFF_EMAIL`（7.1 D7）；`scripts/dev.py` 在 local 默认不设。
- **Check**：`python scripts/verify.py phase P3`；P5 测试里 profile 和 role 那几条通过（报告里列出）。

### P5-F2-T2

**`2python`：user-service 的 gRPC，booking 订车时查驾照。**

- user-service 起 gRPC 50062（`GetCustomer`、`FindCustomerByEmail`），和 fleet 的写法一致；`dev.py` 传端口。
- `createReservation`：先问 `GetCustomer`，驾照到期日早于取车日 → `LICENSE_EXPIRED`（没填不拦，见 7.2），**不建 hold**。user-service 不可用时返回已有的服务不可用错误码，不放行。
- **Check**：`python scripts/verify.py phase P3`；P5 的 `LICENSE_EXPIRED` 测试通过。

### P5-F2-T3

**`1java`：同 F2-T1。** `common` 的 `Tokens` 和 api-gateway 的 `TokenCheck` 一起改（两份必须一样，`TokenCheckCopyTest`）。

- **Check**：`STACK=java python scripts/verify.py phase P3`；和 F2-T1 同样的 P5 测试通过。

### P5-F2-T4

**`1java`：同 F2-T2。** user-service 开 gRPC 50052，直接用 `grpc-java`、`SmartLifecycle` 启停（P4 的写法）。

- **Check**：`STACK=java python scripts/verify.py phase P3`；`LICENSE_EXPIRED` 测试通过。

### P5-F3-T1

**`2python`：晚还费的纯函数和表格测试。**

- `sequoia_common/` 一个函数 `late_fee_cents(return_at, returned_at, daily_rate_cents)`，规则见 7.1 D1。
- `tests/unit` 的表格至少覆盖：准时、早还、晚 29 分钟（0）、晚 30 分钟（1 小时）、晚 59 分钟、晚 1 小时整、晚 5 小时 1 分（6 小时 = 一天）、晚 1 天、晚 1 天 3 小时、跨夏令时（按真实小时）、日租除不尽 6。
- 把表格写成 `contracts/` 以外的样例文件（`2python` 生成，`1java` 读），给 F3-T2 用。
- **Check**：`python scripts/verify.py logic`。

### P5-F3-T2

**`1java`：同 F3-T1，读同一份样例逐条对。**

- **Check**：`STACK=java python scripts/verify.py logic`。

### P5-F4-T1

**`2python`：`staffReservations`、`pickUp`、`returnVehicle`。（`tier: hard`）**

- 权限：没登录 `UNAUTHENTICATED`；`role` 不是 `STAFF` 或 `ADMIN` → `FORBIDDEN`。
- `staffReservations`：按确认号，或按邮箱（邮箱先规范化，再 `FindCustomerByEmail`，再按客户 id 查）；两个都给或都不给 → `BAD_USER_INPUT`；所有门店（D3）。
- `booking.reservations` 加 P5 Plan 第 3 节的列。`pickUp`：`CONFIRMED → ACTIVE`，记 `picked_up_at`、里程、油量。`returnVehicle`：`ACTIVE → COMPLETED`，记还车数据，`late_fee_cents` 用 F3-T1 的函数，`final_total_cents = total_cents + late_fee_cents`。条件更新见 7.2；读数不合法 `INVALID_READING`，状态不变。
- 已完成的订单不放车（hold 本来就在租期内结束）；`COMPLETED` 不改 fleet。
- **Check**：`python scripts/verify.py phase P3`；P5 的状态机、金额、并发交车测试通过。

### P5-F4-T2

**`1java`：同 F4-T1。（`tier: hard`）** 条件更新用 JPA 的 `@Modifying` 查询或 `JdbcTemplate`，返回改到的行数。

- **Check**：`STACK=java python scripts/verify.py phase P3`；同样的 P5 测试通过。

### P5-F5-T1

**`2python`：没来取车。**

- `NO_SHOW_GRACE_HOURS`（默认 24，可以是 0）；booking-service 的 lifespan 里一个每分钟一次的任务：`pickup_at + 宽限期 < 现在` 且 `CONFIRMED` 的订单，逐个条件更新成 `NO_SHOW`，然后 gRPC 放车（7.2 的顺序）。
- `markNoShows`：Staff 手动跑同一个函数，返回数量；Customer `FORBIDDEN`。
- 宽限期内交车照常。测试用注入的时钟，不睡。
- **Check**：`python scripts/verify.py phase P3`；P5 的 `NO_SHOW` 测试通过。

### P5-F5-T2

**`1java`：同 F5-T1。** 后台任务用 `ScheduledExecutorService`（`SmartLifecycle` 启停），不引入 Spring 的 `@Scheduled` 以外的依赖。

- **Check**：`STACK=java python scripts/verify.py phase P3`；`NO_SHOW` 测试通过。

### P5-F6-T1

**`ui-web`：个人资料。**

- "我的账户"里一个表单（7.2 的 `profile-*`），保存后显示；`LICENSE_EXPIRED` 时预订页提示去填驾照，链到这个表单。
- **Check**：`python scripts/verify.py phase P3`（两个 stack 的 e2e 用同一个 UI）。

### P5-F6-T2

**`ui-web`：柜台页面 `#/staff`。**

- 找单（确认号或邮箱）、结果列表、交车、收车（里程、油量 0 到 8 的选择），显示晚还费和最终金额；"标记没来取车"按钮调 `markNoShows`。Customer 或没登录：只显示 `staff-forbidden`，不发 Staff 请求。导航里只有 Staff 和 Admin 看到入口。
- 375 px 宽能用（P2 的教训）。
- **Check**：`python scripts/verify.py phase P5` 和 `STACK=java python scripts/verify.py phase P5`。

### P5-F7-T1

**收尾：parity、并发交车 probe、文档。**

- `scripts/probes/parity.py` 加 P5 的步骤（Staff 账号用 `SEED_STAFF_EMAIL`；晚还费用注入时间或 `NO_SHOW_GRACE_HOURS=0` 能测到的部分），零差异。
- 新 probe `scripts/probes/concurrent_pickup.py`：两个 Staff 同时交同一单 50 次，每次恰好一个成功。
- `README.md`、`AGENTS.md`、`docs/architecture.md` 的端口表（user gRPC 50052 / 50062）和环境变量同步。
- **Check**：`python scripts/verify.py phase P5`、`STACK=java python scripts/verify.py phase P5`、`python scripts/probes/parity.py` 都是 0。

### 7.3 F1-T1 定稿时补的细节

- **取车日**：`pickupAt` 的 UTC 日期（门店没有时区字段）。到期日当天还能取车。
- **资料的可见性**：`User.profile` 只给本人和 Staff / Admin，其他人是 `null`（里面有驾照号）。姓名和电话必填；驾照号和到期日可以不填，各管各的；`updateProfile` 整份替换。
- **交车不看时间**：提前交车由 Staff 判断；合同里写明。
- **过去的时间怎么测**：没有 API 能订过去的时间，所以 P5 的验收测试用 `conftest.set_time` 直接改 booking 的 SQLite 里的 `pickup_at` / `return_at`；这样宽限期用默认的 24 小时就能测，不需要 `NO_SHOW_GRACE_HOURS=0` 另起一套（那会把别的测试里快到时间的订单也标掉）。`NO_SHOW_GRACE_HOURS` 本身由单元测试覆盖。
- **Staff 账号**：`verify.py phase P5` 先注册一个账号，再带着 `SEED_STAFF_EMAIL` 重启 user-service。
- **`enum Role` 和 `User.role` 当时没进合同**（任务 P5-F1-T2，用户选 A 后已补上）：锁定的 P2 测试 `test_user_schema_matches_contract` 没有 enum 的分支（P1 的同名测试有），`user.graphqls` 里一有 enum 它就报 `TypeError`。权限只看 token 里的 `role`（D2），页面也从 token 读 `role`，所以其他任务都不等它。
- **决策卡：P5 锁定测试的偶发失败**（评审第 1 轮 finding 4，等用户；在你回答之前不动测试）
  - **问题**：`test_a_no_show_frees_the_vehicle` 调完 `markNoShows` 立刻查车是否空闲。每分钟的后台任务可能刚把订单标成 `NO_SHOW`、还没放车：这时 mutation 返回 0，查到"车还占着"，测试误报。窗口约几毫秒到几十毫秒（估计，没测过），一分钟最多撞上一次。
  - **A（推荐）**：改这一行断言：最多等 5 秒，每 0.1 秒查一次车是否空闲。成本约 5 行；车真的不放时测试照样红。
  - **B**：不改；红了就重跑。零成本，代价是偶尔白查一次。
  - **C**：验收时关掉后台任务。要加一个只给测试用的开关，而且测的就不是真实的样子了。
  - **顺带的另一处**：P1、P2、P3、P5 的锁定测试各自在 50 年里随机挑日期，偶尔会撞上同一辆车已有的订单，得到 `VEHICLE_UNAVAILABLE`（2026-12-15 在 P2 见过一次；按最多 9 条 hold 估算，每次全量运行约 1% 到 2%）。选 A 时可以一起改：撞上就换一个日期重试。
- **决策卡：上一单还没还车，能不能交下一单**（评审第 3 轮 finding 1，等用户）
  - **问题**：同一辆车，上一位客户晚还（还是 `ACTIVE`），Staff 仍然可以把下一单也交出去，于是一辆车有两单 `ACTIVE`，里程和晚还费都记乱。代码里确认了：`pickUp` 只看这一单是不是 `CONFIRMED`。
  - **为什么没有直接修**：要改合同（新规则、新错误码），而且锁定的 P5 测试会红。那些测试把车交出去就不还，后面的测试又随机挑到同一辆；按测试的顺序模拟，加上这条规则后约 77% 的全量运行至少红一次。P6 Plan 第 8 节把这种情况记为"按车订的单还是靠人处理"。
  - **A（推荐）**：同一辆车有别的 `ACTIVE` 订单时拒绝，错误码 `VEHICLE_NOT_RETURNED`，检查写进同一条 UPDATE。放进 P6：F0-T1 改合同和那几个锁定的测试（每个测试还车，或者用自己的车），F7 实现，那时 Staff 正好能换一辆车交。成本：两个 stack 各约 10 行，加上测试的改动；要你批准改锁定的测试。
  - **B**：只在上一单**已经过了还车时间**时拒绝，错误码用已有的 `INVALID_TRANSITION`。锁定的测试不用改，现在就能做；漏掉"下一单提前来取车"的情况，而且错误码说不清原因。
  - **C**：保持现状，靠人处理；柜台页面提示一句。
- **还没实现的字段**：F1-T1 让 `2python` 的 schema 先和合同一致（P1、P2 锁定的测试会逐字段对照），还没做的 mutation 返回"未实现"的错误；`1java` 直接读合同文件，不用改。

## 8. P6 车队

目标见 [Roadmap](Roadmap.md) 的 P6 和 [P6 Plan](proposals/P6%20Plan.md)（2026-12-15 用户批准，Jarvis `261215-0816-seq-p6-plan`）：Admin 自己管车、门店、价格和维修；客户能按级别订、能改日期。**两个 stack 一起做**：先 `2python` 再 `1java`，同一套验收测试。

**什么时候开工**：PR #12 合并后，从 `main` 开新 lane `claude/p6-f1-fleet`。在那之前不写 P6 代码。

| Feature | 做完的标志 | 任务 |
|---|---|---|
| F0 契约和底座 | `contracts/` 改完，`tests/acceptance/P6/` 锁定（这时是红的）；fleet 能补列、认得 Admin | T1 到 T3 |
| F1 排序和筛选（F1.6） | 两个 stack 的 API 一样；筛选写进 URL | T1 到 T3 |
| F2 Admin 管车（F6.1） | 加车能订；下架搜不到、订不了；旧订单不受影响 | T1、T2 |
| F3 门店（F6.2） | 新门店出现在筛选里；营业时间显示出来 | T1、T2 |
| F4 定价（F6.3） | 新价处处一致；旧订单一分不变 | T1、T2 |
| F5 维修停用（F6.4） | 停用期订不了；和订单抢时间只有一个成功 | T1、T2 |
| F6 改日期（F4.3） | 改不了时原订单逐字段不变；没有多的和缺的 hold | T1 到 T3 |
| F7 按级别订（F1.7） | N 辆车并发 20 单恰好 N 单成功；柜台能换车 | T1 到 T3 |
| F8 页面 | Playwright 走完 加车 → 定价 → 订到 → 下架 → 搜不到 | T1、T2 |
| F9 清理孤儿 hold（卡 D8） | 没有有效订单、超过 10 分钟的 hold 被放掉 | T1、T2 |
| F10 收尾 | `verify.py phase P6` 两个 stack 都过；parity 零差异；两个并发 probe | T1 |

### 8.1 用户定下的规则（P6 Plan 的决策卡）

- **D1 = A**：按级别下单时，系统立刻分一辆具体的车并占住；客户只看到"or similar"，交车时 Staff 可以换。
- **D2 = A**：改日期后的价格 = 下单时的日租金 × 新天数，再按同样的税率算税。
- **D3 = A**：有级别定价就用它，没有就用车自己的价。按级别订又没有级别定价时，用这家店这个级别里最低的单车价。
- **D4 = A**：停用期里已有订单就拒绝，错误里列出冲突的确认号。
- **D5 = A**：营业时间只显示，不限制取车时间。
- **D6 = A**：`SEED_ADMIN_EMAIL`，和 `SEED_STAFF_EMAIL` 一样，只在 `APP_ENV=local` 生效。
- **D7 = A**：P6 不做"改别人的角色"。
- **D8 = A**：每小时对账一次，放掉没有有效订单、而且超过 10 分钟的 hold。

### 8.2 通用约定（P6）

- **interfaces are add-only**，数据库只加列和表；合同、proto、验收测试只在 F0-T1 改，之后要改就写进 `notes` 然后停。字段和接口见 [P6 Plan 第 4 节](proposals/P6%20Plan.md#4-数据模型和-api-的改动)。
- **hold 的写法**：有效订单的日期在任何时刻都有 hold。改日期和换车都是三步：占新的 → 改订单 → 放旧的；第 2 步改到 0 行就放掉新的（P6 Plan 2.1）。
- **只有 `fleet-service` 的 `holds` 写 `vehicle_holds`**：订单、停用、按级别占车走同一个重叠检查，都在 `BEGIN IMMEDIATE` 里。
- **价格只从一处算**：GraphQL 的 `dailyRateCents`、`GetVehicle`、`GetClassOffer` 用同一个函数。
- **权限**：没登录 `UNAUTHENTICATED`，Customer 和 Staff 都是 `FORBIDDEN`。`fleet-service` 复用 `sequoia_common.auth` 和 Java `common` 的 `Tokens`，不手写。
- **超过网关 10 秒的风险**：任何逐条处理的 mutation 或后台任务都要有时间上限（P5 评审 finding 3 的教训）。
- **每个实现任务的 Check** 除了下面写的，还要 `python scripts/verify.py phase P5`（Java 任务加 `STACK=java`）仍然全过。

### P6-F0-T1

**Planner：合同、proto、锁定验收测试。（`tier: hard`）**

- 按 P6 Plan 第 4 节改 `fleet.graphqls`、`booking.graphqls`、`fleet.proto`；错误码：`INVALID_VEHICLE`、`VEHICLE_HAS_BOOKINGS`、`LOCATION_CODE_TAKEN`、`CLASS_UNAVAILABLE`、`CANNOT_CHANGE`，加上停用冲突用的一个。
- D8 要的：proto 加一个列出旧 hold 的 RPC；`vehicle_holds` 要有创建时间（旧行为空，当作很旧）。哪些状态算"有效订单"写进合同：`CONFIRMED` 和 `ACTIVE`。
- 定稿页面的 `data-testid` 和门店营业时间的文字规则，写进 8.3。
- `tests/acceptance/P6/`：Plan 第 3 节每条验收至少一条测试，包括 2.2 的"按车订和按级别订混在一起"。新加的门店要有车（P0 的锁定测试要求每家店至少一辆）；随机日期要避开同一辆车的已有订单（P5 见过一次撞日期的误报）。
- `verify.py phase P6` 准备 Admin 账号。`docs/decisions.md` 一行；Progress 写新的测试守卫基准。
- **Check**：`python scripts/verify.py logic`；`python scripts/verify.py phase P5` 仍然全过（P6 的测试红是预期的）。

### P6-F0-T2

**`2python`：fleet 的底座。**

- fleet 启动时补列（已有的 `add_missing_columns`）；用 P5 的旧库做测试。新列见 Plan 第 4 节。
- fleet 读 `JWT_SECRET`，加 `admin_only`；`dev.py` 传同一个 secret。user-service 加 `SEED_ADMIN_EMAIL`。
- **Check**：单元测试：旧库能启动、旧行能读；三种身份调 Admin mutation 的结果。

### P6-F0-T3

**`1java`：同 F0-T2。** 用已有的 `SqliteColumns` 和 `common` 的 `Tokens`。

- **Check**：同 F0-T2；两边建出来的表结构逐列一致。

### P6-F0-T4

**Planner：`VEHICLE_NOT_RETURNED`（7.3 的卡"上一单还没还车"，用户 2026-12-15 选 A）。**

- 合同加错误码；锁定的 P5 测试改三处（用户批准的）：每个测试结束时还车；状态跳转那条用五辆不同的车；`test_a_no_show_frees_the_vehicle` 最多等 5 秒（卡"偶发失败"，同一天选 A）。P6 的测试加三条，改一处顺序。
- **Check**：`python scripts/verify.py logic`。

### P6-F0-T5

**Planner：锁定测试撞日期时换一个日期重试（卡"偶发失败"的另一处，用户 2026-12-15 选 A）。**

- P1、P2、P3、P5 的锁定测试在 50 年里随机挑日期；撞上同一辆车已有的订单时得到 `VEHICLE_UNAVAILABLE`。只改"准备数据"的那次下单：撞上就换一个日期再试；测 `VEHICLE_UNAVAILABLE` 本身的断言不动。
- **Check**：`python scripts/verify.py phase P5`。

### P6-F1-T1

**`2python`：`vehicles` 的 `minSeats`、`transmission`、`sort`。** 同价按 id；不传排序还是按 id。

- **Check**：P6 的搜索测试通过；P0 的不变。

### P6-F1-T2

**`1java`：同 F1-T1。**

- **Check**：`STACK=java` 下同样的测试通过。

### P6-F1-T3

**`ui-web`：排序和两个新筛选，写进 URL，刷新后还在。**

- **Check**：P6 的浏览器测试里搜索那几条通过，两个 stack 各跑一遍。

### P6-F2-T1

**`2python`：加车、改车、下架、上架。**

- "下架"的检查放在 `CreateHold` 的同一个写事务里；下架不影响已有订单的显示、取车、还车、取消。
- 有未来订单的车改级别或门店：`VEHICLE_HAS_BOOKINGS`。
- **Check**：P6 的管车测试通过，包括"先搜到、下架后才订"。

### P6-F2-T2

**`1java`：同 F2-T1。**

- **Check**：`STACK=java` 下同样的测试通过。

### P6-F3-T1

**`2python`：`addLocation`、`updateLocation`、`openingHours`。** `code` 重复由唯一约束裁决，返回 `LOCATION_CODE_TAKEN`。

- **Check**：P6 的门店测试通过。

### P6-F3-T2

**`1java`：同 F3-T1。**

- **Check**：`STACK=java` 下同样的测试通过。

### P6-F4-T1

**`2python`：`class_rates`、`setClassRate`、`clearClassRate`。** 一个函数算出有效日租金，GraphQL 和 gRPC 都用它（8.2）。

- **Check**：P6 的定价测试通过；已有订单的价格不变。

### P6-F4-T2

**`1java`：同 F4-T1。**

- **Check**：`STACK=java` 下同样的测试通过。

### P6-F5-T1

**`2python`：`addMaintenance`、`endMaintenance`。**

- 停用是 `kind = MAINTENANCE` 的一条 hold。冲突时列出确认号：fleet 只有 hold 的 key，怎么换成确认号由 F0-T1 的合同定。
- **Check**：P6 的停用测试通过；并发测试：停用和订单抢同一段时间，恰好一个成功。

### P6-F5-T2

**`1java`：同 F5-T1。**

- **Check**：`STACK=java` 下同样的测试通过。

### P6-F6-T1

**`2python`：`hold_key` 和 `changeReservationDates`。（`tier: hard`）**

- `CreateHold` 的 `replaces`；booking 的三步（8.2）；取消和 `NO_SHOW` 两处都按 `hold_key` 放车。
- 日期规则、驾照检查和下单共用同一段代码。`docs/Design Doc.md` 4.3 记一笔：P8 的 exclusion constraint 要允许同一张订单的新旧两条 hold。
- **Check**：P6 的改日期测试通过；单元测试覆盖每一步之后崩掉，结果都是多一条 hold，不是少一条。

### P6-F6-T2

**`1java`：同 F6-T1。（`tier: hard`）** 返回值在改订单的事务里读（P5 评审 finding 2 的教训）。

- **Check**：`STACK=java` 下同样的测试通过。

### P6-F6-T3

**`ui-web`：My trips 里改日期。** 先显示新旧价格再确认；改不了时说清原因，订单照旧。

- **Check**：P6 的浏览器测试里改日期那几条通过，375 px 宽能用。

### P6-F7-T1

**`2python`：`classOffers`、`quoteClass`、`createClassReservation`，交车换车。（`tier: hard`）**

- `CreateClassHold` 在一个写事务里挑一辆整段有空的车并占住。`pickUp` 的 `vehicleId` 只对按级别订的单有效：同门店、同级别、整段有空；换车走 8.2 的三步。
- **Check**：P6 的按级别订测试通过，包括 N 辆车并发 20 单恰好 N 单。

### P6-F7-T2

**`1java`：同 F7-T1。（`tier: hard`）**

- **Check**：`STACK=java` 下同样的测试通过。

### P6-F7-T3

**`ui-web`：按级别订的页面，柜台换车。** 交车前显示"级别 + or similar"，交车后显示具体的车。

- **Check**：P6 的浏览器测试里按级别订那几条通过，两个 stack 各跑一遍。

### P6-F7-T4

**两个 stack：同一辆车还在别的 `ACTIVE` 订单手里时不交车。** 条件写进把订单改成 `ACTIVE` 的同一条 UPDATE；换车时看的是换上的那辆。柜台页面显示原因。`concurrent_pickup.py` 每轮之后还车。

- **Check**：P6 的三条新测试和 P5 的全部测试，两个 stack 都过。

### P6-F8-T1

**`ui-web`：`#/admin`（车、门店、价格、停用）。** Staff 和 Customer 看到"没有权限"，不发 Admin 请求。

- **Check**：P6 的 Admin 浏览器测试通过，375 px 宽能用。

### P6-F8-T2

**`ui-web`：My trips 还车后显示最终金额（含晚还费）。** P5 留下的缺口。

- **Check**：P6 的对应测试通过。

### P6-F9-T1

**`2python`：每小时对账，放掉孤儿 hold（D8）。**

- booking-service 发起：问 fleet 要超过 10 分钟的订单 hold，和自己的有效订单（按 `hold_key`）对比，多出来的放掉。停用的 hold 不碰。一轮有时间上限。
- **Check**：单元测试：孤儿被放掉；10 分钟以内的、有效订单的、停用的都还在；fleet 不通时这一轮记 ERROR，下一轮再来。

### P6-F9-T2

**`1java`：同 F9-T1。**

- **Check**：同 F9-T1。

### P6-F10-T1

**收尾：parity、两个 probe、文档。**

- `parity.py` 加 P6 的步骤，零差异。新 probe：并发按级别订；改日期和取消同时来（没有缺的 hold，也没有多的）。
- `README.md`、`AGENTS.md`、`docs/architecture.md` 同步新的环境变量和 RPC。
- **Check**：`python scripts/verify.py phase P6`、`STACK=java python scripts/verify.py phase P6`、`python scripts/probes/parity.py` 都是 0。

### 8.3 F0-T1 定稿时补的细节

- **锁定**：`contracts/**` 和 `tests/acceptance/P6/**` 从 F0-T1 的提交起不许改；`2python` 的 schema 已经和合同一致，还没做的操作返回"not implemented"的错误，每个任务换掉自己的那几个。
- **错误码**（规则写在两个 `.graphqls` 文件头）：fleet 加 `INVALID_VEHICLE`、`INVALID_LOCATION`、`INVALID_RATE`、`VEHICLE_NOT_FOUND`、`LOCATION_NOT_FOUND`、`LOCATION_CODE_TAKEN`、`VEHICLE_HAS_BOOKINGS`、`MAINTENANCE_CONFLICT`；booking 加 `CLASS_UNAVAILABLE`、`CANNOT_CHANGE`、`INVALID_SWAP`。
- **营业时间的文字**：1 到 200 个字符，规则和个人资料的文字一样（去掉两头空格，不许换行和控制字符）；不解析，只显示；空 = 不知道，页面不显示这一行。
- **停用冲突怎么列出确认号（D4）**：`vehicle_holds` 加一列 `confirmation_code`，booking 占车时一起送过去。确认号撞了要重抽时，用同一个 key 再调一次 `CreateHold`，fleet 更新这一列。P6 以前的旧 hold 没有这一列，错误里列它的订单 id。fleet 因此不用反过来调 booking。
- **hold 的 key**：换日期和换车时是 `<订单 id>#<随机>`，每次尝试都新抽一个，**不是** Plan 4 写的 `#2`、`#3`。原因：同一个改日期请求同时来两次，两次都会算出 `#2`；输的那次放掉 `#2`，赢的订单就没有 hold 了，别人能订走。验收测试 `test_the_same_change_sent_twice_at_once_keeps_its_hold` 盯着这一条。
- **哪些订单是"有效订单"**：`CONFIRMED` 和 `ACTIVE`。对账（F9）也会放掉 `COMPLETED` 订单的 hold：提前还的车最多一小时后能再订。
- **`quoteChange`**：Plan 4 没写，为了 F6-T3 "先显示新旧价格再确认"加的；价格规则只留在服务端一处。
- **按级别订的单改日期**：留在同一辆车上（Plan 的 `VEHICLE_UNAVAILABLE`），不自动换到同级别的另一辆。
- **同级别的车挑哪辆**：在用的、整段有空的里 id 最小的；`classOffers.example`、`quoteClass.vehicle` 和真正占的是同一个规则。
- **测试怎么避开撞日期**：P6 的每个测试用 Admin 接口建自己的门店和车，日期固定。
- **`verify.py phase P6`** 在 Staff 之外再注册一个账号，用 `SEED_ADMIN_EMAIL` 重启 user-service。
- **路由**：`#/admin`；`#/classes/<门店 id>/<级别>?pickupAt=<ISO>&returnAt=<ISO>`；找车页的筛选、日期和排序放在 `#/?…` 的参数里（参数名由实现者定，测试只看刷新后还在）。
- **界面的 data-testid（P6 新增）**：

| 页面 | `data-testid` | 说明 |
|---|---|---|
| 找车 | `seats-select`、`transmission-select`、`sort-select` | 值：座位 `''` `4` `5` `7` `8`；变速箱显示 `Automatic` / `Manual`；排序 `''` `PRICE_ASC` `PRICE_DESC` |
| 找车 | `class-offer`，里面 `class-offer-name`、`class-offer-example`、`class-offer-rate` | 选了门店和两个时间才有；点卡片进级别页；`Toyota Camry or similar` |
| 车的详情 | `detail-hours` | 营业时间；不知道就没有这个元素 |
| 级别页 | `class-name`、`class-example` | 其余沿用详情页的：`detail-location`、`detail-dates`、`detail-error`、`quote-*`、`reserve-*`、`confirmation-*` |
| My trips | `change-button`、`change-pickup`、`change-return`、`change-check`、`change-old-total`、`change-new-total`、`change-confirm`、`change-error` | `change-check` 取新价格；改了日期，`change-confirm` 就消失，要重新取价格 |
| My trips | `trip-late-fee`、`trip-final-total` | 还车后才有 |
| My trips | `trip-vehicle`（已有） | 按级别订、还没交车的显示 `Midsize or similar`，交车后显示具体的车 |
| 柜台 | `staff-vehicle`、`staff-swap` | `staff-swap` 是 `<select>`，值是车的 id，`''` = 不换；只有按级别订、还没交车的单有 |
| 导航 | `nav-admin` | 只有 Admin 有 |
| Admin | `admin-forbidden`、`admin-error` | 没有权限；最近一次操作为什么失败（停用冲突要列出确认号） |
| Admin 车 | `admin-vehicle-row`，里面 `admin-vehicle-state`（`In use` / `Retired`）、`admin-vehicle-edit`、`admin-vehicle-retire`、`admin-vehicle-restore` | 行里显示车名和自己的价 `$62.50/day` |
| Admin 车的表单 | `admin-vehicle-make`、`-model`、`-year`、`-class`、`-seats`、`-transmission`、`-rate`、`-location`、`-save` | 价格按美元填，编辑时显示 `50.00`；同一个表单用来加和改 |
| Admin 门店 | `admin-location-row`、`admin-location-edit`；表单 `admin-location-code`、`-name`、`-city`、`-state`、`-hours`、`-save` | |
| Admin 定价 | `admin-rate-location`、`admin-rate-class`、`admin-rate-amount`、`admin-rate-save`；`admin-rate-row`，里面 `admin-rate-clear` | 行里有门店 code 和价格 |
| Admin 停用 | `admin-maintenance-vehicle`（值是车的 id）、`admin-maintenance-start`、`admin-maintenance-end`、`admin-maintenance-save`；`admin-maintenance-row`，里面 `admin-maintenance-end-now` | |

### 8.4 等用户定的决策卡（2026-12-15，评审 #13 第 3 条，以及 P7 的一处冲突）

**卡 P6-C1：下单前价格变了，怎么办？**（评审 #13 第 3 条）客户看着旧价点 Reserve 时，Admin 刚改了日租价；现在按新价下单，客户到确认页才看到。

| 选项 | 做法 | 代价 |
|---|---|---|
| A（推荐） | `createReservation`、`createClassReservation`、`changeReservation` 加一个可选参数 `expectedTotalCents`；服务端算出的总价不同就不下单，答 `PRICE_CHANGED` 和新总价；页面显示新价，请客户再确认 | 改合同（只加不改）；两个 stack 加界面，约 1 个任务 |
| B | 只改页面：点 Reserve 时先重新报价，不同就提示 | 不改合同；两次请求之间还有很小的空档 |
| C | 不改 | 客户可能付比看到的多的钱 |

P7 开始真的扣款，所以最好在 P7 的 F5 以前定。

**卡 P7-C1：月租折扣和 P1 的锁定测试冲突。** 已批准的 P7 D3（满 7 天 -10%，满 28 天 -20%）让 30 天的报价变便宜；P1 的锁定测试 `test_quote_follows_the_formula` 有一个 30 天的例子，要求没有折扣。两边不能同时成立。

| 选项 | 做法 | 代价 |
|---|---|---|
| A（推荐） | 用户同意把那个例子从 `30 * DAY` 改成 `6 * DAY`；30 天的算法由 P7 的折扣测试检查 | 改一个锁定测试里的一个数 |
| B | 去掉折扣，或只给一周以上、但不动 30 天 | 推翻 D3 |

定下来以前 P7-F2 是 `blocked`，P7 别的任务不受影响。

**卡 PR13-4：按级别占车时，要不要把当时的日租价和占用一起存？**（评审 #13 第 2 轮第 4 条，2026-12-16 已复现）合同说 `CreateClassHold` 可以用同一个 `reservation_id` 重试。现在重试答的是同一辆车，但价格重新算：Admin 中途改了级别价就答新价；这个级别的车全下架了就答 0。**今天没有客户会碰到**：`booking` 每次下单都用新的 id，没收到回答就放掉占用，从不重试这个调用。

| 选项 | 做法 | 代价 |
|---|---|---|
| A（推荐） | `vehicle_holds` 加两个可空的列：占车时的日租价和机场费；重试照着答。旧的占用没有值，还按现在的算法 | 改存的数据（只加列，启动时自动加）；两个 stack，约半个任务 |
| B | 不加列；级别里没有在用的车时，答占着的那辆车自己的价 | 不会再答 0，但价格仍可能和第一次不同，合同没有完全做到 |
| C | 不改代码；在 `fleet.proto` 写明重试答的是现在的价 | 改合同的注释；以后谁加重试就可能收错钱 |

**已定：A**（用户，2026-12-24）。两个 stack 都已实现（Fix #13: finding 4）。

**评审 #13 第 6 条（订单记住取车门店）不用另外定**：已批准的 P7（异地还车）本来就要在订单上存取车和还车门店，"我的行程"改用它。

## 9. 给实现者的风险清单

- **Strawberry 的字段名**：Python 里写 `daily_rate_cents`，默认会自动变成 `dailyRateCents`；`ID` 类型用 `strawberry.ID`。验收测试会用 introspection 逐字段对照 contract，包括可空性和参数。
- **Strawberry Federation 的 `@link` 版本**：contract 写的是 v2.3，`strawberry.federation.Schema(enable_federation_2=True)` 生成的版本可能不同。验收测试只要求 SDL 里有 `@key`，不比版本号。
- **`aiosqlite` 和内存库**：内存 SQLite 每个连接是一个新库。单元测试要么用 `StaticPool`，要么用临时文件。
- **Windows 上起子进程**：`npm` 实际是 `npm.cmd`，必须用 `shutil.which` 找到完整路径；停进程用 `terminate()`，Vite 的子进程可能要整棵进程树一起停。
- **Playwright 的版本**：根目录 `package.json` 锁在 `1.63.0`。你自己的机器第一次要运行 `npx playwright install chromium`。
- **SQLite 的 `BEGIN IMMEDIATE`（P1-1）**：SQLAlchemy 默认让驱动自己发 `BEGIN`，而且是延迟的。要按 SQLAlchemy 文档 "Serializable isolation / Savepoints / Transactional DDL" 一节的办法：`connect` 事件里把 `isolation_level` 设成 `None`，`begin` 事件里自己发 `BEGIN IMMEDIATE`。`aiosqlite` 下事件挂在 `engine.sync_engine` 上。
- **gRPC 生成代码的 import（P1-2）**：`protoc` 生成的 `fleet_pb2_grpc.py` 里写的是 `from fleet.v1 import fleet_pb2`，放进 `sequoia_proto` 包之后要改成包内的路径。
- **Strawberry 的 `resolvable: false`（P1-3）**：`@strawberry.federation.type(keys=[Key(fields="id", resolvable=False)])`。
- **GraphQL error 的 `extensions`（P1-3）**：抛 `graphql.GraphQLError(message, extensions={"code": ...})`；Strawberry 默认会把它原样放进响应。
- **Hive Gateway 的启动时间（P1-4）**：冷启动要几秒，`dev.py` 现有的 30 秒等待够用。Windows 上 `npx` 是 `npx.cmd`，用 `shutil.which`。

## 10. P7 价格和付款

目标、验收和决策卡见 [P7 Plan](proposals/P7%20Plan.md)（2026-12-15 用户批准，所有卡都选推荐项；收件箱 17:15）。**两个 stack 一起做**，同一套验收测试。

- **什么时候开工**：P6 合并后，从 `main` 开新 lane `claude/p7-f1-pricing`。在那之前不写 P7 代码。
- **通用约定**：和 8.2 一样：接口和表只加不改；合同和验收测试只在 F0-T1 改；任何逐条处理的操作都有时间上限；每个实现任务还要 `verify.py phase P6` 仍然全过。

### P7-F0-T1

**Planner: contracts (booking, fleet, payment.proto), locked tests/acceptance/P7, testids**（`tier: hard`）

- 按 Plan 第 4 节改合同；新的 `payment/v1/payment.proto`；错误码（`INVALID_OPTION`、刷卡被拒和超时各一个）；三张测试卡的代号（D7）；Plan 第 3 节每条验收至少一条测试。细节写进本节末尾的表。P0 到 P6 的锁定测试不改。
- **Check**：`verify.py logic`；`verify.py phase P6` 仍然全过。

### P7-F0-T2

**2python payment-service skeleton: ports, ledger table, /healthz, dev.py**

- HTTP 9086、gRPC 50065，自己的 `payment.db`，一张只追加的表 `ledger_entries`。`dev.py`、`verify.py`、`README.md`、`docs/architecture.md` 的端口表一起改。
- **Check**：单元测试；本地栈能起来。

### P7-F0-T3

**1java payment-service skeleton: the same**

- 同 F0-T2，HTTP 8086、gRPC 50055，表结构逐列一致。
- **Check**：同 F0-T2。

### P7-F1-T1

**2python line items and airport fee**

- `lineItems` 的和等于 `totalCents`；下单时存下来；旧字段在没有新收费时逐分相同；`locations.airport_fee_cents` 默认 0（D2）；税 = 全部分项（折扣后）× 8.25%（D6）。
- **Check**：P7 的分项测试；P1 的不变。

### P7-F1-T2

**1java line items and airport fee: the same**

- 同 F1-T1。
- **Check**：同 F1-T1，`STACK=java`。

### P7-F2-T1

**2python weekly and monthly discounts, shared vectors**

- 满 7 天整单租金 -10%，满 28 天 -20%（D3），整数运算、四舍五入到分。样例文件由 `2python` 生成，`1java` 读。
- **Check**：样例逐条；P7 的折扣测试。

### P7-F2-T2

**1java discounts: the same vectors**

- 同 F2-T1。
- **Check**：同 F2-T1，`STACK=java`。

### P7-F3-T1

**2python options**

- 保险、儿童座椅、额外驾驶人：每天单价、数量上限；未知或超量 `INVALID_OPTION`；改日期后按新天数重算。
- **Check**：P7 的选项测试。

### P7-F3-T2

**1java options: the same**

- 同 F3-T1。
- **Check**：同 F3-T1，`STACK=java`。

### P7-F4-T1

**2python one-way rentals**（`tier: hard`）

- 报价和订单带还车门店；还车时 fleet 把车搬到新门店；这辆车后面有订单就不许异地还（D4）；搬车和查 hold 在同一个写事务里。
- **Check**：P7 的异地还车测试，包括并发。

### P7-F4-T2

**1java one-way rentals: the same**（`tier: hard`）

- 同 F4-T1。
- **Check**：同 F4-T1，`STACK=java`。

### P7-F5-T1

**2python payment-service: Authorize, Capture, Void, ListEntries**（`tier: hard`）

- 每个写操作带 `idempotency_key`，唯一约束裁决；同一个 key 并发 20 次只有一条，20 次回答相同；超出预授权的部分另记 `CHARGE`（D5）。
- **Check**：单元测试：并发、重发、被拒、超时卡。

### P7-F5-T2

**1java payment-service: the same**（`tier: hard`）

- 同 F5-T1。
- **Check**：同 F5-T1。

### P7-F5-T3

**2python booking: authorize, capture and void along the reservation**（`tier: hard`）

- 下单：占车 → 预授权 → 写订单；还车扣款；取消和 `NO_SHOW` 释放；改日期在 P6 的三步里插授权（Plan 第 8 节）。payment 停掉时下单失败且不占车，还车成功并记 `payment_pending`。
- **Check**：P7 的付款测试；单元测试停在每一步之后。

### P7-F5-T4

**1java booking: the same**（`tier: hard`）

- 同 F5-T3。
- **Check**：同 F5-T3，`STACK=java`。

### P7-F5-T5

**2python background: late captures within a minute, orphan authorizations voided hourly**

- 补扣每分钟一次；孤儿预授权并进 P6 的每小时对账；都有时间上限。
- **Check**：单元测试：payment 恢复后补扣；孤儿被释放，有效的还在。

### P7-F5-T6

**1java background: the same**

- 同 F5-T5。
- **Check**：同 F5-T5。

### P7-F6-T1

**ui-web: options, drop-off location, line items**

- 选选项和还车门店，看到每一项收费；Admin 页面能填机场费。375 px 能用。
- **Check**：P7 的浏览器测试里对应的几条。

### P7-F6-T2

**ui-web: test card at booking, payment steps in My trips**

- 选三张测试卡之一（永远不碰卡号，D7）；行程里看到预授权、扣款、释放的时间和金额。
- **Check**：P7 的浏览器测试里对应的几条。

### P7-F7-T1

**Phase exit: parity P7 steps, crash probe, ledger invariants, docs**

- 新 probe：下单的每一步后杀掉 booking，对账之后没有孤儿 hold 和孤儿预授权；每张订单的扣款等于 `finalTotalCents`，取消的是 0。
- **Check**：`verify.py phase P7` 两个 stack；`parity.py`；probe。

### 10.1 F0-T1 定稿时补的细节

- **锁定**：`contracts/**` 和 `tests/acceptance/P7/**` 从 F0-T1 的提交起不许改。`2python` 的 schema 已经和合同一致，还没做的字段和参数返回"not implemented"的错误，每个任务换掉自己的那几个；`1java` 的 schema 直接读合同文件。
- **错误码**（规则和顺序写在 `booking.graphqls` 文件头）：`INVALID_OPTION`、`LOCATION_NOT_FOUND`（还车门店不存在）、`PAYMENT_DECLINED`、`PAYMENT_TIMEOUT`。payment 连不上也是 `PAYMENT_TIMEOUT`：booking 分不清"没到"和"没回来"，处理也一样（作废那个 key，放车）。
- **固定的数字**（实现常量，改起来只动一处；合同里写明了）：保险每天 $15、最多 1；儿童座椅每天 $9、最多 3；额外驾驶人每天 $12、最多 3；异地费一次 $75；机场费每家门店 $0 到 $1000。
- **分项的顺序**：租金、折扣、选项（按 `rentalOptions` 的顺序）、异地费、机场费、税。为 0 的不列；租金和税总在。晚还费不在里面，还是 `lateFeeCents`。
- **折扣的舍入**：先算百分比、四舍五入到分，再取负。5005 × 7 的 10% 是 3503.5，折扣是 -3504。
- **改日期**：日租金、异地费、机场费是下单时的；天数、折扣、选项按新天数重算。
- **异地还车的规则（D4）两个方向都要管**：这辆车后面有订单或停用，就不能异地还；反过来，异地的单在还车之前，后面什么都不能订。做法：有还车门店的 hold 在查重叠时当作没有结束时间；还车时 `MoveVehicle` 把车搬到新门店，并让这个 hold 恢复成普通的。
  - `MoveVehicle` 只认 hold 的 key，重复调用没有作用，所以还车后 fleet 没回答可以一直重试。没搬成之前，每小时的对账**不许**放掉这个 hold。
  - `CreateHold.location_id`：报价时车在哪家店。报价和占车之间车可能刚被搬走，不一致就当 `VEHICLE_UNAVAILABLE`。
- **卡 P6-C1（价格变了）**：三个写操作加可选的 `expectedTotalCents`；不同就答 `PRICE_CHANGED`，新总价在 `extensions.totalCents`，什么都不占。实现在 F1-T1、F1-T2（两个 stack）和 F6-T1（页面：`reserve-error` 说价格变了，报价刷新成新价，再点一次才下单；改日期的表单同样）。
- **订单自己记取车门店**：`pickup_location_id`。异地还车后车在别处，旧行程不能跟着变。P7 以前的订单是 `null`，页面退回去用车现在的门店。
- **账本比 Plan 4 多一列 `authorization_key`**：`CAPTURE` 和 `VOID` 指向同一笔预授权，一个部分唯一索引保证最多结束一次。**比 Plan 多一个 RPC `ListOpenAuthorizations`**：F5-T5 的每小时对账要知道哪些预授权还开着。
- **作废先到**：记一行金额 0 的 `VOID`，之后同一个 key 的预授权被拒。`ListEntries` 和页面不显示金额 0 的行。
- **P7 以前的订单**没有预授权：还车时整笔记成 `CHARGE`。
- **测试里的付款**：`paymentMethod` 不填 = `TEST_APPROVED`，所以 P1 到 P6 的锁定测试不用改。payment 停掉的情形黑盒测不了，由 F5-T3 到 T6 的单元测试和 F7-T1 的 probe 管。
- **`test_ledger_grpc.py` 直接打 gRPC**（python `50065`，java `50055`，可用 `PAYMENT_GRPC_TARGET` 改）：没有 GraphQL 操作能让客户重发同一个 key。
- **界面的 data-testid（P7 新增）**：

| 页面 | `data-testid` | 说明 |
|---|---|---|
| 车的详情、级别页 | `option-INSURANCE`、`option-CHILD_SEAT`、`option-EXTRA_DRIVER` | `<select>`，值 `0` 到上限 |
| 车的详情、级别页 | `dropoff-select` | 值是门店 id，`''` = 还到取车的店；选项文字同 `location-select`：`Tyler (CODE)` |
| 车的详情、级别页 | `quote-item-name`、`quote-item-amount` | 每个分项一对，按合同的顺序：`Rental`、`Weekly discount`、`Monthly discount`、选项名（多于一个时 `Child seat × 2`）、`One-way fee`、`Airport fee`、`Tax`；折扣显示 `-$35.00`。旧的 `quote-*` 留着 |
| 车的详情、级别页 | `payment-method` | 值是 `PaymentMethod`，默认 `TEST_APPROVED` |
| 车的详情、级别页 | `reserve-error`（已有） | 被拒：`declined`；没有回答：说明银行没回答；异地还车订不了：说明换个还车门店试试 |
| My trips | `trip-details` | 展开和收起下面这些 |
| My trips | `trip-item-name`、`trip-item-amount` | 同 `quote-item-*` |
| My trips | `trip-payment-name`、`trip-payment-amount`、`trip-payment-time` | `Authorized`、`Captured`、`Charged`、`Released` |
| My trips | `trip-location`（已有）、`trip-dropoff` | 取车门店；`trip-dropoff` 只有异地还车才有，不用展开就能看到 |
| Admin 门店 | `admin-location-fee` | 美元，编辑时显示 `12.50`；行里收费的才显示 |

## 11. P9 车主的车

目标、验收和决策卡见 [P9 Plan](proposals/P9%20Plan.md)（2026-12-15 用户批准，所有卡都选推荐项；收件箱 17:15）。**两个 stack 一起做**，同一套验收测试。

- **什么时候开工**：P7 合并后，从 `main` 开新 lane `claude/p9-f1-hosts`。在那之前不写 P9 代码。
- **通用约定**：和 8.2 一样：接口和表只加不改；合同和验收测试只在 F0-T1 改；任何逐条处理的操作都有时间上限；每个实现任务还要 `verify.py phase P7` 仍然全过。
- **P8 没有批准**（要花钱）：P9、P10 不依赖它，按 `local` 做。

### P9-F0-T1

**Planner: contracts (fleet, booking, user, fleet.proto), locked tests/acceptance/P9, testids**（`tier: hard`）

- 按 Plan 第 4 节；状态加 `PENDING`、`DECLINED`、`EXPIRED`；错误码 `PROFILE_INCOMPLETE`、`OWN_VEHICLE`。不依赖 P8（没批准）。
- **Check**：`verify.py logic`；`verify.py phase P7` 仍然全过。

### P9-F1-T1

**2python listing a vehicle: list, update, retire one's own**

- 校验和 Admin 加车共用代码；别人的车是 `VEHICLE_NOT_FOUND`；有未来订单时不能改取车地点；没有手机号 `PROFILE_INCOMPLETE`；取车地点存成一行 location，`locations` 查询不返回它（D1）。
- **Check**：P9 的挂车测试。

### P9-F1-T2

**1java listing a vehicle: the same**

- 同 F1-T1。
- **Check**：同 F1-T1，`STACK=java`。

### P9-F2-T1

**2python calendar: blockDates, unblockDates**

- 默认可租（D2）；不可租是 `kind = OWNER_BLOCK` 的一条 hold，走同一个重叠检查；有订单的日子返回冲突的日期。
- **Check**：P9 的日历测试，包括并发。

### P9-F2-T2

**1java calendar: the same**

- 同 F2-T1。
- **Check**：同 F2-T1，`STACK=java`。

### P9-F3-T1

**2python mixed search: ownerType filter, public display name**

- 按级别订只分公司的车；级别定价不影响车主的车；邮箱和电话不公开。
- **Check**：P9 的搜索测试。

### P9-F3-T2

**1java mixed search: the same**

- 同 F3-T1。
- **Check**：同 F3-T1，`STACK=java`。

### P9-F4-T1

**2python PENDING requests: hold and authorization at the request**（`tier: hard`）

- 手动接受的车：下单就占车并预授权（D4），期限 24 小时或取车前 1 小时取早的（D3）；自动的直接 `CONFIRMED`；不能订自己的车；车主的车没有选项和异地还车（D8）。
- **Check**：P9 的请求测试。

### P9-F4-T2

**1java PENDING requests: the same**（`tier: hard`）

- 同 F4-T1。
- **Check**：同 F4-T1，`STACK=java`。

### P9-F4-T3

**2python accept, decline, expire, host cancels**（`tier: hard`）

- 每一步是一条带条件的 UPDATE（Plan 第 2 节）；拒绝、超时、取消都释放预授权和车；车主能取消已确认的订单（D7）。
- **Check**：P9 的并发测试：50 次恰好一个赢。

### P9-F4-T4

**1java accept, decline, expire, host cancels: the same**（`tier: hard`）

- 同 F4-T3。
- **Check**：同 F4-T3，`STACK=java`。

### P9-F5-T1

**2python hand-over by the host**

- 车主只能操作自己车的订单，规则和柜台相同；Staff 操作不了（D5）。
- **Check**：P9 的交车测试。

### P9-F5-T2

**1java hand-over by the host: the same**

- 同 F5-T1。
- **Check**：同 F5-T1，`STACK=java`。

### P9-F6-T1

**ui-web: host pages (my vehicles, calendar, requests, hand-over)**

- 两个账号走一遍的车主那一半。375 px 能用。
- **Check**：P9 的浏览器测试。

### P9-F6-T2

**ui-web: guest side (whose vehicle, waiting for the host)**

- 卡片写明是谁的车；等待时显示最晚到几点。
- **Check**：P9 的浏览器测试。

### P9-F7-T1

**Phase exit: parity P9 steps, accept against cancel probe, docs**

- **Check**：`verify.py phase P9` 两个 stack；`parity.py`；probe。

### 11.1 界面的 `data-testid`（P9 新增，P9-F0-T1）

锁定测试 `tests/acceptance/P9/hosts.acceptance.spec.ts` 用到的。状态的文字在 P5 的基础上加：`Pending`、`Declined`、`Expired`（`trip-status`、`host-request-status` 一样）。

| testid | 元素 | 文字格式 |
|---|---|---|
| `nav-host` | 页头，登录后才有 | 链接 `Host`，去 `#/host` |
| `host-make`、`host-model`、`host-year`、`host-seats`、`host-city`、`host-state`、`host-address` | `#/host` 的挂车表单 | 输入框 |
| `host-class`、`host-transmission` | 同上 | `<select>`，值是枚举名 |
| `host-rate` | 同上 | 日租金，美元，如 `40.00` |
| `host-instant` | 同上 | 复选框，默认勾上（自动接受） |
| `host-submit` | 同上 | 按钮；成功后表单清空，新车出现在 `host-vehicle` 里 |
| `host-error` | 同上，失败时 | `PROFILE_INCOMPLETE`：`Add your name and phone number in your account first.`；其他：`Could not list the vehicle. Please try again.` |
| `host-vehicle` | 自己的每辆车（`myVehicles`）一行 | 里面有 `host-vehicle-name`（`2022 Honda Civic`）、`host-vehicle-retire`（按钮 `Retire`，下架后不显示）、`host-vehicle-retired`（下架后显示 `Retired`） |
| `host-request` | 自己车上的每张订单（`hostReservations`）一行 | 文字里有确认号；里面有 `host-request-status`、`host-request-guest`（客人的 displayName） |
| `host-accept`、`host-decline` | `host-request` 里，`PENDING` 时 | 按钮 `Accept`、`Decline` |
| `host-odometer`、`host-fuel`、`host-pickup`、`host-return` | `host-request` 里，`CONFIRMED`（取车）或 `ACTIVE`（还车）时 | 和 `staff-odometer` 等相同；`host-fuel` 是 `<select>` |
| `owner-filter` | 找车页 | `<select>`：`All`（值空）、`Company`（`COMPANY`）、`Hosts`（`HOST`） |
| `vehicle-owner` | 每张 `vehicle-card` 里 | 公司的车 `Sequoia Drive`；车主的车 `Hosted by Avery`（displayName） |
| `confirmation-expires` | 下单成功后，`PENDING` 时 | 车主最晚什么时候回复（格式自定，含数字）；此时 `confirmation-status` 是 `Waiting for the host` |
| `trip-address` | `trip-row` 里，车主的车，`CONFIRMED`、`ACTIVE`、`COMPLETED` 时 | 详细地址；其他时候没有这个元素 |

## 12. P10 评价和收入

目标、验收和决策卡见 [P10 Plan](proposals/P10%20Plan.md)（2026-12-15 用户批准，所有卡都选推荐项；收件箱 17:15）。**两个 stack 一起做**，同一套验收测试。

- **什么时候开工**：P9 合并后，从 `main` 开新 lane `claude/p10-f1-reviews`。在那之前不写 P10 代码。
- **通用约定**：和 8.2 一样：接口和表只加不改；合同和验收测试只在 F0-T1 改；任何逐条处理的操作都有时间上限；每个实现任务还要 `verify.py phase P9` 仍然全过。

### 12.1 界面的 `data-testid`（P10 新增，P10-F0-T1）

锁定测试 `tests/acceptance/P10/reviews.acceptance.spec.ts` 用到的。

| testid | 元素 | 文字格式 |
|---|---|---|
| `vehicle-rating` | 每张 `vehicle-card` 里，和详情页 | 有公开评价：`4.0 (1)`（一位小数，括号里是条数）；没有：`New` |
| `review-stars` | `trip-row` 里（客人）和 `host-request` 里（车主），`COMPLETED`、还没写过、14 天内 | `<select>`，值 `1` 到 `5` |
| `review-text`、`review-submit` | 同上 | 文本框；按钮 `Submit review`。成功后这三个不再显示 |
| `review-waiting` | 同上，自己写了、还没公开时 | `Your review is shown once the other side writes theirs.` |
| `review` | `trip-row`、`host-request` 和详情页里，每条公开评价一个 | 里面有 `review-stars-shown`（如 `★ 4`）、`review-text-shown`、`review-author`（displayName） |
| `guest-rating` | `host-request` 里 | 客人的平均分 `4.0`；还没有：`New` |
| `nav-earnings` | 页头，登录后才有 | 链接 `Earnings`，去 `#/earnings` |
| `earning-row` | `#/earnings`，每个还车的订单一行，新的在前 | 文字里有确认号；里面有 `earning-base`、`earning-fee`、`earning-net`（`$80.06` 格式） |
| `earning-total` | `#/earnings` | 所有行 `earning-net` 的合计，同格式 |

### P10-F0-T1

**Planner: contracts (booking, payment.proto), locked tests/acceptance/P10, testids**（`tier: hard`）

- 按 Plan 第 4 节；booking 给 `Vehicle` 加评分字段，supergraph 要能组出来。
- **Check**：`verify.py logic`；`verify.py phase P9` 仍然全过。

### P10-F1-T1

**2python submitReview, double blind**

- 只有 `COMPLETED` 能评；每方一次，唯一约束裁决；双方都写完或还车 14 天后才公开（D1、D5），读的时候判断；不能改，Admin 能隐藏（D4）。
- **Check**：P10 的评价测试。

### P10-F1-T2

**1java submitReview: the same**

- 同 F1-T1。
- **Check**：同 F1-T1，`STACK=java`。

### P10-F2-T1

**2python ratings on Vehicle**

- 只算已公开的；20 辆车一条 `GROUP BY`，不是 20 次（D6）。
- **Check**：P10 的评分测试；单元测试数查询次数。

### P10-F2-T2

**1java ratings on Vehicle: the same**

- 同 F2-T1。
- **Check**：同 F2-T1，`STACK=java`。

### P10-F3-T1

**2python guest rating for the host who got the request**

- 别人看不到。
- **Check**：P10 的对应测试。

### P10-F3-T2

**1java guest rating: the same**

- 同 F3-T1。
- **Check**：同 F3-T1，`STACK=java`。

### P10-F4-T1

**2python host earnings in the ledger**（`tier: hard`）

- 扣款的同一个事务里写 `HOST_EARNING` 和 `PLATFORM_FEE`；抽成 20% 可配置，当时定死（D2）；基数是税前租金加晚还费（D3）；抽成先舍入，收入用减法。
- **Check**：P10 的收入测试；账本不变量。

### P10-F4-T2

**1java host earnings: the same**（`tier: hard`）

- 同 F4-T1。
- **Check**：同 F4-T1，`STACK=java`。

### P10-F5-T1

**ui-web: reviews and ratings**

- 没有评价时显示 `New`。375 px 能用。
- **Check**：P10 的浏览器测试。

### P10-F5-T2

**ui-web: earnings page**

- 每个行程的收入、抽成，每月合计。
- **Check**：P10 的浏览器测试。

### P10-F6-T1

**Phase exit: parity P10 steps, ledger invariant, docs**

- **Check**：`verify.py phase P10` 两个 stack；`parity.py`。

## 13. P8 前半：Postgres、Redis、镜像

目标、验收和决策卡见 [P8 Plan](proposals/P8%20Plan.md)。**用户 2027-01-01 只批了 P8-F1 和 P8-F2**（收件箱 00:10：N1 = A、N2 = A、N3 = A），D1 到 D8 取推荐项。P8-F3（AWS）、P8-F4（GCP）没批：不写任务，不写代码，不 `apply`。

- **一句话**：同一份业务代码，数据放进真的 Postgres，限流计数放进真的 Redis，行为一点不变；再把每个服务装进镜像。不上云，不花钱。
- **顺序**：F0-T1 → F1-T1 → F1-T2 → F1-T3 → F1-T4（`2python` 先）；F1-T5、F1-T6（`1java`）；F1-T7、F1-T8（Redis）；F1-T9（CI）；F1-T10（出口，等卡 P8-L1）。F2 在 F1-T3 之后随时可以开始。
- **批准的依赖，只有这些**：Postgres 驱动（`asyncpg`、`org.postgresql:postgresql`）、Redis 客户端（`redis`、`spring-data-redis`）、Flyway（`flyway-core`、`flyway-database-postgresql`）、CI 里的容器。别的一律写卡、等。
- **通用约定**：和 8.2 一样（接口和表只加不改）；`local` 的默认仍是 SQLite + Local Cache，不带 `DB` 的每条命令和以前一样；合同不变；`tests/acceptance/**` 只有 F0-T1 动过，而且只加了 P8 目录。

### 13.1 Postgres 和 Redis 的约定（P8-F0-T1 定，锁定测试按它写）

**环境变量**

| 变量 | 值 | 谁设 |
|---|---|---|
| `DB` | `sqlite`（默认）或 `postgres` | 你；`dev.py`、`verify.py`、probes 读 |
| `PG_URL` | `postgresql://user:password@host:port/database`，默认 `postgresql://sequoia:sequoia@localhost:5432/postgres`；这个角色要能建库 | 你，或用默认；`DB=postgres` 时脚本导出给测试 |
| `REDIS_URL` | 默认 `redis://localhost:6379/15`；这个库只给限流用 | 同上 |
| `*_DB_URL` | `DB=postgres` 时脚本设成本次运行新建的库：python 是 `postgresql+asyncpg://…/<库名>`，java 是 `jdbc:postgresql://…/<库名>`（用户名和密码怎么给由实现定，但库名必须是路径） | 脚本 |
| `GATEWAY_RL_STORE` | 新值 `redis`；`DB=postgres` 时脚本设它 | 脚本 |

- 密码只在环境变量里，不打印，不写进文件；默认的 `sequoia:sequoia` 只是本机开发库的口令，不是密钥。
- `DB=postgres` 的每次运行：建四个新库 → Flyway 迁移 → 起服务 → 结束时删掉自己建的库。**只删自己建的。**
- `verify.py phase P<n>`（n ≥ 8）：`tests/acceptance/P8` 只在 `DB=postgres` 时跑。阶段出口要两种都绿。

**表**

- 每个服务一个库，表名、列名和今天 SQLite 里的一样。时间列是 `timestamp`（不带时区），存 UTC，和 SQLite 里的文本同一个意思。
- 建表只靠迁移文件（`flyway_schema_history` 在每个库里）；`local` 的 SQLite 照旧自己建表。
- `vehicle_holds` 在 Postgres 上多一列和一个约束：

```sql
order_id text GENERATED ALWAYS AS (split_part(reservation_id, '#', 1)) STORED,
EXCLUDE USING gist (
  vehicle_id WITH =,
  order_id   WITH <>,
  tsrange(start_at, CASE WHEN dropoff_location_id IS NULL THEN end_at END) WITH &&
) WHERE (kind <> 'OWNER_BLOCK')
```

- **订单是什么**：hold 的 key 里第一个 `#` 之前的部分（`fleet.proto` 的 "Holds (P6)"）。所以这一列是算出来的，两个 stack 都不用写它；只填 `vehicle_id, start_at, end_at, reservation_id, kind` 的 `INSERT` 必须能成功。
- **单程**：`dropoff_location_id` 不为空时区间没有上界，和 `holds.py` 的 `overlaps` 一个意思。
- **约束管不到、服务要自己管的**（P8-F1-T4、T6）：
  - 同一张订单的两次改期同时来：两条新 hold 是同一个 `order_id`，约束放行，服务必须只让一条成。
  - `OWNER_BLOCK` 不在约束里：封日子可以和维修重叠（今天的行为），所以“封日子”和“订车”同时来要靠服务排队。
  - 约束是兜底：多个副本、或者服务的检查有漏洞时，数据库自己拒绝。

**Redis**

- 检查和记录是一段 Lua，一步完成；每个 key 有过期时间。key 叫什么由实现定，两个 stack 用同一个脚本文件。

**等你定的卡**

| 卡 | 问题 | 选项 | 推荐 |
|---|---|---|---|
| P8-L1 | `tests/acceptance/conftest.py` 的 `set_time` 直接改 booking 的 SQLite 文件。P5、P6、P7、P9、P10 共 5 个测试文件用它，在 Postgres 上必然红 | A：给 `set_time` 加一个 Postgres 分支（只加；SQLite 那条路一个字不动；断言都不变）。B：`DB=postgres` 时不跑这些测试（出口变弱）。C：加一个只在 `local` 开的“改时间”内部接口（改服务，碰安全） | **A**。这是改锁定文件，按规则必须你点头；在你答之前只有 P8-F1-T10 被挡住 |

### P8-F0-T1

**Planner: P8-F1 and P8-F2 tasks, locked P8 tests**

- D1 到 D8 取推荐项；本节和 `tasks.json`；`tests/acceptance/P8/test_postgres_redis_api.py`（只加新文件）。
- 不改合同，不改 P0 到 P10 的测试，不写实现。
- **Check**：锁定测试现在是红的（12 条）；3 条约束测试在一个原型库上跑过是绿的。

### P8-F1-T1

**Migrations (Flyway) for the four databases, and `scripts/migrate.py`**

- `infra/db/migrations/<user|fleet|booking|payment>/V1__init.sql`：和今天 SQLite 里的表、列、唯一约束、索引一样；两个 stack 共用这一份（D5 = A）。
- `vehicle_holds` 按 13.1 加 `order_id` 和 exclusion constraint（`btree_gist`）。
- 跑迁移的是 Flyway：`1java` 里一个小模块（`flyway-core`、`flyway-database-postgresql`、`postgresql` 驱动，都在批准的清单里），`scripts/migrate.py` 调它。服务自己不建表、不迁移。
- 依赖只能是批准的那几样；要别的：写卡，等。
- **Check**：对一个空的 Postgres 跑两次 `python scripts/migrate.py`（第二次什么都不做）；P8 的三条约束测试和“时间列”测试对迁移出来的库通过；一条测试比较 SQLite 和 Postgres 两边的表和列。

### P8-F1-T2

**`DB=postgres` in dev.py, verify.py and the probes**

- 13.1 的环境变量：每次运行建四个新库、迁移、导出 `*_DB_URL`、`PG_URL`、`REDIS_URL`、`GATEWAY_RL_STORE=redis`；结束时只删自己建的库。
- `tests/acceptance/P8` 只在 `DB=postgres` 时跑；不带时打印一行说明，不算通过也不算失败。
- probes 里直接读 SQLite 的几处（`change_vs_cancel`、`crash_booking`、`parity`）改成一个公用的读写函数，两种库都行。**判断一条不改。**
- `infra/local/compose.yaml`（postgres:16、redis:7）给 PC；云端容器用发行版自带的 `postgresql` 和 `redis-server`。`AGENTS.md` 第 4 节、`README.md`、`memory.md` 同一个提交更新。
- **Check**：`DB=postgres python scripts/verify.py phase P8` 走到服务启动那一步（服务还不会 Postgres，所以在那里红）；`python scripts/verify.py phase P10` 不带 `DB` 时和以前一字不差地绿，且不跑 P8 目录；`test_verify_script.py`、`test_dev_script.py` 有新用例。

### P8-F1-T3

**2python: the four services start and answer on Postgres**

- 依赖 `asyncpg`。URL 是 Postgres 时不 `create_all`、不 `add_missing_columns`；表不在就启动失败，错误里说跑 `scripts/migrate.py`。种子数据照旧在 `locations` 为空时装。
- SQLite 专用的东西（`emit_own_begin`、`IMMEDIATE`、`drop_connection_on_failed_commit`）只在 SQLite 上挂。`[SWITCH: HOLD_LOCK]`、`[SWITCH: LOCK_WAIT]` 的注释保留并写明两边。
- 这一步只求单个请求对；并发是下一个任务。
- **Check**：`DB=postgres python scripts/verify.py phase P3 --api-only` 绿；P8 的“表在 Postgres”“各有各的库”“一张订单和它的 hold”三组测试绿；不带 `DB` 的 `verify.py` 仍然绿。

### P8-F1-T4

**2python: no double booking on Postgres, under concurrency**（`tier: hard`）

- **先列清单**：每一处靠“SQLite 同一时刻只有一个写者”才对的代码（`holds.py`、`catalogue.py`、`ledger.py`、booking 的 `counter.py`、`pending.py`、`changes.py`、`no_show.py`、`orphans.py`、`reviews.py`），写进任务的 notes，再逐处处理。
- 约束拒绝的那一行要变成和 SQLite 上一样的回答：`CreateHold` 是 `HoldOverlapError`，`CreateClassHold` 换下一辆车再试，维修是带订单号的冲突。
- **约束管不到的两件事**要服务自己排队（比如锁住 `vehicles` 的那一行）：同一张订单的两次改期同时来；车主封日子（`OWNER_BLOCK`）和订车同时来。见 13.1。
- probe 找到的竞争是要修的发现，不许放松 probe。
- **Check**：`DB=postgres` 下：P8 目录全绿（Redis 那条除外）；五个 probe（`concurrent_pickup`、`concurrent_class`、`change_vs_cancel`、`accept_vs_decline`、`crash_booking`）各连跑 3 次都是 exit 0；P1、P6、P9 里的并发测试绿。

### P8-F1-T5

**1java: the four services start and answer on Postgres**

- 依赖 `org.postgresql:postgresql`。和 P8-F1-T3 同样的规则：不自己建表，`SqliteDriver`、`SqliteColumns`、`schema.sql` 只在 SQLite 上用。
- `Vehicle.java` 上算价钱的 `@Formula` 和别的手写 SQL 要在两种库上都对。
- **Check**：`STACK=java DB=postgres python scripts/verify.py phase P3 --api-only` 绿；P8 的同三组测试绿；不带 `DB` 的 `STACK=java verify.py` 仍然绿。

### P8-F1-T6

**1java: no double booking on Postgres, under concurrency**（`tier: hard`）

- 照 P8-F1-T4 的清单逐处对应（`Holds.java`、`Changes.java`、`CommitBy.java` 等）；两边的回答要一致。
- JVM 冷启动慢十倍：probe 里杀服务的时机照 `memory.md` 的提醒。
- **Check**：和 P8-F1-T4 一样，`STACK=java`。

### P8-F1-T7

**2python: RedisCounterStore, one Lua script**

- 依赖 `redis`。检查和记录在一段 Lua 里，是一步；每个 key 都有过期时间（最长的窗口）。
- `GATEWAY_RL_STORE=redis` + `REDIS_URL`；`user-service` 的登录限流同样能用它。Redis 不通时的行为和 `LocalCacheCounterStore` 一样（放行、冷却期内不再等）。
- 脚本是一个文件，两个 stack 用同一份。
- **Check**：`ratelimit_contract.py` 的同一套契约测试对真的 Redis 通过；`DB=postgres` 下 P3 目录和 P8 的 Redis 测试绿。

### P8-F1-T8

**1java: RedisCounterStore, the same script**

- 依赖 `spring-data-redis`（及它带的客户端）。用 P8-F1-T7 的同一个脚本文件。
- **Check**：Java 的契约测试对真的 Redis 通过；`STACK=java DB=postgres` 下 P3 目录和 P8 的 Redis 测试绿。

### P8-F1-T9

**CI: both stacks on Postgres and Redis containers**

- `.github/workflows/verify.yml` 加一个 job：service containers `postgres:16`、`redis:7`，两个 stack，`DB=postgres python scripts/verify.py phase P10 --api-only`，只在 ubuntu。
- 原来的 `logic` job 不动。P3 的突发测试在慢机器上红过（`memory.md`）：在 CI 里红了就记下数字，不改测试。
- **Check**：PR 上新的 job 是绿的（`gh api repos/<owner>/<repo>/commits/<sha>/check-runs`）。

### P8-F1-T10

**F1 exit: everything on Postgres and Redis, both stacks; docs**

- **等卡 P8-L1**：P5 起的测试用 `conftest.set_time` 直接改 SQLite 文件，在 Postgres 上必然红。用户答了才能做完这一条。
- 文档：Design Doc 4.3 和 4.9、README、`AGENTS.md`、`memory.md`。自评写 `READY (self-check)`。
- **Check**：两个 stack：`DB=postgres python scripts/verify.py phase P10` 绿；五个 probe 和 `parity.py` 在 Postgres 上绿；不带 `DB` 的 `phase P10` 仍然绿。

### P8-F2-T1

**Images: the 2python services**

- 每个服务一个镜像（`api-gateway`、`user`、`fleet`、`booking`、`payment`）；非 root；配置全部来自环境变量；镜像里没有密钥，没有 `.data/`。
- 云端容器没有 Docker daemon：这一组任务的检查只能在 GitHub Actions 里跑。
- **Check**：CI 里构建每个镜像、起容器、`/healthz` 是 200、容器里的用户不是 root。

### P8-F2-T2

**Images: the 1java services**

- `bootJar` 的产物放进一个 JRE 21 的镜像；非 root。
- **Check**：同 P8-F2-T1，Java 的五个服务。

### P8-F2-T3

**Images: graphql-gateway and ui-web as static files**

- `ui-web` 先 `vite build`，再由一个静态文件服务器发；它连哪个入口在构建时或启动时给，不写死。
- 静态文件服务器用什么是一个新的依赖或基础镜像的选择：写卡，取推荐项前先看它算不算“新依赖”（算就等）。
- **Check**：CI 里两个镜像都能起；`ui-web` 的镜像不含 Vite 的开发服务器，首页是 200。

### P8-F2-T4

**F2 exit: CI builds every image and a stack from images answers**

- 镜像不推到任何仓库（推镜像是 P8-F3，没批）。文档和 `AGENTS.md` 第 4 节更新。
- **Check**：CI 的 job：用镜像加 Postgres、Redis 容器起一套（每个 stack 一次），`tests/e2e/test_smoke.py` 通过。
