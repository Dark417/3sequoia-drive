# P8 Plan（提案）：上云

> 状态：**提案，等用户批准**（2026-12-15，Claude Code 云端会话写，收件箱 2026-12-15 12:20 第 6 条）。批准前不写任务、不写代码。
> 来源：[Roadmap](../Roadmap.md) 的 P8；`infra/aws/` 现在的 Terraform；[Design Doc](../Design%20Doc.md) 4.3、4.9。
> 价格是 2026-12-15 查的美东（us-east-1）标价，`infra/aws` 用的是 us-west-2。apply 之前用官方计算器再算一次。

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

- **一句话**：同一份业务代码，先跑在 AWS，再跑在 GCP。
- **P8-a**：ECS Fargate + Aurora + Redis。**P8-b**：Cloud Run + Cloud SQL + Memorystore。
- **不做**：生产环境、多区域、EKS / GKE、自动扩容调优。
- **每次花钱都先问你**：agent 只写代码和 `validate`，从不自己 `apply`。
- **和 P9 互不依赖**，顺序可以换。

## 2. 最容易做错的地方

**现有的 Terraform 只做过离线 validate，直接 apply 跑不起来。** 对照代码，我找到这些：

| 现在 | 问题 |
|---|---|
| 所有服务共用一个 task role，都指向 Aurora 主密码 | 违反"每个服务只拿自己的密钥"；booking 能改 fleet 的表 |
| 注入 `DB_HOST`、`RATELIMIT_STORE`、`UPSTREAM_GRAPHQL_URL` | 代码读的是 `*_DB_URL`、`GATEWAY_RL_STORE`、`GATEWAY_UPSTREAM_URL` |
| 没有 `JWT_SECRET` | booking、user 和 gateway 要用它验 token |
| ALB 只有 80 端口的 HTTP | 登录密码明文过公网 |
| 没有 Dockerfile、没有 ECR 仓库、没有 remote state | 没有东西可以部署 |
| 每个 task 512 MB | Spring Boot 可能不够，要实测 |

**第二个坑：锁定的验收测试不能直接打云上的地址。**

- 它们直连 `localhost` 的内部端口（`9081` 到 `9084`、`9089`），P5 还直接改 SQLite 文件里的时间。
- 云上内部端口不该对外开。所以 Roadmap 的"同一套测试对云上地址都通过"要改写，见卡 D3。

## 3. Features

### P8-F1 Postgres 和 Redis（不花钱）

- **Story**：作为开发者，我改配置就把 SQLite 换成 Postgres，把 Local Cache 换成 Redis。
- **验收**
  - 两个 stack 在 Postgres + Redis 上跑完全部验收测试；在 GitHub Actions 里用容器跑。
  - 重叠的 hold 由 Postgres 的 exclusion constraint 拒绝；同一张订单的新旧两条不冲突（P6 留的风险）。
  - `RedisCounterStore` 过 P3 的同一套契约测试；检查和记录在一段 Lua 里，是一步。

### P8-F2 镜像（不花钱）

- **验收**：每个服务一个镜像，两朵云共用；非 root 用户；CI 里能构建并通过 `/healthz`。
- `ui-web` 用静态文件，不再用 Vite 的开发服务器。

### P8-F3 AWS（花钱）

- **验收**
  - 上面表里的每一条都改掉；每个服务自己的 role、自己的库用户、自己的密钥。
  - 用 booking 的身份读 user 的密钥：被拒绝。这是一条测试。
  - 浏览器走 HTTPS；ALB 后面按真实客户端 IP 限流，伪造的 `X-Forwarded-For` 无效。
  - 冒烟测试从公网入口走一遍：注册 → 搜车 → 下单 → 取消。

### P8-F4 GCP（花钱）

- **验收**：和 F3 相同的冒烟测试，业务代码零改动。
- Cloud Run 的一个服务只有一个对外端口：现在的 HTTP 和 gRPC 两个端口要处理，见卡 D7。
- **后台任务**（每分钟标 `NO_SHOW`、每小时对账）：Cloud Run 默认只在处理请求时给 CPU。要用按实例计费，或用 Cloud Scheduler 触发。

## 4. 数据模型和 API 的改动

- **GraphQL 和 gRPC 合同**：不变。
- **`vehicle_holds`**（只在 Postgres）：加一列订单 id，并加约束：

```sql
EXCLUDE USING gist (
  vehicle_id WITH =,
  order_id   WITH <>,
  tstzrange(start_at, end_at) WITH &&
)
```

- **建表**：云上用迁移文件；`local` 的 SQLite 照旧自己建表。一条测试比较两边的列。
- **新依赖**（都要你批，见卡 D5）：`asyncpg`、`redis`；Java 的 `postgresql` 和 `spring-data-redis`；迁移工具。

## 5. 决策卡

