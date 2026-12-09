# 分析能力演进路线图

> 状态：草案  
> 更新日期：2026-12-07  
> 当前阶段：阶段二（Research Manager 多空辩论）  
> 适用范围：PM 编排、Research Manager 多空辩论、专业分析师扩展

## 0. 新会话入口

新会话开始处理分析、编排、角色或数据 provider 相关任务时：

1. 先阅读 [`AGENTS.md`](../AGENTS.md) 的“项目阶段与必读入口”
2. 阅读 [`docs/README.md`](README.md) 的当前阶段和文档索引
3. 再回到本文件阅读对应阶段的配置、实现建议和验收标准

本文件是长期路线图；每个阶段开始或完成时，应更新顶部的“当前阶段”，并在 `docs/README.md` 同步当前状态。

## 1. 背景

当前分析主流程已经稳定：

```text
analysts -> reporter draft -> pm_review -> finalize
```

- 分析师、研究、价格结构、风险和 PM 使用 YAML + Jinja2 提示词配置
- PM 使用同步 LangGraph 编排分析师、Reporter 草稿、审核和最终落盘
- 报告由大模型生成，代码只做章节、引用、披露项和高风险表述的确定性校验
- 美股和 A 股都可以运行，数据 provider 与 ticker 解耦
- A 股预置配置位于 `config/default_cn.yaml`，默认使用 AKShare

当前 PM 对分析师采用**拓扑排序后的顺序执行**。下一阶段的核心是把 PM 编排做得更灵活，使分析过程、辩论过程和角色扩展可以在配置层组合。

## 2. 总体原则

1. **PM 是唯一编排入口**  
   分析师、Reporter、审核和 finalize 都由 PM 工作流调度，Orchestrator 只负责运行环境和上下文准备。

2. **角色接口保持稳定**  
   新能力优先通过内部 LangGraph 子图、YAML 提示词和配置扩展实现，不轻易改变 `analyze(AnalystContext) -> RoleOutput` 合同。

3. **配置优先，代码兜底**  
   执行模式、辩论轮数、启用角色等尽量做成配置；确定性代码只负责边界、校验和失败处理。

4. **先编排，后内容，再扩角色**  
   先解决“怎么跑”，再解决“辩论质量”，最后增加“更多分析师”。

## 3. 阶段一：PM 分析编排配置

### 3.1 目标

让 PM 支持分析师顺序、并行和自动分层执行，并保持依赖关系正确。

### 3.2 配置草案

```yaml
roles:
  project_manager:
    args:
      orchestration:
        analyst_mode: auto          # sequential | parallel | auto
        max_parallel: 4
        respect_dependencies: true
```

| 模式 | 行为 |
|---|---|
| `sequential` | 保持现状，严格按拓扑顺序逐个执行 |
| `parallel` | 无依赖角色并行；有依赖角色等待上游完成 |
| `auto` | 按拓扑层级分批，同层并行，层间顺序 |

推荐默认值（阶段一保持兼容）：

```yaml
roles:
  project_manager:
    args:
      orchestration:
        analyst_mode: sequential
        max_parallel: 4
        respect_dependencies: true
```

完成 `auto` / `parallel` 的真实 run 验证后，再评估是否把默认值切换为 `auto`。

### 3.3 实现建议

优先采用“**批次节点 + 线程池**”方案：

1. PM 按 `consumes` / `produces` 计算拓扑层级
2. 每一层作为一个 LangGraph 节点
3. 节点内部通过有界线程池并发执行 `RoleRunner`
4. 全部完成后合并 `prior_outputs` 和 `role_execution_state`

依赖关系以角色的 `consumes` / `produces` 为唯一来源，不在编排配置中重复声明。`tradingagents plan` 只读展示推导出的拓扑顺序、首批可执行角色、依赖层级和依赖关系，运行日志及 `outputs/orchestration_plan.json` 记录同一份计划。

相比直接生成大量 LangGraph 并行分支，该方案对现有 `RoleRunner`、缓存和日志改动更小。

需要处理：

- `max_parallel` 上限
- LLM RPM 限流
- 单个分析师失败时的错误传播
- 共享状态写入的线程安全
- resume 时逐角色缓存复用

### 3.4 验收标准

- `sequential` 行为与当前完全一致
- `auto` 能正确识别独立分析师并并行执行
- 有依赖的角色不会提前执行
- 单个角色失败后整条流程显式失败
- 日志能看出批次、并行角色和耗时
- 不改变现有 `RoleOutput` 和报告接口

### 3.5 下游角色证据访问

