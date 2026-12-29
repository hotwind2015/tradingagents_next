# 运行流程与状态模型（Flow Architecture）

> 状态：已实现（v1.0 稳定化）；`run_status.json` 等目标状态模型仍为待实现演进项  
> 更新日期：2026-12-18  
> 适用范围：run/resume、PM workflow、RoleRunner、报告审核与定稿、自动化验证和 skills

## 1. 目标

本文固定 tradingagents 一次 run 的端到端阶段、产物、缓存、resume、校验门禁和失败/重试边界，作为后续代码重构、自动化回归和 skills 的共同依据。

原则：

- 流程阶段只由**持久化产物和显式状态**推导，不依赖会话上下文
- 只读状态查询不得触发角色、provider 或文件修改
- 失败必须能定位到阶段，并给出可执行的下一步
- 同一份流程定义同时服务 CLI、skills 和自动化测试

## 2. 端到端流程

```text
run 命令
  -> 加载并合并配置
  -> 解析 ticker（resume 时从 manifest 读取）
  -> 加载插件 / 模板 / LLM
  -> 准备证据（缺失的 provider 类型才采集）
  -> PM workflow
       analysts (sequential / auto / parallel)
       -> research_manager / price_structure / risk_manager 等分析角色
       -> reporters(draft)
       -> pm_review
       -> finalize
  -> 持久化 citations
  -> 校验 evidence integrity
  -> 输出最终报告
```

PM workflow 是唯一团队编排入口；Orchestrator 只负责运行环境、证据和上下文准备。

## 3. 职责边界

| 组件 | 职责 | 不负责 |
|---|---|---|
| `Orchestrator` | 配置、插件、LLM、证据采集、PM 上下文、最终 citations | 不编排分析师或 Reporter |
| `ProjectManager` | 分析师编排、Reporter 调度、PM 审核、finalize | 不直接调用 provider 或 PluginManager |
| `RoleRunner` | 角色实例化、缓存、提示词、上下文注入、输出落盘、角色级校验 | 不决定团队拓扑 |
| `StateManager` | `outputs/<role>.json` 读写 | 不做配置差异判断 |
| `EvidenceStore` / `DataRouter` | 证据 manifest、raw 落盘、canonical 校验 | 不参与分析结论 |
| `report/validation.py` | 章节、引用、禁用词、披露项、字面替换的确定性校验 | 不生成报告内容 |

## 4. 产物与状态

```text
runs/<run_id>/
  effective_config.yaml
  evidence_manifest.json
  raw/ev-XXXX.json
  prompts/
  outputs/
    <role>.json
    orchestration_plan.json
    data_feedback.json
    research_debate.json
    risk_debate.json
    report_generator.json
    project_manager.json       # 当前保存 PM review 输出
    report_review.json         # 最新审核摘要（兼容入口）
  report/
    draft_<ticker>_<preset>_<lang>.md
    adjustment_log.md            # 最新报告修订记录附录（代码生成）
    attempts/<NNN>/
      draft.md
      review.json
      final.md (通过时)
    review_history.json
    最终报告 .md / .html
  run.log
  integrity.chain
  .run.lock                     # 进程锁（空文件，OS 文件锁）
  .run.lock.info                # 锁持有者诊断信息（运行期间存在）
```

关键约定：

