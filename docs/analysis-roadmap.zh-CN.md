# 分析能力演进路线图

> 状态：随实现更新（v1.0 功能冻结）  
> 更新日期：2026-12-18  
> 当前阶段：v1.0 发版准备（分析主流程已定型；流程平台化与真实 run 测试矩阵已稳定，AKShare 数据补充留待后续专项）  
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

自由文本报告中的数字审核难以靠规则穷举；v1.0 只保留按真实样本的小幅迭代（§6.6），发版后作为 v1.x 独立专项，从“堆规则”转向“结构化 claim 对账 + 分层门禁”。

- 现状缺口：`data_refs` 已约束分析师结构化输出，但报告正文数字与 `data_refs` / 证据之间缺少通用对账。发版前已做最小定向修复：`report_numeric_scale` 单位归一支持 `元/万元/亿元/亿` 与英文 `billion/million CNY`，并按同角色、同 metric 的多日 refs 聚合做 10x 检查（600036 的 -59 亿 / 117.5 亿已能拦住）；`amount_in_number_index` 对大型扁平数字索引收紧 plain 容差，避免财报数字池巧合命中静音 `narrative_amount_scale`。仍存缺口：`narrative_amount_scale` 仍是 warning-only、不覆盖 fundamentals_analyst / report_generator / report_final；`news_fund_flow_scale` 声明了 narrative 但只检查 data_refs；派生值写了 `formula` 只标 `partial`、不重算；`quote` 非逐字匹配时退化为“值在证据中出现过”（且未绑定 period/最新行，600036 PPI -2.5 命中旧行被判 verified），`partial` 不阻断；无 `data_refs` 或无 `cited_evidence` 时门禁为空。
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

## 7. 非目标

本阶段暂不做：

- 恢复原项目的复杂模板编译器或多段渲染管线
- 强制固定报告头部格式
- 在没有数据支撑的情况下大量增加分析师角色
- 让分析师直接调用外部数据 provider

## 8. 建议推进顺序

1. **校验逻辑纠偏收尾**：保留已修复的 data_refs / finalize 行为，后续只按专项补期间标签、关键指标 partial 策略和 PM replacement 重试，不继续扩大范围
2. **真实样本扩展与规则演进**：每轮增加不同行业/市场的标的，按 §6.6 补齐精度容差、单位与表达归一；metric-aware 金额匹配与「更包容的单位/量词处理（含开源单位库评估）」作为候选方案先记录，视样本误报/漏报分布再决定是否排期
3. **流程平台化专项**：流程状态模型、自动化回归矩阵、Markdown/JSON 报告、skills、ralphflow 工作流
4. **AKShare 数据补充**：限流/缓存/备用源、A 股新闻/政策/行业/情绪覆盖、data_feedback 闭环；Tavily 作为发版后备选信息源候选（见 §6.1），先小样本评估覆盖与成本
5. **分析精雕**：提示词、辩论质量、报告结构与数据缺口披露
6. **估值/行业/政策分析师**：先角色和提示词，再补 provider
7. **v1.x 报告数值审核专项**（发版后）：先建反例回归集，再评估报告数字抽取、两级对账、派生值重算与解析库引入（见 §6.7）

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
- 完整 `tests/` 暂不纳入 Git；正式回归入口为 `tradingagents selftest --suite flow` 和 examples smoke
- 若后续启用 Git 跟踪 tests，先清理为 unit/integration/smoke 分层，并移除本地临时资产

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