`consumes` / `produces` 只表达依赖和执行顺序；证据访问权限单独由 `roles.<role>.args.evidence_access` 控制：

- `citation_scope`：自身直接证据 + 上游引用闭包，运行时自动计算
- `read_scope`：自身直接证据 + 直接上游引用 + 有界 `lineage_depth`
- `verified_scope`：实际工具读取记录
- 下游以上游分析为主要输入，原始证据只用于核验；不得发现新证据、重新计算上游分析或扩大分析范围
- `upstream_*` 模式必须存在上游分析依赖；否则 warning 后回退为 `own` 或 `none`
- 上游模式不提供 `list_evidence` / `list_evidence_types`，只保留只读 `get_evidence` / `get_evidence_fields`

## 4. 阶段二：Research Manager 多空多轮辩论

### 4.1 当前状态

当前 `research_manager_spec.yaml` 在一次 LLM 调用中模拟三轮辩论：

- Round 1 Bull Case
- Round 2 Bear Case
- Round 3 Synthesis

优点是简单、成本低；缺点是多空观点没有真正独立生成，辩论深度受单次生成能力限制。

### 4.2 目标形态

把辩论改成 `ResearchManager.analyze()` 内部的同步 LangGraph 子图：

```text
bull_opening -> bear_opening -> bull_rebuttal -> bear_rebuttal -> judge_synthesis
```

可以先实现最小闭环：

```text
bull_opening -> bear_opening -> judge_synthesis
```

再扩展到多轮 rebuttal。

当前实现状态：已完成最小闭环（`max_rounds=1`），Bull/Bear/Judge 使用同一个 `research_manager_spec.yaml` 中的 `debate` 配置，完整 transcript 写入 `outputs/research_debate.json`；下一阶段加入 `bull_rebuttal` / `bear_rebuttal`，默认 2 轮，允许配置到 3 轮。

### 4.3 配置草案

```yaml
roles:
  research_manager:
    args:
      debate:
        max_rounds: 2
        max_tool_rounds_per_turn: 1
        max_output_repairs: 1
        max_citations_per_turn: 24
        max_key_points: 10
        max_evidence_per_claim: 3
        bull_model_tier: quick
        bear_model_tier: quick
        judge_model_tier: deep
```

提示词仍放在 `templates/analysts/research_manager_spec.yaml` 的 `debate.bull` / `debate.bear` / `debate.judge` 段；`args.debate` 覆盖运行时轮数、工具轮次和模型档位。

### 4.4 输出合同

保持现有 `research_conclusion` 输出字段不变，包括：

- `research_conclusion`
- `bull_case`
- `bear_case`
- `key_drivers`
- `key_risks`
- `scenario_analysis`
- `bull_bear_table`
- `narrative`
- `cited_evidence`
- `data_suggestions`

这样 PM、Risk Manager 和 Reporter 不需要改接口。

Bull/Bear 的中间输出使用 `key_points: [{claim, evidence_ids}]`，平台汇总生成 `cited_evidence`；Judge 的 `key_evidence_summary` 同样使用 `claim + evidence_ids`，最终引用从该摘要派生，避免把上游全部引用复制进最终结论。

### 4.5 验收标准

- 多空观点分别由独立调用生成
- 每轮都能读取上游分析师输出和本地证据
- 轮数可配置，默认 2 轮，允许配置到 3 轮
- 输出结构不变，PM 审核可直接使用
- 工具轮次、延迟和 token 成本有明确上限
- 辩论失败或输出无法解析时显式失败，不静默降级

### 4.6 Risk Manager 风险辩论

Risk Manager 采用与 Research Manager 相同的内部辩论模式：

```text
aggressive_risk -> conservative_risk -> neutral_risk -> risk_judge
```

原则：

- 三方独立调用，不作为 Team 顶层角色
- 围绕 `research_conclusion`、`price_structure_analysis` 和四份基础分析讨论风险、情景和失效条件
- 不围绕买卖计划辩论，不输出买卖方向、目标价、止损、仓位或交易指令
- 继续使用 `evidence_access: upstream_transitive` 和有界只读核验
- Bull/Bear 使用的 `key_points: [{claim, evidence_ids}]` 和引用上限同样适用于风险辩论
- transcript 写入 `outputs/risk_debate.json`
- 默认 `max_rounds: 1`，支持配置到 2-3；以后如需要交易建议，以官方插件形式扩展，不进入主流程

输出合同保持现有风险字段不变。

## 5. 阶段三：专业分析师扩展

