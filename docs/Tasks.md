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
- [4. 给实现者的风险清单](#4-给实现者的风险清单)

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

设计在 [Design Doc](Design%20Doc.md) 第 4 节，先读它。依赖顺序：P1-1 → P1-2 → P1-3 → P1-4 → P1-5 → P1-6；P1-7 在 P1-4 之后任何时候。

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
| `date-error` | 找车页，还车不晚于取车时 | `Return must be after pickup.`；此时不请求后端，不显示任何 `vehicle-card`，也不显示 `error-state` |
| `vehicle-card` | 找车页 | 整张卡片可以点，进这辆车的详情页，带上当前的两个时间（没填就不带） |
| `detail-name` | 详情页 | `2024 Chevrolet Tahoe` |
| `detail-location` | 详情页 | `DFW Airport (DFW)` |
| `quote-days` | 详情页，有时间时 | `3 days`、`1 day` |
| `quote-subtotal`、`quote-tax`、`quote-total` | 详情页，有时间时 | 永远两位小数：`$345.00` |
| `quote-hint` | 详情页，URL 里没有时间时 | `Choose pickup and return times to see the price.`；此时没有 `reserve-button` |
| `reserve-button` | 详情页，报价取到之后 | 按钮 `Reserve` |
| `reserve-error` | 详情页，下单失败时 | `VEHICLE_UNAVAILABLE`：`This vehicle was just booked for these dates.`；其他：`Could not complete the reservation. Please try again.`。留在详情页 |
| `confirmation-code`、`confirmation-status`、`confirmation-total` | 下单成功后（同一页换成确认内容即可） | `SQ-7K3M9P`、`Confirmed`、`$373.46` |
| `trip-row` | 行程页，每个订单一行，新的在前 | |
| `trip-code`、`trip-vehicle`、`trip-dates`、`trip-status`、`trip-total` | 行内 | 确认号；`2024 Chevrolet Tahoe`；取车和还车时间（格式自定）；`Confirmed` 或 `Cancelled`；`$373.46` |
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

## 4. 给实现者的风险清单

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