- 角色输出是 resume 的主要缓存；`--resume` 不会主动让它失效
- `adjust` 会追加 `manual_adjustments`，并按 `orchestration_plan.json` 删除下游角色输出；逐项人工确认豁免只把对应 `data_refs` 从 `rejected` 移入 `exempted`（状态 `partial`，`downstream_allowed=true`），不绕过其他规则、PM 审核或 finalize
- 同一 run 目录使用进程锁 `.run.lock`：`run` / `run --resume` 启动时获取，`adjust` 获取失败时拒绝执行并提示先停止运行；锁由操作系统在进程退出时自动释放，诊断信息写入 `.run.lock.info`
- `report/attempts/` 是不可变审核历史；`outputs/report_review.json` 只是最新摘要指针
- PM review 缓存记录 `draft_sha256`：草稿变化（Reporter 重跑、`--resume`、手改草稿）即失效并重跑审核；`finalize_report()` 拒绝摘要不匹配的 review，禁止把旧 issues/章节补丁应用到新草稿。
- 章节补丁必须是目标章节的完整正文；`apply_section_patches_detailed()` 拒绝把大段正文替换成短摘录或删除多个子标题的补丁，finalize 将其记为 `rejected` 并显式失败。
- 最终报告末尾由代码追加“附：报告修订记录”表格（`adjustment-log` marker），正文校验先剥离附录；`report/adjustment_log.md` 是最新附录副本，attempt 的 `final.md` 保留当时版本
- 当前 `outputs/project_manager.json` 保存的是 PM review 输出，不是 finalize 后的最终输出；最终报告元数据在 `report_review.json` / `review_history.json`
- Provider 返回空列表，或 `DataRouter` 过滤掉空/`error`/`withheld` 占位载荷时，不写 `raw/` 文件、不写 `evidence_manifest.json` 条目，继续后续分析；只有 provider 抛异常且候选链全部失败才抛 `DataFetchError`。

## 5. 只读状态模型

新增只读命令：

```bash
tradingagents status --run-id <run_id> [--format text|json] [--output <path>]
```

推导字段：

| 字段 | 含义 |
|---|---|
| `phase` | `created` / `analysts` / `reporter` / `review` / `finalize` / `completed` |
| `status` | `pending` / `in_progress` / `failed` / `completed` |
| `next_action` | `fetch_evidence` / `run_analysts` / `adjust` / `run_reporter` / `run_review` / `finalize` / `inspect_finalize_error` / `complete` |
| `roles` | 每个预期角色是否存在、校验状态、`downstream_allowed` |
| `reporter` | 草稿是否就绪、字符数 |
| `review` | PM review 是否存在、verdict、issue 数 |
| `final` | 最终报告是否存在、路径、sha256 |
| `attempts` | 审核 attempt 数、最新状态、review_id |
| `last_error` | 最新审核/定稿错误摘要 |

该命令仅读取文件，不运行 LLM、provider 或校验规则。

## 6. 缓存与 resume 决策

当前代码按产物存在性隐式决定 resume 行为。目标决策表：

| 最后状态 | 判定 | resume 行为 |
|---|---|---|
| 无 run 目录 | 目录不存在 | 报错 |
| 证据未齐 | manifest 或 provider 类型缺失 | 只补采缺失类型 |
| 角色输出缺失 | `outputs/<role>.json` 缺失 | 重跑该角色 |
| 上游被拒绝且阻断开启 | `downstream_allowed=false` | 停止下游，提示 `adjust` |
| Reporter 草稿缺失 | `report_generator.json` 无 draft | 重跑 Reporter |
| PM review 缺失/无效 | 无 verdict 或 schema 过旧 | 重跑 PM review |
| review 与草稿不一致 | `draft_sha256` 与当前草稿摘要不同（含旧 run 无摘要） | 丢弃缓存，重跑 PM review |
| review 有效、finalize 未成功 | 无最终报告且最新 attempt 失败 | 重新 finalize；若错误不可应用，提示检查/重新审核 |
| 最终报告已存在 | `review_history.final` + 文件存在 | 已完成为默认；重新定稿需显式操作 |

已知风险：

- resume 不检测配置变化，可能复用旧配置下的角色输出
- 最终报告已存在时再次 resume 仍可能创建新的 attempt
- finalize 应用错误没有回流到 PM review，容易重复相同失败

并发保护：