| 卡 | 问题 | 选项（成本） | 推荐 |
|---|---|---|---|
| D1 先哪朵云 | Roadmap 定了先 AWS；这个 Project 的说明写默认 Cloud Run | A：先 AWS，再 GCP。B：先 GCP。C：只做一朵，另一朵留到以后 | **A**。AWS 的 Terraform 已有骨架。想最省钱就选 B |
| D2 开多久 | 一直开还是用完就拆 | A：演示时 `apply`，结束 `destroy`，约 $0.23 / 小时。B：一直开，约 $170 / 月 | **A**。代价：每次起来估计要 15 到 20 分钟 |
| D3 云上测什么 | 锁定测试打不了云 | A：全套测试在 CI 的 Postgres + Redis 上跑；云上只跑新写的冒烟测试。B：改写锁定测试，让它们只走公网入口 | **A**。B 要重写 P1 到 P6，而且"改时间"没有替代 |
| D4 部署哪个 stack | 云上跑谁 | A：先 `python`，Java 用同一个开关再跑一次。B：两个同时跑（费用接近翻倍） | **A** |
| D5 新依赖 | 上面第 4 节那几个，迁移用什么 | A：Flyway，一份 SQL 两个 stack 共用。B：Alembic + Flyway 各写一份 | **A**。schema 只有一个真相 |
| D6 HTTPS | 用什么域名 | A：CloudFront 自带的域名和证书，ALB 放内网。B：你自己的域名 + ACM 证书 | **A**。有域名想用再换 B |
| D7 Cloud Run 的 gRPC | 一个端口怎么办 | A：fleet、user、payment 各拆成两个 Cloud Run 服务，同一个镜像。B：HTTP 和 gRPC 合到一个端口 | **A**。不改业务代码；代价是多 3 个服务 |
| D8 谁推镜像 | 凭证放哪 | A：GitHub Actions 用 OIDC 换临时凭证，只推镜像。B：你在 PC 上手动推 | **A**。GitHub 里不存长期密钥 |

**D2 的数字怎么来的**（AWS，每小时）

| 项 | 估算 | 来源 |
|---|---|---|
| 7 个 Fargate task（0.25 vCPU、0.5 GB） | $0.086 | 官方标价换算 |
| NAT gateway 一个 | $0.045，另加 $0.045 / GB | 第三方文章引用的标价 |
| ALB | $0.0225，另加 LCU | 官方标价 |
| Aurora 0.5 ACU | 约 $0.06 | 数量级，没有核对 |
| Redis `cache.t4g.micro` | 约 $0.016 | 数量级，没有核对 |
| **合计** | **约 $0.23** | 不含存储、流量、公网 IPv4、日志、CloudFront |

- **Aurora 能缩到 0，但我们用不上**：只要有一个打开的连接就不会暂停，而 booking 每分钟都查库。
- **GCP**：Memorystore 最小 1 GB，$0.049 / 小时（us-central1），不会缩到 0。其余的 P8-b 开工前再算。

## 6. 顺序和规模

```text
F1 Postgres + Redis --> F2 images --> F3 AWS --> F4 GCP --> exit
    (free)               (free)       (paid)     (paid)
```

- 估计 20 到 25 个 task。F1 和 F2 不花钱，可以先批这两段。
- 前两段做完就有价值：真正的 Postgres 并发证明。

## 7. 阶段出口

- CI：两个 stack 在 Postgres + Redis 上，P0 到最新阶段的验收测试全过。
- AWS 和 GCP：冒烟测试各通过一次，输出存进 `reports/`。
- 越权测试：任何服务读不到别的服务的密钥和库。
- `destroy` 之后，用标签查不到留下的资源。

## 8. 风险

| 风险 | 等级 | 怎么办 |
|---|---|---|
| 孤儿 hold 的对账（P6）拿 booking 的时钟和 fleet 写的 `created_at` 比；多台机器时钟差 10 分钟以上会误放刚占的 hold | 🟡 | 上云前改成 fleet 自己算"多老"（`ListReservationHolds` 传时长，不传时间点）。P6 自查第 4 条 |
| 忘了拆，一直扣钱 | 🔴 | apply 之前先建预算告警；脚本 `up` 和 `down` 成对；标签查残留 |
| 密钥进了公开仓库 | 🔴 | 密钥只在云的密钥服务里；state 放加密的远端，不提交 |
| SQLite 和 Postgres 行为不同（时间、排序、锁） | 🟡 | F1 先做，在 CI 里长期两边都跑 |
| 多个 booking 副本同时跑后台任务 | 🟡 | 状态更新本来就是带条件的；再用 advisory lock 让一个副本跑 |
| 冷启动超过 gateway 的 10 秒 | 🟡 | `api-gateway` 和 Java 服务至少留 1 个实例 |

## 9. Where This Fits

- **在全局里**：从"我电脑上能跑"到"别人打得开"。
- **值得的时间**：批卡 15 分钟，重点 D1、D2、D3。
- **我应该能说出**："不重复预订在 SQLite 靠写锁排队，在 Postgres 靠 exclusion constraint，业务代码不知道区别。"
- **还有**："每个服务一个身份：booking 被攻破，也读不到 user 的密码表。"

## 10. References

- [Aurora Serverless v2 auto-pause](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-serverless-v2-auto-pause.html)：什么会阻止暂停
- [AWS Fargate pricing](https://aws.amazon.com/fargate/pricing/)、[ELB pricing](https://aws.amazon.com/elasticloadbalancing/pricing/)、[NAT gateway cost](https://encore.dev/articles/aws-nat-gateway-cost)
- [Cloud Run container contract](https://docs.cloud.google.com/run/docs/container-contract)：端口、HTTP/2、后台 CPU
- [Memorystore pricing](https://cloud.google.com/memorystore/docs/redis/pricing)
- [PostgreSQL btree_gist](https://www.postgresql.org/docs/current/btree-gist.html)：约束里的 `<>`
