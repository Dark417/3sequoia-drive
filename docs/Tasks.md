# Sequoia Drive Tasks：P0、P1

> 把 Roadmap 的 P0（找车）和 P1（预订）拆成一个 task 一个 commit 的清单，给 implementer 照着做。
> 和 `.agents/state/tasks.json` 一致。P2 起开工时另拆。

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
- [6. 给实现者的风险清单](#6-给实现者的风险清单)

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

顺序：P3-1 → P3-2 → P3-3 → P3-4 → P3-5 → P3-6。界面到 P3-6 才改成连 `api-gateway`，所以之前每一步 P0 到 P2 的验收测试都保持通过。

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
| `reserve-error` | 预订（`createReservation`）收到 502 或 504 | `We could not confirm your reservation. Check My trips before trying again.`（`My trips` 链接到 `#/trips`；503 和其他错误不变） |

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

**修试用 `reports/playtest/261211-0133/Report.md` 的两个 S2：F1（伪造 `X-Forwarded-For` 绕过匿名限流）、F2（一个请求拖住 gateway 20 秒）。**

- **F1 伪造 `X-Forwarded-For` 绕过匿名限流**
  - 原因：uvicorn 默认开着 `--proxy-headers` 并信任 `127.0.0.1`，所以本机来的请求带 `X-Forwarded-For` 时 `request.client.host` 被改成 header 里的值；`api_gateway/ratelimit.py` 的 `client_key` 用的就是它。设计（Design Doc 4.9）说本地不认这个 header。
  - **先写会失败的检查**：`scripts/probes/xff_spoof.py`，`run(stack)` 的写法照 `scripts/probes/failover.py`（纯检查函数 + 单元测试，`verify.py` 在 `phase` ≥ 3 时调用，放在 failover 之后）。
    1. 在一个空闲端口另起一个 `api-gateway`：启动命令必须和 `dev.py` 起正式那个用的是同一段代码（把拼命令的地方抽成一个函数两边共用；这样以后有人去掉这个参数，检查会失败）。它连同一个 `local-cache`、同样的上游，但 `GATEWAY_RL_POLICY_FILE` 指向一个临时策略文件：`anonymous` 是 5 次 / 60 秒，其余照默认。
    2. 匿名连发 `{ __typename }`：前 5 个 200，第 6 个 429。
    3. 再发 20 个，每个带不同的 `X-Forwarded-For`（再加一个带 `Forwarded: for=...` 的）：必须全部 429。
    4. 停掉这个临时进程，删临时文件。任何一步不对就返回说明。
    - 匿名 key 是 `ip:<地址>`，会和正式 `api-gateway` 共用计数：临时进程用完后正式那个的匿名额度只少了几次，不影响别的测试；但为保险，这个检查放在所有验收测试之后跑。
  - **再修**：`api-gateway` 启动时关掉 proxy headers（`--no-proxy-headers`）。在共用的那个函数里加，并写一行注释说明为什么。其他服务不改。
  - `docs/Design Doc.md` 4.9 "本地的三条策略"下面那条 `X-Forwarded-For` 的说明补一句怎么保证的（这一处文档可以改）。
- **F2 一个 46 KB、2500 个别名的查询让一个 gateway 副本 100% CPU 约 20 秒**
  - Planner 已经在 `tests/acceptance/P3/test_edge_api.py` 末尾加了两条测试（`test_an_oversized_query_is_refused_quickly_and_others_are_still_served`、`test_the_queries_the_product_uses_still_pass`）。先跑一遍，看第一条失败。
  - 修：`graphql-gateway/gateway.config.ts` 打开 Hive Gateway 自带的 `maxTokens`（类型在 `node_modules/@graphql-hive/gateway/dist/index.d.ts`，先读它确认写法和默认值）。上限取 1000 个 token；界面最大的查询远小于它。不加新依赖。
  - `maxDepth` 不开：现在的 schema 没有环，深查询在校验阶段就被拒绝了；开了只会多一个要维护的数。
  - 整套已有测试里如果有查询超过 1000 token（比如一个请求里塞很多别名的登录测试），不要改测试：把上限调到刚好让它们通过的整数（并在 `notes` 里写明是哪个测试、多少 token），但 2500 个别名那条必须仍被拒绝。
  - 已知限制（写进 Design Doc 4.9 的"已知的限制"）：直接打 subgraph 端口仍然没有这个上限。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P3`。连跑两遍。

### P3-8

**修试用 `261211-0133` 的两个 S3：F5（`local-cache` 挂了登录限流就没了）、F6（预订时遇到 502 / 504 的提示）。**

- **F5**：`user-service` 的登录限流现在在 `local-cache` 不可用时直接放行。改成：`local-cache` 不可用时退回进程内计数（`InProcessCounterStore`），不是不计数。
  - 做法：一个包装的 store：先问 `local-cache`；它报不可用（不是"拒绝"）时，问进程内的那个，并记一条 ERROR（已有的那条日志即可，不要每个请求一条）。`local-cache` 恢复后回到它。只用在 `user_service.main.build_login_store`；`api-gateway` 的行为不变（仍然放行，设计如此）。
  - `LocalCacheCounterStore` 现在怎么表示"不可用"先读代码；需要的话加一个不改变现有行为的开关或子类，不要改 `api-gateway` 用到的默认行为。
  - 单元测试：假的 `local-cache` 一直报错时，第 11 次登录是 `RATE_LIMITED`；恢复后走 `local-cache`。
  - `docs/Design Doc.md` 4.9 "计数服务挂了"那一条补一句 `login` 的做法（这一处文档可以改）。
- **F6**：预订（`createReservation`）时 `api-gateway` 回 502 或 504：请求可能已经到了后端，订单可能已经建好。现在界面显示"Could not complete the reservation. Please try again."，客户再点一次会看到"刚被订走"。
  - 改成显示：`We could not confirm your reservation. Check My trips before trying again.`，其中 `My trips` 是到 `#/trips` 的链接。只在预订这一步、HTTP 状态是 502 或 504 时用这句；503（请求没发出去）和其他错误保持现在的文字。
  - `gql()` 抛的 `ApiError` 已经带 `status`（P3-6）；不够用就最小限度地补。
  - 测试：`tests/e2e/ui-errors.spec.ts` 加一条，用 `page.route` 让 `createReservation` 的请求回 504（GraphQL 形状的错误体，照 Tasks 5.2），断言这句文字和链接；再加一条 503 仍是原来的文字。`docs/Tasks.md` 5.3 的文字表加上这一行（这一处文档可以改）。
- 不做：F3（introspection 开着）和 F4（`HEAD /healthz`、503 没有 `Retry-After`、上游的 415 / 400 原样透传）。这两条记在 `PROGRESS.md` 的已知问题里，等用户决定。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P3`。

### P3-9

**修第二轮试用 `reports/playtest/261211-0208/Report.md` 的 N2（S2）和 N4（S3）。**

- **N2 一个请求用别名塞 70 个 `register`**：只占 1 次限流计数，却做了 70 次 argon2、建了 70 个账号，4 个并发就把 `user-service` 拖到 504。
  - **第一版做法（在 `user-service` 里按请求计数）行不通**，已作废：`graphql-gateway` 把 mutation 的每个根字段拆成单独一次 HTTP 调用发给 subgraph，subgraph 看不到"同一个请求"。见 `tasks.json` 里 P3-9 的 `notes`。
  - **现在的规则**（`contracts/README.md` "Gateway Rules"）：一个 mutation 操作最多 5 个根字段；超过就整个请求拒绝，一个字段都不执行，错误码 `TOO_MANY_MUTATIONS`。query 不受这条限制。
  - Planner 已经改了 contract 和 `tests/acceptance/P3/test_edge_api.py` 末尾的四条测试（并把原来 30 个 `login` 别名的那条改成 5 个）。先跑一遍，看 `test_a_mutation_with_more_than_five_fields_is_refused_as_a_whole` 和 `test_fragments_and_other_mutations_count_too` 失败。
  - 做法：在 `graphql-gateway/gateway.config.ts` 的 `plugins` 里加一条校验规则（graphql-js 的 `ValidationRule`，通过插件的 `onValidate` 加进去；先读 `node_modules/@graphql-hive/gateway-runtime/dist/index.d.ts` 和 envelop 的类型确认写法）。
    - 数的是操作的根 selection set 里的字段个数；片段展开（`...A`、内联片段）里的字段也算；同一个片段被引用多次就算多次。
    - 报错是一个 `GraphQLError`，`extensions.code` 为 `TOO_MANY_MUTATIONS`，文字 `A request may contain at most 5 mutations.`。错误必须原样到达客户端（确认没有被 masked errors 换成 "Unexpected error"）。
    - 规则本身写成一个单独的小文件（`graphql-gateway/max-mutations.ts` 或 `.mjs`），配一个不起服务的测试：用 graphql-js 的 `validate` 直接跑，覆盖 5 个通过、6 个拒绝、片段、内联片段、query 不受限、多个操作各算各的。测试用 Node 自带的 `node --test`，并让 `verify.py logic` 跑它（`graphql-gateway/package.json` 加 `test` script）。不加新依赖。
  - `docs/Design Doc.md` 4.9：在限流那一节补一小段"一个请求里塞很多操作"（token 上限 + mutation 上限各挡什么、为什么放在 `graphql-gateway` 而不是 `api-gateway` 或 subgraph）；"已知的限制"补两句：直接打 subgraph 端口不受这两条限制；1000 token 以内的查询仍可以让单个请求花到约 2 秒（第二轮 N1），真正的解法是按查询成本限流，留到以后（这几处文档可以改）。
- **N4 预订错误提示里的 `My trips` 链接是浏览器默认的蓝色**：错误提示框里的链接继承文字颜色、保留下划线。只改 CSS。起服务后截一张图自己看一眼。
- 不做：N1、N3（记进 `PROGRESS.md` 的已知问题）。
- 不改 `contracts/**` 和 `tests/acceptance/**`。
- **Check**：`python scripts/verify.py phase P3`。

### P3-10

**收尾：evaluator（`reports/eval/P3.md`）的 4 个不需要用户拍板的 S3。**

- **问题 1（N3）卡住的 `local-cache` 让每个请求多等 1 秒**：`LocalCacheCounterStore` 每次调用都等满 1 秒超时，不记得刚刚失败过。
  - 做法：在 `LocalCacheCounterStore` 里加一个最简单的断路器。一次调用失败（超时、连不上、坏响应）之后的 `retry_after_seconds`（默认 5 秒）内不再发请求，直接走"不可用"那条路（`fail_open=True` 放行，`fail_open=False` 抛 `CounterStoreUnavailable`）；过了这段时间放一个请求去试，成功就恢复。时钟可注入，单元测试不 sleep。
  - `FallbackCounterStore` 不用改，但要有单元测试证明：primary 断开期间计数在进程内继续，不每次都等超时。
  - 单元测试先写：失败一次后，第二次调用不发 HTTP；过了 `retry_after_seconds` 再发一次；成功后恢复正常；两种 `fail_open` 都覆盖。
  - 活的检查（自己跑一次，结果写进 commit message）：起栈，`kill -STOP` 掉 `local-cache`，通过 `:9080` 发 30 个 `{ __typename }`，第一个之后的 p95 小于 300 ms；`kill -CONT` 后限流恢复计数。
  - `docs/Design Doc.md` 4.9 "已知的限制" 里把 N3 那句改成现在的行为（断开期间最多每 5 秒有一个请求多等 1 秒；这段时间边缘不限流）。
- **问题 6 `PolicyProvider` 的绑定没有 `[SWITCH]` 标记**：`2python/api_gateway/main.py` 的 `build_edge()` 里给 `FilePolicyAdapter` 那一行加注释 `# [SWITCH: POLICY_SOURCE] file now; etcd|zookeeper adapters in P8`。只加标记，不加配置项（P8 再加）。
- **问题 9 `scripts/dev.py` 收到 SIGTERM 不停子进程**：`__main__` 里把 SIGTERM 变成和 Ctrl-C 一样的退出（例如 handler 里 `raise KeyboardInterrupt`，Windows 上没有的信号要跳过），让 `finally: stop_all()` 跑到。
  - 测试先写（`2python/tests/unit/test_dev_script.py`，没有就看现有的 dev 脚本测试放在哪）：不起真栈，用一个假的服务表（一两个 `python -m http.server` 之类的子进程）或者直接起 `dev.py` 的子进程都行，证明 SIGTERM 之后子进程都退出、端口释放。POSIX 上跑，Windows 上 skip 不算违规（这是单元测试里的平台判断，不是 `tests/acceptance`）。
- 问题 5（验收测试缺口）planner 已经补了：`test_six_logins_in_one_request_are_refused_and_cost_no_attempt`，现在就应该是通过的。
- 不做：问题 2、3、4、7、8（要用户决定，见 `PROGRESS.md`）。
- 不改 `contracts/**` 和 `tests/acceptance/**`。不加依赖。
- **Check**：`python scripts/verify.py phase P3`。

## 6. 给实现者的风险清单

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
