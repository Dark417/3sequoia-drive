# Sequoia Drive Tasks：P0

> 把 Roadmap 的 P0（找车）拆成一个 task 一个 commit 的清单，给 implementer 照着做。
> 和 `.agents/state/tasks.json` 一致。P1 起开工时另拆。

## Index

- [0. 通用约定](#0-通用约定)
- [1. 共享的形状](#1-共享的形状)
- [2. P0 找车](#2-p0-找车)
- [3. 给实现者的风险清单](#3-给实现者的风险清单)

---

## 0. 通用约定

- **每个 task**：一个 commit，commit message 以任务号开头；commit 前 `python scripts/verify.py` 通过。
- **代码规则**：最少的代码解决问题；不加没要求的功能；只用一次的东西不抽象。
- **不许改**：`contracts/**`、`tests/acceptance/**`。觉得它们错了，写进 `notes` 然后停。
- **依赖**：只用 [Design Doc](Design%20Doc.md) 6.2 清单里的。版本写下限（`>=`），不锁死。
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

- `2python/pyproject.toml`：项目名 `sequoia-drive-python`，`requires-python >= 3.11`，运行依赖和 `[project.optional-dependencies] dev` 按 Design Doc 6.2；包用 setuptools 自动发现（`fleet_service*`）；pytest 配置 `asyncio_mode = "auto"`。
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

## 3. 给实现者的风险清单

- **Strawberry 的字段名**：Python 里写 `daily_rate_cents`，默认会自动变成 `dailyRateCents`；`ID` 类型用 `strawberry.ID`。验收测试会用 introspection 逐字段对照 contract，包括可空性和参数。
- **Strawberry Federation 的 `@link` 版本**：contract 写的是 v2.3，`strawberry.federation.Schema(enable_federation_2=True)` 生成的版本可能不同。验收测试只要求 SDL 里有 `@key`，不比版本号。
- **`aiosqlite` 和内存库**：内存 SQLite 每个连接是一个新库。单元测试要么用 `StaticPool`，要么用临时文件。
- **Windows 上起子进程**：`npm` 实际是 `npm.cmd`，必须用 `shutil.which` 找到完整路径；停进程用 `terminate()`，Vite 的子进程可能要整棵进程树一起停。
- **Playwright 的版本**：根目录 `package.json` 锁在 `1.63.0`。你自己的机器第一次要运行 `npx playwright install chromium`。
