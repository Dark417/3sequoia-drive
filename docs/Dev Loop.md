# Dev Loop

> 开发循环的定义：一句话发起之后，谁、按什么顺序、做什么、怎么算完、什么时候停。
> 这份文件是循环的唯一出处。agent 照它执行，你照它检查。它不含业务内容，可以搬到别的项目。
> 状态：v1，2026-12-10 从 `g-rainierdrive` 搬来并按本项目改写（改动见第 9 节）。

## Index

- [1. 怎么发起](#1-怎么发起)
- [2. 角色](#2-角色)
- [3. 循环](#3-循环)
- [4. 任务的顺序](#4-任务的顺序)
- [5. 文件](#5-文件)
- [6. 停止条件和预算](#6-停止条件和预算)
- [7. 什么时候找你](#7-什么时候找你)
- [8. 配置文件](#8-配置文件)
- [9. 搬到别的项目](#9-搬到别的项目)
- [10. Where This Fits](#10-where-this-fits)
- [11. References](#11-references)

---

## 1. 怎么发起

平白地说：你只说"做哪个阶段"。其余的都写在这份文件里，不用每次重复。

| 场合 | 你做什么 | 发生什么 |
|---|---|---|
| IDE 或 CLI 里对话 | 输入 `开工 P0`（或 `run phase P0`） | 主 agent 当调度员，从第 3 节的步骤 0 走到步骤 6 |
| 无人值守 | 终端里运行 `pwsh scripts/autorun.ps1 -Phase P0` | 脚本逐个任务启动新的 Claude Code 进程，做完后跑试用和评审 |
| 接着上次 | 同一句话再说一遍 | 从第一个没做完的任务继续 |
| 停下 | 说"停"，或在项目根目录建一个名为 `STOP` 的文件 | 当前任务做完后停 |

- `AGENTS.md` 第 8 节有一行触发规则：看到 `开工 P<n>` 就按本文执行。所以不需要再解释流程。
- 两种场合走的是同一个循环；区别只是调度员是主 agent 还是脚本。

## 2. 角色

平白地说：四个角色，各管一件事。写代码的不评自己的代码。

| 角色 | 模型 | 做什么 | 不能做什么 | 产出 |
|---|---|---|---|---|
| Planner | Fable | 把设计文档拆成任务；写验收测试（先写成失败的） | 不写实现代码 | `tasks.json`、`tests/acceptance/` |
| Implementer | `implementer`（Sonnet）；`tier: hard` 的任务用 `implementer-hard`（Opus） | 一次做一个任务，让它的检查通过 | 不改验收测试；不改别的任务；不加 `.skip` | 代码 + 一次提交 |
| Playtester | Sonnet | 像一个想把系统弄坏的客户那样用它：直接打 GraphQL、用 Playwright 点界面、看截图 | 不改 `1java/`、`2python/`、`ui-web/`、`contracts/`、`tests/`、`docs/` | `reports/playtest/<run>/Report.md` |
| Evaluator | Fable | 阶段评审：逐条核对"做完的标志" | 没有写文件的工具；不看实现过程 | 评审结论 |

- Planner 就是主会话本身；其余是 subagent，定义在 `.claude/agents/`。
- **模型怎么选**：你只选主会话的模型（建议 Fable，它做计划和调度）。每个 subagent 的模型写死在它自己的定义里，调度员按任务的 `tier` 选 `implementer` 还是 `implementer-hard`，不用你管。
- **不需要人设。** agent 定义里不写"你是有 10 年经验的后端工程师"这类话。
  - 管用的是五样具体的东西：读哪些文件、能动哪些文件、不能做什么、怎么算做完、输出什么格式。
  - 现在三个定义文件就是这样写的，每个 30 行左右，没有任何头衔。

## 3. 循环

```mermaid
flowchart TD
  S0["0 开工检查"] --> S1["1 计划: 生成任务和验收测试"]
  S1 --> A{"你看一眼任务清单"}
  A -- 同意 --> S2["2 任务循环: 一次一个"]
  S2 --> V{"verify 通过?"}
  V -- 否, 重试不超过 2 次 --> S2
  V -- 否, 超过 --> BL["标为 blocked, 换下一个"]
  BL --> S2
  V -- 是 --> CM["提交, 更新 PROGRESS"]
  CM --> M{"这一组做完了?"}
  M -- 否 --> S2
  M -- 是 --> S3["3 试用: playtester"]
  S3 --> F{"有 S1 / S2 问题?"}
  F -- 有 --> RT["每个问题变成一条会失败的测试 + 一个任务"]
  RT --> S2
  F -- 没有 --> L{"阶段的任务都完了?"}
  L -- 否 --> S2
  L -- 是 --> S4["4 阶段评审: evaluator"]
  S4 -- 不通过, 最多 3 轮 --> RT
  S4 -- 通过 --> S5["5 你用 10 分钟"]
  S5 --> S6["6 复盘"]
```

### 步骤 0：开工检查

- **谁**：调度员。
- **做**
  1. `git status` 干净；切到分支 `phase/P<n>`，没有就建。云端会话（claude.ai/code）用会话指定的分支，不另建。
  2. 读 `.agents/state/PROGRESS.md`。
  3. `.claude/settings.json` 存在（没有就提醒你先安装，见第 8 节）。
- **不满足就停**，说明缺什么。

### 步骤 1：计划

- **谁**：Planner。每个阶段只做一次。
- **进入条件**：`tasks.json` 里没有这个阶段的任务。
- **做**
  1. 读 `docs/Requirements.md` 里标了这个阶段的条目、`docs/Roadmap.md` 里这个阶段"做完的标志"、`docs/Design Doc.md` 相关的模块接口。
  2. 拆成任务，写进 `.agents/state/tasks.json`（格式见第 5 节）。
     - 每个任务：一次提交能做完；有一条能通过或失败的检查命令；写明依赖哪些任务。
     - 给 playtester 加能力的任务也在里面（新的探索脚本、不变量）。
     - 改 `contracts/` 也是 Planner 的事：验收测试按 contract 写，contract 先定。
       - contract 的改动永远单独一个 Planner 提交，不和实现混在一起（P1 复盘：有一处混进了 implementer 的提交）。
  3. 把这个阶段"做完的标志"写成验收测试，放进 `tests/acceptance/P<n>/`，此时它们应该是失败的。
     - 锁定之前，把这个阶段的 Requirements 逐行对一遍 testid 表和验收测试：每一行都要有一个看得见的元素和一条断言（P1 复盘：漏了"行程要显示门店"）。
  4. 提交。之后 `tests/acceptance/` 对 implementer 锁定。
- **出口**：把任务清单给你看一眼（标题和顺序，一屏以内）。你说"行"才进步骤 2。
  - 这是整个阶段里唯一一次事前确认。

### 步骤 2：任务循环

- **谁**：调度员挑任务，implementer 做。
- **每一轮**
  1. 挑任务：按第 4 节的顺序，取第一个可以做的。
  2. 按 `tier` 交给 `implementer` 或 `implementer-hard`。它用新的上下文开始，只读 `PROGRESS.md`、这一个任务、任务点名的设计文档章节。
  3. implementer 做完后，调度员**自己**跑 `python scripts/verify.py`。以这次的退出码为准。
  4. 通过：确认 `tasks.json` 里只有这个任务的 `passes` 变了；确认有一次以任务号开头的提交；进下一轮。
  5. 不通过：撤销这次改动，重试。同一个任务最多重试 2 次，之后标为 `blocked` 并写明原因，换下一个任务。
- **每个任务结束都更新** `PROGRESS.md`：上一个任务、下一个任务、做过的小决定、已知问题。

### 步骤 3：试用

- **谁**：playtester。
- **什么时候**：每做完一组任务（`tasks.json` 里同一个 `group`），以及阶段的任务全部做完时。
- **做**：`python scripts/dev.py` 起本地整套服务；按 `docs/Design Doc.md` 第 6 节的不变量和探索清单去试；写报告。
- **处理报告**（调度员）
  - S1、S2：每个问题生成一个任务，排到队列最前面。这个任务的第一步是从回放文件写出一条会失败的回归测试，第二步才是修。
  - S3：生成任务，排到阶段末尾。
  - 报告里"没测到的"要原样转述给你，不能当成通过。

### 步骤 4：阶段评审

- **谁**：evaluator。
- **进入条件**：这个阶段没有未完成的任务（`blocked` 的除外），最新的试用报告没有 S1 和 S2。
- **做**：自己重跑 `python scripts/verify.py phase P<n>`；逐条核对验收测试和"做完的标志"；检查有没有偷工（被跳过的测试、放宽的断言、只返回固定值的假功能）。
- **不通过**：每个问题变成任务，回步骤 2。最多 3 轮，第 3 轮还不过就停下来找你。
- **通过**：把结论存到 `reports/eval/P<n>.md`。

### 步骤 5：你用

- **谁**：你，约 10 分钟。
- **调度员先准备**：在 `PROGRESS.md` 顶部写一段 `READY`：怎么启动、这个阶段加了什么、已知问题、5 个是 / 否的问题。
- **你**：照 `READY` 走一遍，哪里不对直接说，回答那 5 个问题。
- **你的反馈**和试用报告走同一条路：先变成会失败的测试，再修。

### 步骤 6：复盘

- **谁**：调度员。
- **做**：读这个阶段的 `blocked` 任务、被撤销的提交、试用和评审报告。提出最多 3 条改进，每条必须指向一次具体的失败。
  - 优先变成测试或 hook；其次是项目记忆里的一行；最后才是改规则文档。
- 改进提案进 14million，你确认后才写入。然后把分支合并回 `main`，这个阶段结束。

## 4. 任务的顺序

1. 试用和评审产生的 S1、S2 修复任务，永远最先。
2. 其余按 `depends`：依赖的任务都 `passes` 了才能做。
3. 多个都可以做时，按 `tasks.json` 里的先后。Planner 排的时候遵守：先骨架和能跑的测试，再核心逻辑，再画面，最后界面。
4. 一次只做一个任务。不并行。
5. `blocked` 的任务跳过；依赖它的任务也跟着等。全都卡住时停下来找你。

## 5. 文件

| 文件 | 谁写 | 是什么 |
|---|---|---|
| `.agents/state/tasks.json` | Planner 建；implementer 只改 `passes` 和 `notes`；调度员加修复任务 | 机器可读的任务清单 |
| `.agents/state/PROGRESS.md` | 每个任务结束时更新 | 交接：现在到哪了、下一步、小决定、已知问题 |
| `tests/acceptance/P<n>/` | Planner | 阶段的验收测试，对 implementer 锁定 |
| `reports/playtest/<run>/` | playtester | 试用报告、复现用的请求和截图 |
| `reports/eval/P<n>.md` | 调度员存 evaluator 的结论 | 阶段评审 |
| `.agents/history.md` | 每次会话结束 | 给人看的摘要 |

`tasks.json` 的格式：

```json
{
  "tasks": [
    {
      "id": "P0-3",
      "phase": "P0",
      "group": "P0-a",
      "title": "fleet-service: models, db, seed",
      "tier": "normal",
      "depends": ["P0-1"],
      "spec": "docs/Tasks.md#p0-3",
      "check": "python scripts/verify.py logic",
      "passes": false,
      "status": "todo",
      "notes": ""
    }
  ]
}
```

- `tier`：`normal`（Sonnet）或 `hard`（Opus）。出错会波及多个模块的标 `hard`。
- `status`：`todo` 或 `blocked`。完成与否只看 `passes`。
- `spec`：任务的详细说明在哪。详细说明留在 `docs/Tasks.md`，JSON 里只放调度需要的字段。

## 6. 停止条件和预算

| 条件 | 结果 |
|---|---|
| 阶段评审通过 | 进步骤 5，等你 |
| `STOP` 文件，或你说停 | 当前任务做完后停 |
| 同一任务失败超过 2 次 | 标 `blocked`，继续别的 |
| 所有剩余任务都被卡住 | 停，找你 |
| 评审 3 轮不过 | 停，找你 |
| 无人值守超过时间上限（默认 4 小时） | 停 |

- "做完了"从来不由写代码的 agent 自己说：任务看 `python scripts/verify.py` 的退出码，阶段看 evaluator。

## 7. 什么时候找你

- **事前**：每个阶段一次，看任务清单（步骤 1 的出口）。
- **事后**：每个阶段一次，用 10 分钟（步骤 5）；批准最多 3 条复盘改进（步骤 6）。
- **中途只在这些情况**：要加预先批准清单以外的依赖；要改模块接口；要花钱；要删数据；全部卡住。
  - 这些写进 14million，相关任务标 `blocked`，其余任务照常做。
- 其他的小决定 agent 自己定，记在 `PROGRESS.md`，你事后看。

## 8. 配置文件

循环靠三样 Claude Code 的配置落地。它们现在放在 `setup/claude/`，要安装到 `.claude/` 才生效。

| 文件 | 作用 |
|---|---|
| `settings.json` | 允许清单（跑测试、工具脚本、本地 git）；禁止清单（推 `main`、强推、`reset --hard`、`clean`、`terraform apply`、`.env*`）；接上 hooks |
| `hooks/guard-shell.mjs` | 检查每条 shell 命令的全文，拦住换了写法的推 `main` / 强推、强制重置、递归强删、`terraform apply` / `destroy`、碰 `.env` |
| `hooks/verify-on-stop.mjs` | agent 想收工时：代码有改动而 `python scripts/verify.py logic` 不过、测试里新增 `.skip` / `.only` / `@pytest.mark.skip` / `@Disabled`、或动了验收测试，就不让停 |
| `hooks/log-request.mjs` | 每次你发话和 agent 收工，各记一行到 `.chat-log/requests.jsonl` |
| `agents/implementer.md`、`implementer-hard.md`、`playtester.md`、`evaluator.md` | subagent 的定义：模型、能用的工具、规则、输出格式 |

- **安装**：双击 `setup/install-claude-config.cmd`。
  - 为什么不是我直接写进 `.claude/`：远程会话被禁止写这个目录，因为里面的 hook 会在你的机器上自动执行。所以先放在旁边，你看过再装。
- **验证过的**：三个 hook，用模拟输入。**没验证的**：设置文件和三个 agent 在真实会话里的表现；`scripts/autorun.ps1`。

## 9. 搬到别的项目

这份文件里和项目有关的只有四处，其余原样可用：

1. 检查命令的名字（这里是 `python scripts/verify.py [logic | phase P<n>]`；Rainier Drive 是 `npm run verify`）。
2. 文档路径（`docs/Requirements.md`、`Roadmap.md`、`Design Doc.md`）。
3. Playtester 怎么"用"：Rainier Drive 是开车的 bot；这里是打 GraphQL 和点界面的探索式测试。
4. 预先批准的依赖清单。

- 本项目是它的第二个使用者（第一个是 `g-rainierdrive`）。两边都跑过两个阶段之后，再提升成 user-level skill 或放进 `2c-0base`。
- **和 Rainier Drive 版的差别**：检查命令换成 `scripts/verify.py`；验收测试是黑盒的（只走 HTTP，用 `STACK=python|java` 选被测的那一套），所以同一套测试同时是两个 stack 的 parity 检查；hook 不再禁止所有 push，只禁止推 `main` 和强推；多了禁止 `terraform apply`。

## 10. Where This Fits

- **定位**：`Design Doc.md` 和 `architecture.md` 讲这个系统怎么做；本文讲任何项目怎么让 agent 一步步做完。
- **值得的时间**：读一遍；每个阶段结束后按复盘改一次。
- **我应该能说出**
  - "我只说做哪个阶段。循环是：计划、一次一个任务、试用、评审、我用、复盘。"
  - "写代码的不评自己：任务看测试命令的退出码，阶段看独立的评审。"
  - "问题先变成一条会失败的测试，再修。"

## 11. References

- [anthropics/cwc-long-running-agents](https://github.com/anthropics/cwc-long-running-agents)
- [Harness design for long-running application development (Anthropic)](https://www.anthropic.com/research/harness-design-long-running-apps)
- [Claude Code：subagents](https://code.claude.com/docs/en/sub-agents)、[/goal](https://code.claude.com/docs/en/goal)、[hooks](https://code.claude.com/docs/en/hooks)