### 5.1 目标

参考专业研究机构的分析框架，增加可选分析师角色，并通过 team 配置决定是否启用。

### 5.2 候选角色

| 角色 | 价值 | 主要数据依赖 |
|---|---|---|
| 估值分析师 | 高 | 财务、估值历史分位、同业对比 |
| 行业/竞争格局分析师 | 高 | 行业数据、可比公司、新闻 |
| 政策/监管分析师 | A 股价值高 | 政策新闻、监管公告 |
| 产业链/供应链分析师 | 中高 | 上下游新闻、公司公告 |
| 事件/催化剂分析师 | 中 | 财报日历、公告、新闻 |
| ESG 分析师 | 中 | ESG 数据，当前覆盖可能不足 |
| 期权/衍生品分析师 | 特定市场 | 期权链数据，当前覆盖可能不足 |

建议优先顺序：

1. 估值分析师
2. 行业/竞争格局分析师
3. A 股政策/监管分析师

### 5.3 配置方式

新角色仍然是标准 role：

```yaml
roles:
  valuation_analyst:
    role_id: "valuation_analyst"
    display_name_key: "report.analyst_views.valuation_analyst"
    consumes: ["fundamentals_raw", "financials_raw"]
    produces: ["valuation_analysis"]
    template: "analysts/valuation_spec.yaml"
    model_tier: "deep"
    args:
      verbose: false
```

通过 `team.analysts` 控制启用：

```yaml
team:
  analysts: [
    "market_analyst",
    "sentiment_analyst",
    "news_analyst",
    "fundamentals_analyst",
    "valuation_analyst",
    "industry_analyst",
    "research_manager",
    "trader",
    "risk_manager"
  ]
```

### 5.4 数据提供者影响

新增分析师通常会带来新的 evidence type 和 provider 需求，例如：

- 同业估值与历史估值分位
- 行业规模、增速、竞争格局
- 政策、监管、产业链数据
- 财报日历、电话会、公告
- ESG 和期权数据

这部分工作量不小，需要和角色扩展分开评估：

1. 先定义 analyst `consumes`
2. 再确认现有 provider 是否能提供
3. 不足时新增 evidence type / provider
4. 最后补充提示词和报告章节

### 5.5 验收标准

- 新角色可独立启用或关闭
- 缺少数据时明确披露，不把缺失当作中性
- 角色输出进入 PM 审核和 Reporter 上下文
- 不破坏现有角色拓扑和报告结构
- 新增 provider 有离线 schema/工具测试

## 6. 横向工作

### 6.1 数据提供者

- AKShare 东方财富接口限流较明显，后续需要做缓存、退避和备用源策略
- A 股新闻、政策、行业和社交情绪覆盖仍需加强
- 新增 provider 应优先保持 evidence type 语义稳定，避免分析师频繁改 `consumes`
- 报告关键类型必须遵守 canonical payload 合同；新增 provider 直接输出 canonical 结构，不通过配置 alias 注册表做兼容
- provider 结构差异统一在 `tradingagents/providers/canonical.py` 收口，`DataRouter` 落盘前校验并记录 schema 问题

### 6.2 测试与验证

- PM 编排需要覆盖：顺序、并行、依赖、失败、resume
- 辩论子图需要覆盖：轮数、输出解析、工具轮次上限
- 新角色需要覆盖：数据缺失、引用校验、PM 审核
- 继续保留真实模型 smoke，但离线测试应覆盖主要分支

### 6.3 可观测性

- PM 日志中记录批次、并行角色、耗时和失败角色
- Reporter/Research Manager 记录模型调用轮次和工具轮次
- 报告中保留数据缺口和证据覆盖说明
- 数据改进建议统一写入 `outputs/data_feedback.json`，区分 `unread_existing`、`insufficient_fields` 和 `missing_capability`，报告只展示后两类中的高/中优先级项

## 7. 非目标

本阶段暂不做：

- 恢复原项目的复杂模板编译器或多段渲染管线
- 强制固定报告头部格式
- 在没有数据支撑的情况下大量增加分析师角色
- 让分析师直接调用外部数据 provider

## 8. 建议推进顺序

1. **PM 编排配置**：`analyst_mode`、`auto` 分层、并发上限
2. **Research Manager 辩论子图**：先 bull/bear/judge，再多轮
3. **估值/行业/政策分析师**：先角色和提示词，再补 provider

PM 编排是后续所有扩展的基础。先把执行模型、依赖、缓存和错误边界打稳，后面的辩论和角色扩展才不会变成堆代码。
