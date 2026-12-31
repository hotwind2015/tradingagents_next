# 分析能力演进路线图

> 状态：随实现更新（v1.0 功能冻结）  
> 更新日期：2026-12-29  
> 当前阶段：v1.0 发版准备（§6.8.9 校验方向调整已于 2026-12-29 验收通过并同步用户文档；待提交工作区后由用户确认 v1.0.0 tag/Release；发版后首个重点攻坚专项为 §6.9 校验机制重构与 validation rule 框架整合）  
> 适用范围：PM 编排、辩论式分析方法、流程验证工具、专业分析师扩展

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

## 4. 阶段二：辩论式分析方法

### 4.1 定位与复用边界

辩论是分析环节的一种**标准分析方法**，用于需要独立观点、相互质疑和综合裁决的角色：

```text
side_a -> side_b -> (side_c) -> judge_synthesis
```

实现统一收敛在 `tradingagents/roles/debate.py`：配置读取与校验、阶段提示词渲染、单方执行（有界工具、格式修复、引用上限）、judge 执行、transcript 落盘。角色只负责自己的输出合同和阶段定义。

当前使用该方法的角色：

| 角色 | 阶段 | 状态 |
|---|---|---|
| Research Manager | bull → bear → rebuttal（可多轮）→ judge | 已实现多轮（`max_rounds` 1–3，默认 2） |
| Risk Manager | aggressive → conservative → neutral → judge | 已实现（固定单轮） |

原则：

- 辩论方不作为 Team 顶层角色，放在对应角色的 `analyze()` 内部
- 辩论方独立调用，不能用单次 LLM 模拟多方（那是过渡实现，不是目标形态）
- 新增辩论式角色复用 `debate.py`，不复制执行代码

### 4.2 Risk Manager 风险辩论（已完成）

```text
aggressive_risk -> conservative_risk -> neutral_risk -> risk_judge
```

- 围绕 `research_conclusion`、`price_structure_analysis` 和四份基础分析讨论风险、情景和失效条件
- 不围绕买卖计划辩论，不输出买卖方向、目标价、止损、仓位或交易指令
- 使用 `evidence_access: upstream_transitive` 和有界只读核验
- 三方输出 `key_points: [{claim, evidence_ids}]`，judge 据此派生最终 `cited_evidence`
- transcript 写入 `outputs/risk_debate.json`
- 默认 `max_rounds: 1`；固定单轮，`>1` 显式报错，后续再扩展
- 本轮不给 Risk Manager 增加 `data_refs`；数值校验扩展是独立待办

配置草案：

```yaml
roles:
  risk_manager:
    args:
      evidence_access:
        mode: upstream_transitive
        max_reads: 10
        lineage_depth: 1
      debate:
        max_rounds: 1
        max_tool_rounds_per_turn: 1
        max_output_repairs: 1
        max_citations_per_turn: 24
        max_key_points: 10
        max_evidence_per_claim: 3
        aggressive_model_tier: quick
        conservative_model_tier: quick
        neutral_model_tier: quick
        judge_model_tier: deep
```

### 4.3 Research Manager 多轮 rebuttal（已实现）

当前实现（默认 2 轮）：

```text
round 1: bull_opening -> bear_opening
round 2..N: bull_rebuttal -> bear_rebuttal
judge_synthesis
```

- `max_rounds` 支持 1–3，默认 2；`>3` 显式报错
- 每轮独立调用 bull/bear；rebuttal 读取对手最近论点、其他已发言方论点和辩论历史
- `history_mode` 默认 `last_round`（最近一轮完整、更早轮次截断），可配置 `full`；`max_history_chars` 控制总长度，`history_earlier_turn_chars` 控制更早轮次的截断长度
- rebuttal 提示词独立配置在 `research_manager_spec.yaml` 的 `debate.bull_rebuttal` / `debate.bear_rebuttal`
- 每轮 turn 写入 `round` / `phase`，多轮 transcript 仍写入 `research_debate.json`
- 保持 `ResearchManager` 输出合同和引用结构不变
- 验证重点：2/3 轮的观点差异、引用质量、耗时与 token 成本

### 4.4 输出合同

Researcher 和 Risk 的最终输出字段保持不变，PM、Reporter 不需要改接口：

- Research Manager：`research_conclusion`、`bull_case`、`bear_case`、`key_drivers`、`key_risks`、`scenario_analysis`、`bull_bear_table`、`narrative`、`cited_evidence`、`data_suggestions`
- Risk Manager：`risk_assessment`、`aggressive_view`、`conservative_view`、`neutral_view`、`risk_factors`、`mitigation_strategies`、`correlation_analysis`、`stress_test_results`、`aggressive_conservative_table`、`scenario_analysis`、`narrative`、`cited_evidence`、`data_suggestions`

辩论中间输出统一使用 `key_points: [{claim, evidence_ids}]`；judge 的最终引用从这些摘要派生，避免复制上游全部引用。

### 4.5 验收标准

- 各辩论方由独立调用生成，观点确实不同
- 每方都能读取上游分析输出和有界证据
- 轮数可配置，超出已实现范围显式报错
- 输出结构不变，PM 审核可直接使用
- 工具轮次、延迟和 token 成本有明确上限
- 辩论失败或输出无法解析时显式失败，不静默降级
- transcript 完整落盘，便于复盘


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

- AKShare 东方财富接口限流较明显，后续需要做缓存、退避和备用源策略（缓存与源冷却已实现，见 `providers/akshare/_cache.py`；备用源仍待办）
- A 股新闻、政策、行业和社交情绪覆盖仍需加强
- 新增 provider 应优先保持 evidence type 语义稳定，避免分析师频繁改 `consumes`
- 报告关键类型必须遵守 canonical payload 合同；新增 provider 直接输出 canonical 结构，不通过配置 alias 注册表做兼容
- provider 结构差异统一在 `tradingagents/providers/canonical.py` 收口，`DataRouter` 落盘前校验并记录 schema 问题
- A 股快照已尽量对齐 Yahoo 的估值/公司身份字段（PE/PB、市值、行业、股本、上市日期），通过 `akshare_kline.enrich_valuation` / `enrich_company_info` 控制

**下一项数据专项（AKShare 补充）**：

- 东方财富接口限流、退避、缓存和备用源策略
- A 股新闻、政策、行业/竞争格局、社交情绪的 evidence type 与 provider 覆盖
- 用 `tradingagents feedback` 的 `missing_capability` / `insufficient_fields` 高频项排优先级
- 新增或调整 provider 时同步 canonical payload 合同与离线 schema 测试

**发版后备选信息源（v1.x 候选，不纳入 v1.0）**：

- **Tavily（网页检索 API）**：作为新闻/政策/行业/事件类非结构化信息的备选来源，优先补 A 股新闻/政策/行业覆盖、美股新闻第二来源与港股新闻缺口（行情/财务缺口仍受 Yahoo/HK `unsupported` 限制）。
- 接入方式：作为 provider 插件输出 canonical `news_raw`（或新增政策/行业证据类型），保留 URL、发布时间、检索参数与抓取时间；API Key 走 `TAVILY_API_KEY`；复用进程级 TTL 缓存与限流/失败冷却，控制 credit 消耗；无结果返回 `[]`，不写占位证据；离线测试用固定 fixture，真实小样本评估中文覆盖与成本后再决定是否默认启用。
- 定位边界：仅补充非结构化公开信息，不替代行情/财务/股东等结构化 provider，不绕过 `data_refs` 校验；检索结果的动态性通过 evidence ID 与本次 run 的 raw payload 固定，报告只引用本次 run 证据。

### 6.2 测试与验证

- PM 编排需要覆盖：顺序、并行、依赖、失败、resume
- 辩论子图需要覆盖：轮数、输出解析、工具轮次上限
- 新角色需要覆盖：数据缺失、引用校验、PM 审核
- 继续保留真实模型 smoke，但离线测试应覆盖主要分支
- 扩大真实标的样本：每轮至少覆盖不同行业、市值和财报口径（美股 + A 股），同一标的在不同语言/表达下重复抽查
- 报告文本与格式无法完全控制，校验规则要适应模型的表达多样性：先以 warning 暴露候选，确认稳定后再升级为阻断

### 6.3 可观测性

- PM 日志中记录批次、并行角色、耗时和失败角色
- Reporter/Research Manager 记录模型调用轮次和工具轮次
- 报告中保留数据缺口和证据覆盖说明
- 数据改进建议统一写入 `outputs/data_feedback.json`，区分 `unread_existing`、`insufficient_fields` 和 `missing_capability`，报告只展示后两类中的高/中优先级项