- `run` / `run --resume` 在解析标的之后获取 `runs/<run_id>/.run.lock`，CLI 退出时释放；
- `adjust` 在应用修正前尝试获取同一把锁，失败时直接拒绝并显示持有者 PID/启动时间，不删除任何缓存；
- 锁使用 `fcntl.flock`（POSIX）或 `msvcrt.locking`（Windows），进程异常退出由操作系统释放，无需 `--force-unlock`；
- 该保护防止“run 正在写下游输出时 adjust 删除缓存，随后旧进程又写回”导致的混合缓存状态。

## 7. 校验门禁

| 阶段 | 执行者 | 结果字段 | 默认行为 |
|---|---|---|---|
| 角色输出 | `RoleRunner` | `data_ref_validation` / `rule_validation` | `downstream_allowed=false` 阻断下游；`partial`（近似/阈值/方向推断/路径唯一恢复/情景假设/近似输入派生/人工确认豁免）不阻断；人工确认豁免的 `data_refs` 进入 `exempted`，状态 `partial` |
| PM 审核 | `ProjectManager.review_report` | `issues` / `impact` | 未解决的 high / analysis 问题阻断定稿 |
| 最终定稿 | `ProjectManager.finalize_report` | 章节、引用、禁用词、披露项、字面替换、章节补丁破坏性 | 失败则抛 `ReportValidationError` |
| 仅报告模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=0` | `validation.suppressed` / `suppressed_errors` | 记录 warning，允许继续 |

边界：

- 基础分析师之间不互相阻断
- 下游阻塞应只检查**实际上游依赖**，不检查无关角色
- validation-only 是本地调试开关，不写入默认配置
- 校验机制现状：`data_refs` 产出 `data_ref_validation` 聚合结果（单一入口：绑定 → 直接引用 → 严格派生，见 `docs/validation-guide.zh-CN.md` §1/§5.2），`tradingagents/validation` 规则框架产出 `rule_validation`（`builtin/data_refs.py` 只是把 rejected 转成 issue 并带 `failure_kind [reason_code]`）；两者的边界与发版后整合方向见 `docs/analysis-roadmap.zh-CN.md` §6.9

## 8. 失败与重试

| 阶段 | 失败表现 | 当前行为 | 目标行为 |
|---|---|---|---|
| 证据采集 | `DataFetchError` | 中止 run；resume 补采 | 保持 |
| 角色执行 | JSON/格式错误 | 一次有界修复；仍失败则中止 | 保持，错误写入角色状态 |
| 角色校验 | rejected / blocking | 阻断下游；`adjust` 后 resume（派生失败按 `reason_code`/`suggestion_adjustment` 改 `formula`/`inputs`/`value`/`unit`）；逐项人工确认豁免仅解除目标 `data_refs` 阻断 | 保持 |
| PM review | 格式/审核失败 | 记录 attempt，中止；resume 重跑 review | 明确区分“review 失败”和“finalize 失败” |
| finalize | 补丁/替换/引用错误 | 记录 attempt，中止；resume 复用 review 重新 finalize | 对不可应用错误给出明确下一步；避免相同 attempt 重复 |
| 报告已存在 | 再次 resume | 可能重复 finalize | 默认直接返回，重新定稿需显式 flag |

重试上限：

- 角色格式修复：最多 1 次
- PM review 格式修复：最多 1 次
- 不对 finalize 做无限自动重试；重复相同输入/错误应停止并提示
- AKShare 行情请求在 provider 进程内做短期 TTL 缓存（全市场快照、单标的历史 K 线）与数据源冷却（限流 300s、网络/解析失败 60s）；冷却只是跳过该源，不改变证据落盘和 `DataFetchError` 语义

## 9. 当前流程缺口

1. 无显式 run 状态，resume 语义依赖产物存在性
2. 成功 run 再次 resume 可能重复创建审核 attempt
3. finalize 应用失败无法反馈给 PM review，容易重复相同失败
4. 下游阻断检查覆盖了所有已有角色输出，而不是仅实际上游依赖
5. resume 不复用配置 hash，配置变化不会使缓存失效
6. `outputs/project_manager.json` 保存 review 而非 finalize 输出，命名与直觉不一致
7. 多 Reporter 场景下只审核第一份草稿
8. sequential / auto / parallel 有三套执行路径，和 `plan` 的推导逻辑可能漂移
9. 校验门禁分散在 RoleRunner、PM review、finalize，缺少统一策略对象；`data_refs` 内部校验与 `tradingagents/validation` 规则框架两套机制并存（`data_ref_validation` 与 `rule_validation`），存在重复校验/同一 failure 双报错/阻断归属不清的风险——发版后由 `docs/analysis-roadmap.zh-CN.md` §6.9“共享内核 + 子规则 + 统一仲裁”专项整合
10. 失败定位依赖日志，缺少结构化 `last_error` / `phase`（已由只读状态模型部分补齐）

## 10. 目标状态模型（待实现）

建议引入显式 `run_status.json`（或 `outputs/run_status.json`）：

```json
{
  "schema_version": 1,
  "run_id": "...",
  "ticker": "600036",
  "phase": "finalize",
  "status": "failed",
  "attempt": 3,
  "last_error": "literal replacement ...",
  "config_sha256": "...",
  "updated_at": "2026-12-11T12:00:00"
}
```

阶段更新点：

- `evidence_ready`：证据采集完成
- `analysts_done`：所有预期分析角色输出完成
- `reporter_ready`：Reporter 草稿完成
- `review_ready`：PM review 通过/可定稿
- `finalized`：最终报告落盘
- `failed`：记录 `failed_phase` 和可执行下一步

实现原则：

- 先只读推导，再逐步写入显式状态，避免一次性改动 resume 行为
- 状态写入失败不能影响主流程
- 状态文件只保存可重建的摘要，不作为唯一事实源

## 11. 自动化回归与报告（第一版已实现）

第一版命令：

```bash
tradingagents selftest --suite flow --format markdown|json --output <path>
```

当前覆盖场景：

| 场景 | 关键断言 |
|---|---|
| `status_created` | 无 manifest 时 phase=created |
| `status_analysts_partial` | 部分角色输出时 next=run_analysts |
| `status_reporter_ready` | 分析角色完成、无草稿时 next=run_reporter |
| `status_review_ready` | 草稿完成、无 review 时 next=run_review |
| `status_finalize_failed` | 有 review、attempt 失败时 next=inspect_finalize_error |
| `status_completed` | 最终报告存在时 phase=completed |
| `status_blocked` | downstream_allowed=false 时 next=adjust |
| `adjust_invalidates_downstream` | adjust 后下游角色输出被删除 |
| `validation_only_finalize` | validation-only 下 finalize 通过并记录 suppressed_errors |

后续扩展场景：

- resume after role/review/finalize failure 的真实缓存路径
- RM 1/2/3 轮调用与 transcript
- sequential/auto/parallel 的拓扑与失败传播
- 多 Reporter 的草稿选择与审核范围
- 报告格式与数据缺口披露

报告格式：

- JSON：`suite`、`generated_at`、`duration_ms`、`workdir`、`summary`、`scenarios`（含 assertions/artifacts）
- Markdown：汇总表 + 逐场景断言详情 + 产物路径
- 默认工作目录：`runs/_selftest/flow_<timestamp>/`（已被 `runs/` 忽略）

## 12. 推进顺序

1. 落只读状态模型与 CLI（本阶段已开始）
2. 用状态模型固定 resume 决策表，不改变现有业务行为
3. 建立离线流程回归矩阵与格式化报告
4. 修复高影响流程缺口：下游阻断范围、成功 run 重复 finalize、finalize 失败回流
5. 封装 `flow-verify` / `run-audit` 等 skills
6. 用 ralphflow 自定义工作流驱动后续实现和独立验证