### 6.4 流程状态与自动化验证

- 新增 `docs/flow-architecture.zh-CN.md`，固定端到端阶段、产物、缓存、resume、校验门禁和失败/重试边界
- 为 run 增加可读的流程阶段/状态，避免只靠文件是否存在推断 resume 行为
- 建立离线流程回归：fixture + fake LLM + 场景矩阵（fresh、resume、adjust、validation-only、RM 多轮、PM 审核/finalize）
- 统一输出 Markdown + JSON 格式化报告，便于反复多轮验证和定位修正点
- 本专项暂不继续扩大 validation 规则细节；规则完善按独立专项推进（见 §6.6）

### 6.5 Agent skills 与开发验证工具

- 项目级 skills 放在 `skills/<id>/SKILL.md`，配套 `scripts/` 和 `references/`
- 优先封装稳定 CLI/脚本，不复制业务逻辑
- 候选：`flow-verify`（流程回归）、`run-audit`（run 阶段/失败点审计）、`validation-triage`（校验汇总）、`derived-value-audit`（派生值公式/依赖/narrative 一致性）、`report-finalize-triage`（最终报告文本型校验修正）
- skills 输出统一为 Markdown + JSON，便于人和 agent 直接使用
- ralphflow 仅用于 OpenCode 开发期的执行/独立验证编排，不进入 tradingagents 运行时；用项目级自定义工作流驱动“流程文档 → 实现 → 测试 → 报告”
- **已落地（2026-12-31，用户确认发版前实施）**：全流程分析 skill `full-run`（`skills/full-run/SKILL.md` + `scripts/full_pipeline.py`，替代原候选名 `full-run` / `analyze-report`）
  - 已实现：`prepare`（市场/配置/语言建议、跨语言警告、blocking 预检、HK/未知标的拒绝）与 `run`（`run` → `status` → `assess_resume` 闸门 → `validation --suggest-corrections` → 默认 `confirmation_required` 停下写候选文件；`--auto-apply` 仅应用无歧义调整 → `report-finalize-triage` → `run --resume` → 最终报告与 `full_run_summary_*.json/.md`）；`tests/skills/test_full_pipeline.py` 11 cases；不直接调用 provider/LLM，不使用 `--allow-unverified`，不循环 resume。
  - 目标：在具备 agent 环境时，用一个 skill 串联“标的确认 → 配置建议 → 语言/输出确认 → `run` → 审计/校验 → 修订/豁免确认 → `run --resume` → 最终报告交付”。
  - 前置交互：由模型判断用户输入的标的代码/市场归属（如美股/A 股、是否需补全后缀），建议使用的配置（`config/default.yaml` / `config/default_cn.yaml` 或自定义）与输出语言，并就不确定项向用户提问确认。
  - 复用现有能力而非复制业务逻辑：`run-audit`（阶段/失败点与 `assess_resume.py` 闸门）、`validation-triage`（校验汇总与 `--suggest-corrections`）、`derived-value-audit`、`report-finalize-triage`（报告文本型修正）、V-005 逐项人工确认豁免（仅证据无法确认时，必须记录 `confirmed` + `allow_unverified` 与具体理由）。
  - 异常处理：遇到疑似程序 bug 时停止并给出诊断/选项，请用户决定“代理人工修订 / 等待程序修复 / 重启分析”，不自动绕过阻断；所有 `adjust`/豁免/程序修复后 `resume` 均保留审计记录（run_id、adjust 项、理由、证据、审批来源）。
  - 边界：默认 validation blocking 开启，禁止设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`、修改 `.env` 或伪造证据；不自动 commit/push/tag；输出结构化交接摘要与最终报告路径。
  - 说明：先作为 skill 文档 + 脚本编排落地，运行时核心仍由现有 CLI 与校验门禁承担。

### 6.6 真实标的样本与校验规则演进

模型输出的措辞、数字精度和单位写法不可控，规则必须按真实样本持续补充，而不是靠收紧提示词一次性解决：

- 样本扩展：Round 03+ 每轮增加不同行业、市值、交易所的标的（美股大盘/中盘、A 股主板/创业板、A+H），并保留 1–2 个已知数据缺口标的确认降级路径
- 表达变体：同一标的抽查重复 run 或另一种输出语言，收集真实写法差异（万亿/万亿元、亿港元、区间“X–Y亿”、约/超/近、全角数字、千分位）
- 模型差异：报告数值与措辞习惯与所用大模型强相关（本轮 10x 误报也部分来自模型的四舍五入/量级表达）。更换模型（例如 DeepSeek 较新版本）后需单独回归，由用户线下安排测试；本轮不调整测试用大模型，新模型结论出来后再决定是否增加“新模型轮”
- 匹配规则演进（按优先级）：
  1. 精度感知容差：按报告值有效位数决定容差（3 位有效数字约 5e-4），不再统一用 1%/0.1%
  2. 单位与表达归一：万亿、亿港元/亿美元、区间“X–Y亿”、近似词、全角与千分位
  3. 派生值重算：按 `formula` + `inputs` 实际计算并与 `value` 比对
- 候选方案（已记录、**暂不排期**）：metric-aware 金额匹配——解析 `financials_raw.csv` 行项目标签，按科目语境（营收/归母净利/存货/经营现金流…）比较数值，替代扁平数字池。跨数据源字段不统一（AKShare 中英文列名混排、yfinance 结构不同、`fundamentals_raw` 为 JSON），需先盘点各 provider 的科目命名与口径差异并确认映射不会误配，因此暂不安排实现；等 Round 03+ 样本统计出误报/漏报分布后，再决定是否在 v1.0 启用。设计草案见 `.planning/plan.md`（本地工作稿）
- 单位处理更包容方案（v1.x 候选，**暂不排期**；当前策略仍是遇到即补 `config/validation/units.yaml` + 必要时 V-005 人工豁免）：
  - 现状痛点：行业计量/量词是开放集合（台、套、部、只、艘、辆、架、座、份、笔…），仅靠 `units.yaml` 白名单逐个补不可控；真实样本已出现 `万台`（V-037）与 `万亿`（V-038）等写法。
  - 开源库候选（2026-12-21 记录；当时测试环境无法联网访问 PyPI/GitHub，需后续联网核实版本、许可证与中文覆盖）：Pint（成熟单位注册表/量纲换算，可自定义中文别名，但不内置量词）、Quantulum3（文本中 quantity 抽取，中文覆盖有限）、UDUNITS-2/`cf-units`（科学单位库）、`unitparser`（复合 SI 单位解析）、`cn2an`（中文数目字/万亿量级解析）、Babel/CLDR（本地化单位名，偏展示格式化）。没有任何库能直接覆盖中文量词，需自建分类/量词表。
  - 建议方向：区分「物理单位」（可交给库做量纲换算）与「计数/量词单位」（台/套/只/艘等开放集合）；量词按 `count/quantity` 维度处理、倍率 1（万/千/亿前缀组合），未收录量词在数值与 quote 逐字命中时降级 partial + warning 而非 `unsupported_unit` 阻断；配合 `cn2an`/自有解析覆盖中文复合大数。评估前先用真实样本统计误报/漏报分布，不改变 v1.0 默认阻断策略。
- 规则上线策略：新启发式先 warning，连续多轮真实样本无误报后再升级为 blocking；禁止用自动 /10 之类改写直接落盘
- 每个真实 run 暴露的表达差异都要回到规则或离线用例，避免同类误报重复出现

### 6.7 报告非结构化数值审核（v1.x 专项，v1.0 发版后实施）

> 定位：发版后专项群中的**报告文本侧**子项（§6.9 是校验机制与规则框架整合的总专项，本条只负责报告自由文本数字的抽取、对账与派生值重算，不再单独承担“重做校验机制”的职责）。

自由文本报告中的数字审核难以靠规则穷举；v1.0 只保留按真实样本的小幅迭代（§6.6），发版后作为 v1.x 独立专项，从“堆规则”转向“结构化 claim 对账 + 分层门禁”。

- 现状缺口：`data_refs` 已约束分析师结构化输出，但报告正文数字与 `data_refs` / 证据之间缺少通用对账。发版前已做最小定向修复：`report_numeric_scale` 单位归一支持 `元/万元/亿元/亿` 与英文 `billion/million CNY`，并按同角色、同 metric 的多日 refs 聚合做 10x 检查（600036 的 -59 亿 / 117.5 亿已能拦住）；`amount_in_number_index` 对大型扁平数字索引收紧 plain 容差，避免财报数字池巧合命中静音 `narrative_amount_scale`。仍存缺口：`narrative_amount_scale` 仍是 warning-only、不覆盖 fundamentals_analyst / report_generator / report_final；`news_fund_flow_scale` 声明了 narrative 但只检查 data_refs；`quote` 非逐字匹配时退化为“值在证据中出现过”（且未绑定 period/最新行，600036 PPI -2.5 命中旧行被判 verified），`partial` 不阻断；无 `data_refs` 或无 `cited_evidence` 时门禁为空。**§6.8.9 落地后**：`data_refs` 的派生计算已由 `tradingagents/evidence/derived_refs.py` 严格求值（公式/量纲/期间/容差），本条的“派生值重算”在 `data_refs` 侧不再是缺口，剩余缺口是**报告正文**中的派生数字（未进入 `data_refs` 的算术复述）与自由文本数字对账；二者共享同一求值内核，见 §6.9 的共享内核原则。
- 目标方向：
  1. **报告数字抽取器**：抽取 value、unit/scale（含 `$B/$M/$T`、`亿元`）、percent/pp、hedge（约/超/低于）、句子/span 和引用映射；按书写精度生成匹配区间；跳过日期、版本号、指标参数等非 claim 数字。
  2. **两级对账**：先做“报告数字 ↔ 已校验 `data_refs`”（高精度、优先阻断），再做“`data_refs` ↔ 证据”（补派生公式重算、百分比匹配限定到字段/quote、无 quote/source_path 不再直接放行）；未被任何 `data_refs` 覆盖的报告数字输出未溯源清单。
  3. **派生值重算**：按 `formula` + `inputs` 独立求值并与 `value` 比对。
  4. **分级门禁**：确定性算术/单位/量纲/公式/期间错误阻断；启发式候选保持 warning + 人工复核；`partial`、无 `data_refs`、全 partial 有明确策略；禁止自动改写报告数值。
  5. **可选语义辅助层（非阻断）**：仅对无引用或纯定性结论使用 NLI/事实一致性模型做辅助提示，不进入确定性阻断路径。
- 可借鉴的库与思路（先评估、再小范围引入，不直接放进阻断路径）：
  - 数字/单位解析归一：`quantulum3`（英文数量与单位）、`cn2an`（中文数字/单位）、`pint`（量纲换算）、`dateparser`/`dateutil`（期间）、`decimal`（精确金额比较）
  - 审计规则设计：`numaudit`（按书写精度匹配）、`numcheck`（rounded/hedged、同类型数字匹配）、`helix-grounding`（确定性无 LLM 校验）、`proofline`/`sheetclaim`/`andon-verify`（metric/basis/period 归属、三值判定、错误诊断、honesty block）
  - 公式重算：`simpleeval` / `sympy`
  - 语义辅助（非阻断）：`MiniCheck`、`RefChecker`、`FActScore`、`RAGAS` / `DeepEval`
  - 引入原则：优先吸收设计思路或小范围 vendor；评估 license、离线可运行、依赖体积、维护活跃度以及在本项目样本上的误报/漏报；0.1.x 单人维护包不直接作为核心依赖。
- 验证方式：用 R01–R03 真实 run + 注入反例（10x 中英文、错季度、派生算错、缺 `data_refs`、全 partial、百分比 100 倍、跨指标同值掩护）建立标注集，度量 precision/recall；新规则先 warning，连续多轮真实样本无误报后再考虑阻断。
- 非目标：不替换 `data_refs` 契约；不用 LLM 判 LLM 作为阻断门禁；v1.0 发版前不实施。
- 关联：§6.6、`.planning/plan.md` 中的 metric-aware 金额匹配设计草案（本地工作稿）。

### 6.8 发版后校验方向与疑难点：单位体系的语言分层与校验严格度反思

> **历史记录（2026-12-23）**：本节是 §6.8.9 发版前调整之前的讨论底稿，其中“当前策略不变 / 发版前不改代码”“`units.yaml` 冻结 + 遇到即补白名单”等表述已被 §6.8.9 的决定替代（直接引用不再要求单位注册表，`units.yaml` 只用于等价换算与派生量纲；v1.0 仍不改分域结构）。本节的 B 方案（共享核心 + 中英文语言层）、§6.8.6 的降级不利影响、§6.8.7 设计清单与 §6.8.8 分域配置仍留作 v1.x 候选，并并入 **§6.9 校验机制重构专项** 的输入与评估范围，不单独排期。  
> 2026-12-23 触发背景：12-22 三个真实 run 中两个失败（V-043 `report_numeric_scale` 终检误报、V-044 多日观察 quote 误判派生值），加上 V-036~V-042 的单位/计数类问题，几乎每个标的都会遇到单位相关校验失败。需要重新审视“继续补单位白名单”是否可持续，以及校验对单位的要求是否过严。

#### 6.8.1 现状与根因

当前单位体系是**单一语言混合白名单 + 结构匹配**：

- `config/validation/units.yaml` 一个文件混放中英文写法（amount 同时含 `元/万元/亿元/万亿` 与 `million/billion CNY/USD`；quantity 混放 `股/吨/台/套` 与 `shares/tons`；count 混放 `笔/项/honor(s)/transactions`），按 `_unit_key()` 做大小写/空格/标点归一后查全局 dimension/multiplier 表，**不区分语言**。
- 数字/单位扫描（`_iter_numbers_with_unit_labels` 等）对所有文本同时套用中英文后缀模式，与报告语言、证据语言无关。
- `unit` 字段在 `data_refs` 合同里同时承担**物理单位**（元、股、吨、平方米）、**语义类型标签**（`price`、`count`、`ratio`、`period`、`flag`）和**计数单位**（台、项、笔、honor(s)），而 `validate_data_refs()` 把“单位标签是否在白名单内”与“数值能否在证据中定位”绑在一起：`value_not_found` 后才用 `_unit_supported()` 区分 `unsupported_unit` 与普通 `value_not_found`，但两者都 `rejected` 阻断下游。
- 现实是中文量词/行业计量是开放集合（台/套/部/只/艘/辆/架/座/份/笔/项…），模型 `unit` 写法又自由，白名单天生追不上样本；许多失败并非模型编造数字，而是“单位词表未收录 / 维度归类不符 / 解析边界”导致的**误报**，而 `rejected` 阻断下游的代价很高。同时严格度并不一致：amount 维度的 quote 金额不匹配直接 reject，count 维度已改为语义匹配 `partial + warning`，未知单位却仍 reject。

#### 6.8.2 问题一：单位配置与校验器是否按语言拆分

- 需求真实存在：中文侧有 `万/亿/万亿`、中文数词、量词/行业计量词；英文侧有 `bn/mn/k`、复数、`US$3.2 billion`、`$B/$M` 等，解析规则与别名天然分语言。
- **但不建议拆成两套独立事实源**（如 `units.zh-CN.yaml` 与 `units.en-US.yaml` 各自维护 dimension/multiplier）：
  1. 同一 run 存在跨语言场景（zh 报告引用英文 provider 字段、en 报告引用 A 股中文证据；Round 01–08 已覆盖交叉语言），校验查找的是**证据/quote 原文**，不能只按报告语言选表；
  2. 两套文件重复维护 dimension/multiplier，容易出现类似 i18n catalog 的双边漂移，而单位映射错了会直接影响 10x/单位换算这类阻断判断；
  3. 共享概念（货币、股数、吨、面积、百分比、价格、倍率、维度定义）本就与语言无关。
- 若决定做语言分层，推荐**共享核心 + 语言别名/解析层**：
  - 共享核心：canonical unit ID、dimension、multiplier、量纲换算规则（与语言无关，单一事实源）；
  - 语言层：`aliases.zh-CN` / `aliases.en-US`（或语言标签字段），声明别名、中文数词/万亿写法、量词、英文缩写与复数；校验器按语言选择**别名与文本解析语法**，但查表仍落到同一个 canonical 单位；
  - 扫描证据/quote 时不能只看报告语言：至少同时启用中英文数字与单位模式（现有实现实际已如此），避免跨语言证据漏匹配；
  - 语言层文件可用 i18n 式 parity 测试保证键对齐，但核心 dimension/multiplier 不得复制两份。
- 第三方库只用于解析，不作为事实源：`cn2an`（中文数词/万亿）、`Pint`（物理单位量纲）、`Quantulum3`（英文数量抽取）；中文量词仍需自建分类表。

#### 6.8.3 问题二：校验对单位的要求是否过严

- 校验的目标应区分两类信号：
  - **强事实信号**（适合阻断）：证据 ID 不存在/不可用、`source_path` 不匹配、数值在证据中确实找不到（含单位换算后）、可确认的 10x/0.1x 量级错误、明确的派生值缺 `formula`/`inputs`、报告终检可确认的换算错误；
  - **弱/词表信号**（不适合直接阻断）：单位标签不在白名单、单位维度与 metric 归类不一致、量词未收录、period/basis 未核实、阈值/近似表达。
- 现状把弱信号（单位词表）升级成了阻断门禁，等于要求校验器具备完备的双语单位/量词知识库——这已接近一个独立的 NLP/单位归一化项目，超出本项目“分析流程 + 证据校验”的原始范围，也是“几乎每个标的都卡单位”的结构性原因。
- 建议方向（按投入从小到大，发版后先做统计与边界策略，目标方案见 §6.8.5 讨论结论：倾向 B）：
  - **A. 数值锚定优先，单位降级为换算/标注（低成本，后续作为 B 的受限兜底而非终态）**：先判断数值能否在证据/quote 中以任意已支持写法逐字或换算命中；命中但单位标签未收录/维度不匹配时，输出 `partial + warning`（如 `unit_unrecognized`），不再 `rejected`；仅在数值确实无法定位时才 `rejected`。`amount` 维度保留可确认的换算阻断（10x/0.1x），未知计数/量词不再扩白名单。同步调整 `partial` 的语义展示（区分“单位未识别/期间未核实/阈值边界/语义计数”），避免报告和用户把 `partial` 当成错误。
  - **B. 分层双语单位注册表（中等成本，2026-12-23 讨论倾向的目标方案）**：若后续确认“单位正确性”本身是产品需求（例如要拦截把“台”写成“亿元”的维度错误），再落地 6.8.2 的共享核心 + 语言层方案，并补 metric→dimension 映射；仍需统计误报/漏报后再决定是否把维度错误升级为阻断。
  - **C. 完整单位/数量 NLP + metric-aware 匹配 + 派生值重算（高成本）**：与 §6.7 报告非结构化数值审核高度重叠，作为独立专项评估，不默认纳入 v1.x 主线。
- 决策前先量化：按 `failure_kind`（`unsupported_unit` / `value_not_found` / `dimension_mismatch` / `derived_unverified` / `threshold`）和“模型真错 vs 校验误报”统计 5–10 个真实 run，再决定白名单是否冻结、是否引入 B；新规则/降级策略仍遵循“先 warning，连续多轮无误报再考虑阻断”。
- ~~当前策略不变：v1.0 仍按样本小幅修规则 + 必要时 V-005 人工豁免；§6.6 的“遇到即补 `units.yaml`”仅作为发版前临时止血，发版后优先评估 A 方案。~~ **（已由 §6.8.9 替代，2026-12-26 晚决定）**：v1.0 发版前即调整 `data_refs` 校验重点——直接引用按证据内容与单位一致接受（不进注册表），派生计算严格校验；`units.yaml` 只作等价换算与派生量纲输入，v1.0 冻结。A/B/C 三方案的严格度取舍并入 §6.9 专项统一评估。

#### 6.8.4 待决疑难点

- `unit` 字段合同是否拆分“物理单位”和“语义类型/计数单位”（避免 `price`、`count`、`台` 混用）；
- 跨语言证据匹配时，报告语言与证据语言不一致的校验文案和提示语言如何取舍；
- 中文量词开放集合的边界（只识别倍率前缀 vs 识别量词本身）；
- `partial` 承载多种含义后，PM/Reporter 的“必需披露”和最终报告展示是否需要区分类型；
- `report_numeric_scale` 目前仅以 `verified` 引用作阻断依据，若上游大量 `partial`/阈值引用，报告 10x 漏检如何兜底（与 §6.7 两级对账衔接）。

#### 6.8.5 三方案比较（2026-12-23 讨论补充）

用户倾向 **B（共享核心 + 中英文语言层）**；但 B 要落地，仍需把单位合同、映射与兜底策略细化清楚。三方案对比如下（A = 数值锚定优先、未知单位降级；B = 分层双语单位注册表；C = 完整单位/数量 NLP + metric-aware + 派生值重算）：

| 维度 | A：数值锚定优先，未知单位降级 | B：共享核心 + 中英文语言层 | C：完整 NLP/单位引擎 |
|---|---|---|---|
| 核心能力 | 数值在证据中可定位即通过；单位仅做已知换算，未知/不符转 `partial + warning` | canonical 单位 ID + 共享 dimension/multiplier + 语言别名/解析层；可识别倍率、维度与量词 | 自然语言数量抽取、单位/量纲推理、metric-aware 匹配、派生值重算 |
| 误报（false positive） | 明显下降，但依赖“数值可定位”的准确度；开放量词不再阻断 | 下降更系统；可区分“未知单位 / 维度不符 / 倍率错误” | 理论最低，但抽取/匹配错误会引入新的误报 |
| 漏报（false negative） | **最高**：单位量级错、维度错可能被 `partial` 放过（见 §6.8.6） | 低–中：已知单位可查倍率与维度；未知量词仍靠兜底策略，存在边界 | 最低，但依赖映射/口径与评估集，不能保证零漏报 |
| 改动范围/成本 | 小：改 `validate_data_refs` 的失败分级与 `failure_kind`、文案、测试 | 中：单位 schema、双语别名层、解析器、映射表、迁移 `units.yaml`、parity 测试 | 大：依赖库评估、抽取器、映射/口径盘点、重算框架、标注集，独立专项 |
| 维护成本 | 低（停止扩白名单），但技术债与统计盲区长期存在 | 中：从“加白名单”转为维护 canonical 核心 + 语言别名 + metric 映射，需要 owner 和回归样本 | 高：库/规则/映射/模型多线维护，解释性和稳定性压力大 |
| 语言与跨语言 | 不解决语言分层，只把未识别标签降级 | 原生支持：共享核心 + 语言别名/解析层，跨语言证据同时启用双语语法 | 依赖所选库，中文量词/混合语料仍需自建 |
| 对 `report_numeric_scale` / §6.7 | 不利：`verified` 引用减少，10x 报告终检更依赖 PM 审核 | 有利：可继续提供精确 verified 单位与倍率，为报告数字对账打基础 | 最有利，但与 §6.7 范围重叠 |
| 迁移/兼容 | `partial` 语义膨胀，skills/validation-triage/文案/测试需同步改 | 保留现有拒绝语义，新增 canonical ID/别名层，可灰度迁移 | 基本重做校验路径，风险与迁移量最大 |
| 适用阶段 | 发版前临时止血或作为 B 的兜底子集 | **发版后 v1.x 优先候选** | 不默认进 v1.x，视产品化需求另立专项 |

结论：**以 B 为目标，但 B 必须内嵌 A 的“未知单位兜底”作为边界策略**——否则开放量词集合仍会让 B 在真实样本上继续误报；同时保留强事实信号的阻断能力，不能整体退化为 A。2026-12-26 补充按业务域拆分配置 + 运行时合并注册表（见 §6.8.8），与 B 的语言层正交叠加，不另起炉灶。

#### 6.8.6 若采用“单位降级校验”（A 或 B 的兜底路径）的不利影响

把单位问题从 `rejected` 降为 `partial + warning` 能显著降低误报，但代价需要明确：

1. **真实单位/量级错误被放过（漏报）**：
   - 证据是 `3.2 亿元`，模型写成 `3.2 万元` 或使用未收录单位 `亿元(含税)`：若未知单位降级且数值 `3.2` 能在 quote/证据中定位，可能只标 `partial` 而放行下游，最终报告金额量级错 10x/1000x；
   - 维度错误：把“客户 3 家”写成“3 亿元”、把“产能 3 万吨”写成“3 亿元”，未知单位或空 dimension 时不再触发 amount 维度的 quote 金额校验，仅靠数值出现即可通过；
   - 单位前缀未识别时（如新写法 `万手`、`亿股` 的变体），倍率按 1.0 处理，数值定位可能命中错误量级的裸数字。
2. **`partial` 语义被稀释、告警疲劳**：大量 ref 常态化 `partial` 后，用户/PM/Reporter 难以区分“期间未核实”“阈值边界”“语义计数”“单位未识别”，报告披露“存在未核实项”失去区分度，真正需要人工确认的项被淹没。
3. **下游传播风险**：`partial` 默认 `downstream_allowed=true`，错误单位/量级会进入 RM、Trader、Risk 和报告；下游角色主要消费上游结论而非逐条复核 `data_refs`，PM 审核也难以逐项发现。
4. **报告终检能力被削弱**：`report_numeric_scale` 目前只用 `verified` 引用作硬拒绝依据；`partial` 增多会使可用于拦截报告 10x 换算错误的精确引用减少，漏检更依赖 PM 审核（与 §6.7 两级对账缺口叠加）。
5. **数据质量度量与决策失真**：`unsupported_unit` 与“真错”混在一起后，无法按失败类型统计误报/漏报，后续难以判断单位体系是否改善；`failure_kind` 变化还会影响 `validation`/`adjust --suggest-corrections`/skills/测试和 i18n 文案。
6. **校验反馈变弱，模型行为退化**：拒绝信号消失后，模型更随意填写 `unit`（例如混用 `price`、`count`、`台`），长期看单位问题不收敛，反而增加报告审阅成本。
7. **V-005 人工豁免的审计价值下降**：原本用于少量边缘项的逐项确认，在 `partial` 常态化后不再是显著的人工把关点，审计痕迹被弱化。
8. **临时方案固化风险**：A 只改变分级、不解决语言/单位解析，若长期停留 A，跨语言证据、万亿/英文缩写、量词扩展仍靠补丁，后续再转 B 需要二次迁移。
9. **金融场景后果不对称**：金额/股数单位错 10x 对结论影响大，而 `partial + warning` 是否被用户看见取决于报告披露与人工审阅，误放行成本高于多一次人工确认。

因此即使走 B，降级兜底也只能限定为：**数值与 quote/证据逐字（或经明确倍率换算）强命中、且不涉及 amount 等可解析量纲的倍率冲突**；`amount` 的 10x/0.1x 错误、`source_path` 不符、数值确实不存在仍应阻断。若无法满足这些前提，宁可保留拒绝并输出明确的“单位未收录”诊断，而不是静默降级。

#### 6.8.7 B 方案需进一步细化的内容（发版后设计清单）

若确定推进 B，需先细化以下设计，再改代码：

1. **单位合同**：拆分“物理单位/量纲”与“语义类型/计数单位”；明确 `unit` 字段允许值与规范写法，是否保留 `price`/`count`/`ratio`/`period`/`flag` 作为语义标签，避免和物理单位混用。
2. **canonical 核心 schema**：单位 ID、dimension、multiplier、是否可换算、别名归属；现有 `units.yaml` 中 amount/quantity/area/ratio/period/count/price/flag 的迁移映射，内置 fallback 与配置的优先级。
3. **语言层格式**：`zh-CN` / `en-US` 别名与解析规则如何声明（前缀倍率 万/千/亿/万亿、中文数词、量词；英文 `k/mn/bn/tn`、复数、`US$`/`HK$`、`$B/$M`）；文件命名、parity 校验、未知语言回退策略。
4. **解析与匹配顺序**：跨语言扫描（证据语言 ≠ 报告语言）、数字+前缀+单位的边界、千分位/全角、百分比与小数比率、负号/区间/近似词、单位歧义（`m`/`b`/`k`、`点`、`份`）的优先级与冲突处理。
5. **metric→dimension 映射**：来源（共享 evidence type 配置还是独立文件）、中英文 metric 自由文本如何匹配、映射冲突/缺失时是 warning 还是拒绝；避免把映射误配变成新一类误报。
6. **开放量词策略**：哪些量词进核心、哪些按“未知计数单位”处理；未知量词与数值逐字命中时的兜底边界（partial + warning 的前提条件与禁止降级情形）。
7. **失败分级与文案**：`failure_kind` 分类（`unit_unrecognized` / `dimension_mismatch` / `scale_mismatch` / `value_not_found` / `derived_unverified`）、`partial` 子类型、i18n 双 catalog 文案、报告/PM 审核的披露规则。
8. **迁移与验证**：用历史真实 run + 注入反例（中英文 10x、维度错、单位前缀错、跨语言证据、开放量词）建立回归集；统计 precision/recall 与误报/漏报分布；保留 `validation-only` 调试能力，不改变默认阻断原则。
9. **范围边界**：B 只解决单位/量纲与别名解析，不承担报告自由文本数字抽取与派生值重算（仍归 §6.7）；不引入重型 NLP 依赖作为阻断路径，`cn2an`/`Pint` 等仅作解析辅助并评估许可证/离线可用性。

#### 6.8.8 2026-12-26 讨论补充：按业务域拆分单位配置 + 运行时合并注册表

> 2026-12-26 记录，**仍属 v1.0 发版后 v1.x 设计讨论**（本项单位配置分域/注册表 B 方案仍留 v1.x；v1.0 发版前只按 §6.8.9 调整 data_refs 校验重点，不改 `units.yaml` 分域结构）。触发背景：Round 12 混元批次 BUG-R12-003/V-071（`profit_attribution` 把 `倍` 比率 ref 当净利润金额）再次暴露 `units.yaml` 单文件混合通用量纲、业务域口径与中英文别名的维护痛点。用户提出按内容类型分文件维护、run 开始时合并为单位注册表；结论是与 §6.8 的 B 方案（共享核心 + 语言别名层）合并考虑，方向成立。

- **拆分原则：共享核心 + 分域片段 + 语言别名层（正交叠加）**，而非彼此独立的财务/公共两套事实源：
  - **core（共享核心）**：canonical unit ID、dimension、multiplier、换算规则，单一事实源；如 `亿元 = 1e8 CNY`。
  - **domains（业务域片段）**：`financial`（财务：元/万元/亿元、%、倍、元/每股、毛利率/ROE/经营现金流/净利润等 metric→dimension 提示）、`general`（通用计数、数量、面积、周期、价格）、可选 `market` 等；域文件**只引用 canonical ID 并声明指标口径期望**，不重复定义倍率。财务域可显式标注哪些指标属于 ratio/倍（如 `经营活动净现金/净利润 → 倍`），从源头减少“比率当金额”一类误判。
  - **aliases（语言层）**：`zh-CN.yaml` / `en-US.yaml` 声明别名、前后缀倍率（万/千/亿/万亿、k/mn/bn/tn）、数词、复数、量词；与 §6.8.2 一致，**校验解析证据/quote 时必须同时启用中英文别名层**，语言层主要用于提示、展示与输出规范，不能按报告语言裁窄证据匹配范围。
  - 示意目录：`config/validation/units/core.yaml`、`domains/{financial,general,...}.yaml`、`aliases/{zh-CN,en-US}.yaml`（最终命名与放置位置以实施设计为准）。
- **运行时合并规则**：
  1. **默认加载内置全部域**（不按 preset/报告语言裁剪，避免新闻/宏观/行业证据同时出现多域单位时漏识别）；
  2. **合并优先级固定**：core → domains → aliases；后续若支持用户/插件扩展，只能扩展别名或 metric hint，不得静默覆盖 core 倍率；
  3. **冲突显式检测**：同一别名指向不同 canonical 单位、同一 canonical 定义不同倍率、或 domain 引用不存在的 unit ID 时显式报错/警告，禁止“后文件覆盖前文件”静默通过；
  4. **运行时快照可审计**：run 开始时合并并生成运行时注册表（或摘要/哈希）写入 run 目录（类似 `effective_config.yaml`），便于复盘该 run 实际使用的单位表版本；
  5. **不沿用 import 时全局单次加载**：当前 `data_refs.py` 在模块导入时 `_load_units_config()` 一次；v1.x 宜改为由运行上下文构建注册表对象并按合并内容哈希缓存，避免多进程/多配置下全局状态漂移。
- **边界与配套**：分域本身不解决开放量词与单位误报的全部问题，仍搭配 §6.8.5 B 方案与 §6.8.6 受限兜底（未知量词仅在数值/quote 强命中且不涉及 amount 等可解析量纲倍率冲突时 `partial + warning`；`amount` 的 10x/0.1x、`source_path` 不符、数值确实不存在仍阻断）；新增 metric→dimension 映射先 warning，连续多轮真实样本无误报后再考虑阻断。
- 该补充并入 §6.8.7 设计清单一起细化（目录结构、合并优先级、冲突检测、运行时快照、metric→dimension 映射），**v1.0 保持 `config/validation/units.yaml` 冻结不变**。

- 关联：§6.6（单位/量词候选库与当前策略）、§6.7（报告非结构化数值审核）、V-071（BUG-R12-003，比率单位过滤）。

#### 6.8.9 2026-12-26 晚间决定：发版前调整校验重点（直接引用绑定证据、派生计算严格校验）

> 2026-12-26 晚间记录，**用户明确要求在 v1.0 发版前实施**；本决定替代 §6.8.3「当前策略不变」中“发版前不改”的表述。单位配置分域/运行时注册表（§6.8.8）与完整 B 方案仍留 v1.x。
> 触发：用户晚间新跑 3 只标的仅 1 只通过——`002645` 通过（`20261226_104932_431dfa`）；`300308`（`20261226_121526_669300`）news R07 涨跌幅 `-6.38%` 对证据 `6.38%` 报 `value_not_found`；`600392`（`20261226_130426_9175ab`）news/sentiment 引用“52 万手”报 `unsupported_unit`（另有证据 26/28 的失败尝试 `20261226_130313_cab967`）；`002011`（`20261226_131233_8781b7`）news `千万级订单` 取 1000 万元报 `value_not_found`、CPI/PPI 报 `source_path_mismatch`。3 只 1/3 的通过率若放大到全市场会更低，产品体验不可接受，因此不能等到 v1.x 再处理。

- **核心方向**：校验重点从“所有 `data_ref` 的单位都要进全局注册表并做完整单位换算”转向**派生计算**：
  - **直接引用证据数据**：报告值与单位只要能确认与证据数据内容一致（同值、同语言原文或可明确确认的等价单位表达），即可接受；不再要求该单位必须存在于全局单位注册表，也不强求完整的中英文/行业量词换算覆盖。校验仍以 `evidence_id` + `source_path`/`quote` 绑定证据为准，保留明显跨维度冲突（如股数写成金额、`%` 写成股数）与可确认 10x 量级错误的阻断。证据原文是近似/概念表述（如“近九成”“千万级”“近52万手”）且报告沿用原文或可确认等价换算（如“九成”→90%）时按直接引用处理，结果可为 `partial` + warning、不阻断；**模型把近似表述改写成精确数字（如“近九成”→89.3%/90.0%）属于概念转换，不按直接引用原文处理**，进入派生/转换路径（需 `formula`/`inputs` 或证据依据），无依据的精度仍拦。
  - **派生计算值**：继续由程序严格校验 `formula`/`inputs`、输入证据可追溯、量纲/单位换算、计算结果与输出单位、期间口径一致。典型如持股比例 = 持股数 / 总股本 × 100：输入单位是股、输出单位是 `%`，属于派生路径，不能按“与证据单位一致”放行；程序校验其计算公式的正确性。
- **数据源与报告语言默认组合**：推荐 AKShare 分析 A 股 → 中文报告（`zh-CN`）；Yahoo 分析美股 → 英文报告（`en-US`）。跨语言报告（如 A 股英文报告）不推荐，因为单位/量词/术语转换不可穷举（英文报告里仍可能混入中文单位）。该使用建议需在用户文档（`README.zh-CN.md`、`user-guide.zh-CN.md`、`configuration.zh-CN.md`、`user-faq.zh-CN.md` 等）中体现，**等程序方案确定后再改文档**。若报告沿用证据原文单位（如英文报告保留中文单位），只要证据绑定正确即通过事实校验；语言风格问题按 warning/报告质量处理，不作为阻断错误。
- **待细化设计点（实施前确认）**：
  1. `data_refs` 如何区分直接引用与派生计算：显式 `kind` 字段或按 `formula`/`inputs` 是否存在推断；兼容旧输出、缓存与 `adjust` 记录。
  2. 直接引用校验：`source_path`/`quote` 绑定、同语言原文比对、等价单位表达的接受边界、明显跨维度冲突与 10x 量级错误的最小阻断集；负号（“跌6.38%”）、阈值/近似表达（“千万级”“近52万手”）、`source_path` 指向同值不同字段（如 CPI 环比 vs 同比）如何处理。
  3. 派生校验：公式解析与求值（或受控算式）、输入单位/量纲检查、输出单位与容差、百分比与小数比例、单位换算错误仍阻断。
  4. 失败分级与 i18n 文案、`validation` / `adjust` / skills 与报告披露的同步；`report_numeric_scale` 等报告终检规则与 `partial` 增多的衔接。
  5. 回归集：用 Round 12 九只 + 晚间 3 只（`002645` / `300308` / `600392` / `002011`）与历史 run 回放，验证误报下降且真实错误（10x、跨维度、公式错）不漏；默认阻断原则不变，不得以 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 作为方案。
- **实施落地记录（2026-12-27/28）**：按此决定落地的改动为 `tradingagents/evidence/record_dates.py`（日期归一化与视图排序）、`tradingagents/evidence/derived_refs.py`（新增严格派生求值器）、`tradingagents/evidence/data_refs.py`（单一入口、直接引用匹配流水线、派生接线、`reason_code` 与可执行修正），以及 i18n / CLI / 内置规则 / skills / 分析师模板 / `flow_selftest` 同步；旧 run 丢弃不做迁移，验收以分类反例矩阵 + 全新真实重跑为准（见 `docs/test-reports/v1.0/data-refs-direction/`）。本节其余“待细化设计点”中已由最终方案（`.planning/tasks/prerelease-20261226-round12-validation-direction.md` A–G 节）确认的事项不再重复列出，未纳入 v1.0 的单位分域/完整 B 方案归入 §6.9。
- **代码落地状态（2026-12-28 代码会话收尾）**：`data_refs.py` 单一入口（绑定 → 情景假设 → 派生 `derived_refs.py` → 直接引用）完成，移除直接引用的 `_unit_supported()` 门禁（保留 `_unit_supported()` 导出与行为），未知单位仅字面匹配、近似/阈值锚点 `partial`、方向推断 `sign_inferred`、`source_path` 当前视图唯一恢复 `source_path_recovered`、非逐字 quote 仅 `partial`/兜底、跨维度 `unit_dimension_mismatch`、精度造假 `precision_unverified`；派生统一 `derived_unverified` + `reason_code`（`formula_invalid`/`input_missing`/`dimension_mismatch`/`unit_mismatch`/`period_mismatch`/`basis_mismatch`/`value_mismatch`/`precision_unverified`/`cycle`）与 `suggestion_adjustment`；i18n 双语 `validation.data_refs.*` 由 41 个扩展为 69 个（全套 754/754 对齐）；`validation` CLI 与内置规则展示 `[reason_code]`；`skills/derived-value-audit/scripts/audit_derived.py` 复用 `derived_refs.py`，4 个 skills 文档同步；5 个分析师模板与 Reporter/PM 提示词最小更新（近似值保持定性，不新增报告终检阻断规则）；`flow_selftest` 增 direct/derived 两个场景（共 11 个）；`report_numeric_scale._collect_refs` 保持仅 `verified`。验证：`py_compile`、`tests/evidence tests/validation tests/run` 287 通过、`selftest --suite flow` 11/11、反例注入器 44/44、双语 CLI 通过。
- **验收通过（2026-12-29）**：BUG-DRD-001..012 全部 `fixed_verified`（其中 007 归母口径标签、008 派生期间/口径归一、009 `source_path` 记录日期全字段扫描、010 跨期派生期间匹配、011 `低开/高开` 方向词、012 收紧「计算」类派生标记）；44/44 反例矩阵、flow selftest 11/11、pytest 380 passed、i18n 754/754 对齐；四只全新真实 run 全部通过报告审计且 `rejected=0`（300308 `20261228_113750_b33b0a`、600392 `20261228_151509_88f7b7`、002011 `20261229_015408_dc45f9`、AAPL 英文 `20261228_131648_8365a3`）。程序层独立只读回归报告见 `docs/test-reports/v1.0/data-refs-direction/program-regression-20261229.md`；非阻断观察项（AAPL 英文报告免责声明模板硬编码中文、`走低/走高` 与英文方向词、`计算方式` 标记、300308 表格行 `元/股` 裸数字路径）记录在 `docs/test-reports/v1.0/data-refs-direction/README.md`。用户文档与开发文档已同步更新；旧 run 丢弃不迁移。
- 关联：§6.7（报告数值审核/派生值重算）、§6.8.3~§6.8.8、§6.9（发版后校验机制重构与规则框架整合专项）、V-005/V-072、`docs/test-reports/v1.0/round-12/verification/round12-report-evidence-audit.md`。

### 6.9 发版后重点攻坚专项：校验机制重新抽象 + validation rule 框架整合

> 2026-12-28 记录，**用户指定的 v1.0 发版后首个重点攻坚专项**。原则：发版后不再在现有 `data_refs.py` 上继续零散打补丁，而是结合已有 validation rule 框架重新抽象出一套校验机制，并评估 `data_refs` 内部逻辑与独立校验规则两种机制的整合方式。  
> 背景：§6.8.9 的发版前调整把直接引用/派生校验统一进了 `data_refs.py`（单一入口 + 流水线 + `derived_refs.py`），短期解决了真实 run 误报，但也让 `data_refs.py` 同时承担分类、匹配、阈值、方向、路径恢复、量纲求值、失败分级与修正建议，体量继续膨胀；与此同时 `tradingagents/validation/` 已有独立规则框架（`RuleEngine`、`config/validation_rules/` 预置规则如 `report_numeric_scale`、`news_fund_flow_scale`、`profit_attribution`、`period_label`、`narrative_amount_scale`、`holder_concentration`）与 `data_ref_validation` 聚合结果。两套机制边界模糊，已出现重复校验、同一事实双报错、阻断归属不清的风险，且 §6.6/§6.7/§6.8 的零散规则演进难以持续。

#### 6.9.1 要解决的问题

1. **职责混杂**：`data_refs` 是规则框架注册的第一个内置规则（`tradingagents/validation/builtin/data_refs.py`，`stage=analyst_output`），但内部实现了完整校验引擎；其他独立规则又各自重新扫描 `data_refs`/报告文本，缺少共享能力。
2. **两种机制并存**：
   - 机制 A：`RuleEngine` 规则（`priority`/`stage`/`roles`/`severity`/`blocking`/`fields`，声明式 YAML 或 Python `check()`），结果进 `fields["rule_validation"]`；
   - 机制 B：`validate_output_data_refs()` / `validate_data_ref()` 在 `RoleRunner` 直接产出 `data_ref_validation`（`verified/partial/rejected/exempted`、`downstream_allowed`），并被 `adjust`、V-005 豁免、`--suggest-corrections`、`report_numeric_scale._collect_refs`、skills 和下游阻断消费。
   - 两者都在 `analyst_output` 阶段运行，`builtin/data_refs.py` 只是把 B 的 rejected 包成 A 的 issue，存在“B 先判定、A 再复述/补充规则再判一次”的双层结构。
3. **重复与矛盾风险**：同一 ref 可能被多条规则检查（`data_refs`、`news_fund_flow_scale`、`profit_attribution`、`period_label`、`report_numeric_scale`），可能出现同一 failure 两条 issue、不同规则给出不同严重级、阻断由谁负责不明确；规则顺序目前“冲突不自动消解，由作用域/开关/severity 逐案处理”。
4. **缺少统一策略对象**：`docs/flow-architecture.zh-CN.md` §9 缺口 9“校验门禁分散在 RoleRunner、PM review、finalize，缺少统一策略对象”；阻断阈值、失败分类、豁免范围、单位注册表、启发式 warning→blocking 升级条件散落在代码、`units.yaml`、配置、i18n 与提示词中。
5. **共享能力重复实现**：日期归一化、单位/量纲、数值匹配、公式求值、近似/阈值锚点、路径解析在 `data_refs.py`、`derived_refs.py`、`record_dates.py`、`report_numeric_scale.py`、各预置规则、`skills/derived-value-audit/scripts/audit_derived.py` 中各自实现或半复用，仍有漂移风险；§6.7 报告数字抽取/两级对账、§6.8.8 单位分域注册表都将接入同一组能力。
6. **单位语义边界隐患（2026-12-29 Round 13 观察，并入本专项评估）**：`config/validation/units.yaml` 的 `ratio` 维度同时包含 `%`、`倍`、`x`、`times`、`bps`、`ratio`，而 `tradingagents/evidence/derived_refs.py` 的 `_dim_vector()` 把 `ratio` 维度按空向量 `{}`（无量纲）处理；派生 ref 在 `倍`/`%`/`ratio`/`x` 之间切换单位且数值不变时不会触发 `dimension_mismatch`（实测 `0.522` 的 vol/vol 写 `倍`/`%`/`ratio`/`x` 均 `verified`，但 `0.522 倍 ≠ 0.522%`）。真实 run 中 `倍`/`x`/`%` 多为合理用法，隐患只在「换单位但数值未换算」时暴露；与 §6.8.8 的「单位合同：拆分物理单位/量纲与语义类型/计数单位」同源，随共享内核的单位子系统一并评估（是否区分 ratio 语义子类/百分比 vs 倍数、`_dim_vector` 是否保留 ratio 量纲）。记录见 `docs/test-reports/v1.0/round-13/README.md` §5。

#### 6.9.2 目标原则：共享内核 + 子规则 + 统一仲裁

- **共享内核（单一实现，只被调用不重复写）**：
  - 日期/期间归一化（复用 `record_dates.py` 并统一入口）；
  - 单位/量纲注册表与换算（吸收 §6.8.8 分域 core/domains/aliases 设计，run 级快照可审计）；
  - 数值/文本匹配（字面相邻、等价换算、近似/阈值锚点、方向符号、路径解析与语义冲突检测）；
  - 公式 AST 解析、量纲代数与求值、容差（复用 `derived_refs.py`）；
  - 证据记录定位与视图排序（`read` 视图与校验器全量视图索引一致）。
- **子规则单一职责**：把“一个 ref 怎么判”拆成若干只做一件事的子规则，例如
  - `binding`（evidence_id 存在/可用/未知证据）；
  - `direct`（直接引用匹配：quote → source_path → 全文 → 阈值/近似 → 等价/方向）；
  - `derived`（派生求值、输入可追溯、量纲/期间/口径、精度）；
  - `report_*`（报告侧规则：`report_numeric_scale`、`narrative_amount_scale`、报告数字抽取与两级对账）；
  - 领域口径规则（`news_fund_flow_scale`、`profit_attribution`、`holder_concentration`、`period_label` 等）。
- **统一仲裁**：
  - 同一 ref 同一时刻仅有一个“主判定”（direct 或 derived 或 binding 失败），其余子规则只产出诊断/建议，不改变主状态；
  - 同一 failure 只由一个规则产出正式 issue（明确 owner 规则，其他规则不得重复报同一 fact）；
  - 规则声明优先级、作用域（stage/roles/fields/evidence_types）、输入输出合同（消费哪个内核结果、输出什么 issue 类型）；
  - 冲突检测告警（同 fact 多规则判定不一致、重复 failure、严重级冲突）而不是静默覆盖；
  - `data_ref_validation` 对外聚合合同保持稳定（`verified/partial/rejected/exempted`、`downstream_allowed`、`failure_kind`/`reason_code`、`suggestion_adjustment`），确保 RoleRunner/adjust/V-005/`--suggest-corrections`/报告终检不需要随内部分拆改动；
  - 集中配置：单位注册表、失败分类、阻断阈值、豁免范围、启发式 warning→blocking 升级条件、各子规则启停与 severity。

#### 6.9.3 两种机制的整合方案（待评估，不预设结论）

- **方案 1：内核 + 规则框架统一承载**（倾向候选）：把直接/派生等子规则做成 `RuleEngine` 规则（或规则组），由统一仲裁器合并为一份 `data_ref_validation` 聚合结果；`builtin/data_refs.py` 退化为聚合适配器；`--suggest-corrections`/adjust 从仲裁结果生成。
- **方案 2：保留 `data_refs` 聚合器，独立规则只做增量**：`data_refs` 继续作为 ref 主校验唯一入口，独立规则通过共享内核只消费其判定结果并只负责报告侧/领域口径，禁止重新扫描 ref 做重复判定；风险是聚合器仍然偏大。
- **方案 3：完全并入规则框架**：取消 `data_ref_validation` 独立聚合，全部以 issue 表达、由框架统一阻断；需要评估对 RoleRunner 阻断合同、V-005 豁免、`downstream_allowed`、`adjust`/skills/CLI 的破坏性，迁移成本最高。
- 评估维度：与现有 `RuleEngine`/`RuleContext`、`config/validation_rules/` 与插件 `plugins/validation_rules/` 兼容性；对 `data_ref_validation` 聚合合同和下游消费点的改动量；冲突/重复检测能力；可测试性与正反例矩阵覆盖；性能（全量证据扫描次数）；单位分域注册表（§6.8.8）与报告数值审核（§6.7）的接入方式。

#### 6.9.4 实施前准备与验收标准

- **先建回归资产再动结构**：把 §6.8.9 的分类反例矩阵（`docs/test-reports/v1.0/data-refs-direction/`、`.planning/archive/tests-pre-normalization-20261229/manual/data-refs-direction/counterexamples.json`）扩展为长期回归集，覆盖正例/反例/边界（10x、跨维度、公式错、期间/口径冲突、方向相反、精度造假、路径恢复、阈值/近似、未知单位、跨语言、报告 10x、领域口径），新旧路径对同一回归集结果一致或有明确审批的差异。
- **分阶段**：① 抽取共享内核并对齐 `derived_refs.py`/`record_dates.py`/`data_refs.py`/`audit_derived.py` 实现；② 子规则拆分与统一仲裁；③ 评估并落地两种机制整合（默认遵守 §6.9.3 方案评估结论）；④ 单位分域注册表（§6.8.8）与报告数值审核（§6.7）接入内核；⑤ 文档/skills/i18n/测试与真实 run 回归。
- **验收**：同一 ref 不再出现重复/矛盾 issue（冲突检测有测试）；`data_ref_validation` 外部合同与 adjust/V-005/skills 行为兼容；正反例矩阵全部符合预期；`selftest --suite flow`、双语 CLI、真实 run 回归通过；默认阻断原则不变，仍禁止用 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 作为方案。
- **边界**：不改 `data_refs` 外部字段合同（不强制 `kind`）；不把 LLM 判定作为阻断门禁；不引入重型 NLP 依赖作为阻断路径；本专项是 v1.0 发版后工作，不进入 v1.0 范围。
- 关联：§6.6（表达归一与规则演进）、§6.7（报告数值审核，接入共享内核）、§6.8.5~§6.8.8（B 方案与单位分域注册表）、`tradingagents/validation/`、`config/validation_rules/`、`docs/flow-architecture.zh-CN.md` §7/§9、`docs/validation-guide.zh-CN.md`、`skills/derived-value-audit/scripts/audit_derived.py`。

## 7. 非目标

本阶段暂不做：

- 恢复原项目的复杂模板编译器或多段渲染管线
- 强制固定报告头部格式
- 在没有数据支撑的情况下大量增加分析师角色
- 让分析师直接调用外部数据 provider

## 8. 建议推进顺序

1. **v1.0 发版收尾（已完成 §6.8.9、Round 13 与 full-run skill）**：§6.8.9 校验方向调整（直接引用绑定证据、派生计算严格复算、默认同语言报告组合）已于 2026-12-29 验收通过并同步用户文档；Round 13 十只（5 旧 + 5 新；A 股 `zh-CN` + 美股 `en-US`）于 2026-12-30 全部通过（10/10 passed，BUG-R13 20 `fixed_verified` / 1 `open` observation）；全流程分析 skill `full-run` 已于 2026-12-31 落地（§6.5）。之后由用户确认 `v1.0.0` tag / GitHub Release
2. **发版后首个重点攻坚专项（§6.9）**：不再在现有 `data_refs.py` 上继续零星打补丁，而是结合已有 validation rule 框架重新抽象出一套校验机制——共享内核（日期/单位量纲/数值匹配/公式求值/锚点/路径解析）+ 子规则（binding/direct/derived/report_*/领域口径）+ 统一仲裁（同一 ref 单一主判定、同一 failure 单一 owner、冲突检测、集中配置），并评估两种机制的整合方案（内核+规则框架统一承载 / 保留聚合器+增量规则 / 完全并入规则框架）。具体待解决问题、原则、三种整合方案与验收标准见 §6.9。
3. **真实样本扩展与规则演进**：每轮增加不同行业/市场的标的，按 §6.6 补齐精度容差、单位与表达归一；metric-aware 金额匹配与「更包容的单位/量词处理（含开源单位库评估）」作为候选方案先记录，视样本误报/漏报分布再决定是否排期。§6.9 落地时一并吸收 §6.8 的 B 方案（共享核心 + 中英文语言层）与 §6.8.8 单位分域注册表（作为共享内核的单位子系统，run 级快照可审计）；不默认建设完整双语单位/NLP 引擎（C）
4. **流程平台化专项**：流程状态模型、自动化回归矩阵、Markdown/JSON 报告、skills、ralphflow 工作流
5. **AKShare 数据补充**：限流/缓存/备用源、A 股新闻/政策/行业/情绪覆盖、data_feedback 闭环；Tavily 作为发版后备选信息源候选（见 §6.1），先小样本评估覆盖与成本
6. **分析精雕**：提示词、辩论质量、报告结构与数据缺口披露
7. **估值/行业/政策分析师**：先角色和提示词，再补 provider
8. **报告数值审核（§6.7，发版后）**：作为 §6.9 专项的报告文本侧子项，先建反例回归集，复用共享内核评估报告数字抽取、两级对账与解析库引入（见 §6.7）

Risk Manager 三方辩论已作为 `debate.py` 的第二个使用方完成验证；Research Manager 多轮辩论已实现默认 2 轮。后续新增辩论式角色继续复用该模块。

PM 编排和 `debate.py` 是后续扩展的基础：先把执行模型、依赖、缓存、引用和错误边界打稳，后面的辩论和角色扩展才不会变成堆代码。当前分析主流程已基本定型，重点转向流程可观测性、自动化验证和工具化。

## 9. v1.0 里程碑（已确认）

v1.0 定位为**核心分析稳定版**，冻结新分析能力，集中稳定性、测试、文档和发版。

**范围**：

- 纳入：核心分析流程、RM 多轮/Risk 三方辩论、美股与 A 股核心数据对齐、报告审核/finalize、流程状态与离线回归、skills、双语文档与 release notes
- 纳入：用户文档（安装/运行/配置概览/人工审核/FAQ）、开发文档 review、可运行的 plugin examples
- 不纳入：专业分析师扩展、A 股社交情绪 provider、Portfolio/回测/交易执行、大规模新增 validation 规则（按真实样本的小幅规则迭代仍纳入，见 §6.6）

**文档、示例与测试**：

- 用户文档中文优先：`user-guide.zh-CN.md`、`manual-review.zh-CN.md`、`user-faq.zh-CN.md`、`configuration.zh-CN.md`
- README / user-guide / FAQ / configuration 提供模型选择建议，并提醒测试中观察到数值/单位/引用不稳定的模型，建议 `deep` 档位使用更强的通用模型
- 运行时配置放用户文档，插件/role/rule 扩展配置放开发文档，避免重复
- skills 文档独立成 `docs/skills.zh-CN.md`
- examples 不强制使用产品内部的 LangChain/LangGraph 角色实现；采用 `RoleBase` + `.j2` + `llm_client.invoke()` 的简单路径
- examples 由浅入深：最小 provider、自定义 role、validation rule、简单完整团队（从 legacy 复制/清理，mock 数据）
- 当前 examples 01-04 已提供，使用 `RoleBase` + `.j2` + plain LLM message；`legacy_plugin_architecture` 保留为历史参考
- 产品完整代码作为最深化参考，不再复制一套 LangChain 全链路示例
- 正式回归入口为 `tradingagents selftest --suite flow`、`tests/` 规范 pytest 测试集与 examples smoke（2026-12-29 起 `tests/` 已归档清理并纳入 Git 跟踪，原本地 `tests/` 整体归档至 `.planning/archive/tests-pre-normalization-20261229/`；手动证据与历史 run 夹具不进入仓库）

**默认校验策略**：

- 核心事实阻断：rejected、下游 `downstream_allowed=false`、最终报告确定性错误、PM 审核 high/analysis 问题
- `partial` 允许通过并保留 warning，报告披露 period/basis 未核实
- `validation-only` 仅用于本地调试，不作为 v1.0 默认值

**验收**：

- `tradingagents selftest --suite flow` 全绿
- 至少 2 个美股 + 2 个 A 股真实 run 在默认阻断模式下完成，或有明确、可执行的修正路径
- 至少 1 个英文报告真实 run（`--lang en-US`）完成，数值、单位、引用和必需披露项通过校验
- 无已知高影响流程/校验 bug
- 文档、示例、双语 release notes、tag 完整；已知限制明确披露
