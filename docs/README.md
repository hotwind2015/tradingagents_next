# 项目文档索引

> 新会话或新成员从本页开始建立项目上下文。  
> 更新日期：2026-12-23

## 当前阶段

**v1.0 稳定化：发版准备（功能冻结）**

v1.0 定位为“核心分析稳定版”：冻结新分析能力，集中稳定性、测试、文档和发版；专业分析师、A 股社交情绪等进入 v1.x。

当前进展（2026-12-19）：

- 真实 run 测试矩阵 Round 01–08 已完成并通过（含 `--lang en-US`、交叉语言、V-005 逐项人工确认豁免、i18n 输出一致性复查和 XOM 新标的），0 open bug；HK/Yahoo 数据缺口记为 known limitation（`unsupported`）；详见 [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md)。
- Round 09（ORCL 提示词数值规则加固效果验证）因网络中断（Connection error）停止，不属于程序 bug；用户 2026-12-19 决定放弃本次 run（不续跑、不标记通过），run `20261218_084016_af7fa7` 保留供复盘；Round 01–08 已通过，发版门禁不受影响。
- Round 10（followup5 V-011/V-012 + followup6 V-006/V-014 合并测试）阶段 A 离线复核与阶段 B AMZN `en-US` 真实 run 均通过，0 程序 bug；详见 [`test-reports/v1.0/round-10/README.md`](test-reports/v1.0/round-10/README.md)。
- 文档一致性审计、双语 `1.0.0` 正式发版说明（[`release-notes/1.0.0.md`](release-notes/1.0.0.md) / [`1.0.0.zh-CN.md`](release-notes/1.0.0.zh-CN.md)）和 [`release-notes/README.md`](release-notes/README.md) 索引已落盘；`v1.0.0` tag 与 GitHub Release 由用户确认后创建。
- i18n 输出一致性审计见 [`i18n-output-audit.zh-CN.md`](i18n-output-audit.zh-CN.md)。
- 12-22 真实 run 暴露的校验误报 V-043（`report_numeric_scale` 千分位/股价/阈值引用误报阻断 finalize）与 V-044（多日 `low=4.41` 重复观察 quote 被误判派生值）已修复并提交 `4e21e2d`，待用户续跑验证；针对“几乎每个标的都遇单位问题”的反思、三方案比较（倾向 B：共享核心 + 中英文语言层）、降级校验不利影响及 B 的细化清单已记录在 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.8，v1.0 发版前不改相关代码。

推进顺序：

1. 真实样本扩展与校验规则演进：按真实表达差异小幅迭代（新启发式先 warning）；metric-aware 匹配作为候选方案记录、暂不排期（详见 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.6）；发版后按 §6.8 三方案比较，倾向 **B（共享核心 + 中英文语言层单位注册表）**，但需先完成 §6.8.7 细化设计并内嵌受限的未知单位兜底；A 仅作边界策略/临时止血，C 归入独立专项
2. 流程平台化收尾：流程状态、离线回归、skills、ralphflow 工作流（v1.0 已稳定）
3. AKShare 核心对齐：快照估值/公司身份已完成；限流、缓存、备用源后续专项
4. v1.0 稳定化：默认阻断策略、真实 run 验证、双语文档和 release notes

当前优先级：RM 多轮辩论已实现并完成一次真实对照；data_refs 误判、日期单位、大额数值容差和 finalize validation-only 已修复核心问题。当前处于 v1.0 发版准备收尾；validation 规则按真实 run 暴露的表达差异小幅迭代（新启发式先 warning，连续多轮无误报后再考虑阻断），不新增专业分析师。辩论实现统一收敛在 `tradingagents/roles/debate.py`，新增辩论式角色复用它。PM 编排已支持 `sequential / parallel / auto`，默认保持 `sequential`。发版核验已覆盖中英文真实 run 和交叉语言报告；README、user-guide、FAQ 和 configuration 已加入模型选择建议（含中英文报告语言匹配）与已知数值稳定性较弱的模型提醒。v1.0 范围冻结：`units.yaml` 保持内置配置，不暴露用户/插件覆盖；规则 options 和 profile 路由留到 v1.x/T3。v1.x 已记录独立优化方向：报告非结构化数值审核（报告数字抽取、两级对账、派生值重算与反例回归，见 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.7），v1.0 发版前不实施。

## 推荐阅读顺序

使用项目：

1. [`../README.zh-CN.md`](../README.zh-CN.md)：安装和快速开始
2. [`user-guide.zh-CN.md`](user-guide.zh-CN.md)：完整使用流程
3. [`manual-review.zh-CN.md`](manual-review.zh-CN.md)：人工审核与修正
4. [`configuration.zh-CN.md`](configuration.zh-CN.md)：常用配置调整
5. [`user-faq.zh-CN.md`](user-faq.zh-CN.md)：常见问题
6. [`skills.zh-CN.md`](skills.zh-CN.md)：Agent 环境中的 skills

开发或维护项目：

1. [`AGENTS.md`](../AGENTS.md)：开发规范、提交要求、PM/角色/证据/LLM 边界
2. 本页：文档索引和当前阶段
3. [`flow-architecture.zh-CN.md`](flow-architecture.zh-CN.md)：端到端流程、状态、缓存、resume、校验门禁和失败重试
4. [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md)：分析能力演进路线图
5. [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md)：provider、role、LLM、模板开发
6. [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md)：校验失败后的定位、修正与恢复指南
7. [`release-checklist.zh-CN.md`](release-checklist.zh-CN.md)：v1.0 发版前质量、文档、示例和发布检查
8. [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md)：v1.0 真实 run 测试轮次、bug 状态和已知限制
9. [`release-notes/README.md`](release-notes/README.md)：发版说明版本索引（含 `1.0.0` 双语正式发版说明）

英文文档：

- [`plugin-development.md`](plugin-development.md)
- [`../README.md`](../README.md)

## 文档清单

| 文档 | 用途 | 何时阅读 |
|---|---|---|
| [`user-guide.zh-CN.md`](user-guide.zh-CN.md) | 安装、运行、产物、人工审核概览、resume、status | 首次使用或日常分析时 |
| [`manual-review.zh-CN.md`](manual-review.zh-CN.md) | 人工审核与修正的逐步说明、示例和安全规则 | 出现 rejected、定稿失败或需要 adjust 时 |
| [`configuration.zh-CN.md`](configuration.zh-CN.md) | 模型、数据源、语言、编排、辩论、校验等常用配置 | 调整运行配置时 |
| [`user-faq.zh-CN.md`](user-faq.zh-CN.md) | 常见场景 Q/A | 遇到运行、数据、校验或报告问题时 |
| [`skills.zh-CN.md`](skills.zh-CN.md) | Agent 环境中的 skills 使用与边界 | 使用 flow-verify / run-audit / validation-triage / derived-value-audit / report-finalize-triage / session-bridge 时 |
| [`test-reports/README.md`](test-reports/README.md) | 测试模式、环境记录、bug 报告、handoff 和发版测试证据 | 组织发版前真实 run 测试时 |
| [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md) | v1.0 真实 run 测试轮次汇总、bug 和已知限制 | 发版核验或复核 release notes 依据时 |
| [`i18n-output-audit.zh-CN.md`](i18n-output-audit.zh-CN.md) | v1.0 多语言输出一致性（i18n）审计记录 | 核对 CLI/日志/异常文案 i18n 覆盖时 |
| [`../examples/README.md`](../examples/README.md) | 可运行的 provider/role/validation rule/完整团队示例 | 学习插件开发或验证示例时 |
| [`flow-architecture.zh-CN.md`](flow-architecture.zh-CN.md) | 端到端流程、run 状态、缓存、resume、校验门禁和失败重试 | 修改 run/resume/PM workflow 或设计自动化测试前 |
| [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) | PM 编排、Researcher 辩论、专业分析师扩展的长期路线 | 开始分析/编排相关任务前 |
| [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md) | provider / role / LLM 插件开发，YAML 提示词和 review 模板 | 新增或修改插件时 |
| [`plugin-development.md`](plugin-development.md) | 插件开发英文版 | 英文读者或对外文档维护时 |
| [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md) | 校验失败时的定位、raw 证据排查、adjust/resume 流程 | 出现 validation rejected 或需要理解 suggestions.json 时 |
| [`release-checklist.zh-CN.md`](release-checklist.zh-CN.md) | v1.0 发版前质量、文档、示例和发布检查 | 准备正式发版时 |
| [`release-notes/README.md`](release-notes/README.md) | 发版说明版本索引 | 查看各版本发版说明时 |
| [`release-notes/1.0.0.zh-CN.md`](release-notes/1.0.0.zh-CN.md) | v1.0.0 正式发版说明（中文） | 查看 v1.0 变更与迁移说明时 |
| [`long-report-contingency.zh-CN.md`](long-report-contingency.zh-CN.md) | 长报告输出截断的当前策略和后续章节生成预案 | 报告变长或出现 finish_reason=length 时 |
| [`../README.zh-CN.md`](../README.zh-CN.md) | 项目安装、运行、配置、产物 | 首次运行或配置变更时 |
| [`../AGENTS.md`](../AGENTS.md) | Agent 开发规范和架构边界 | 所有代码修改前 |

## 当前已稳定能力

- PM 审核与 finalize 工作流
- YAML + Jinja2 分析师提示词
- Reporter 草稿 + PM 审核 + 确定性校验
- 引用格式兼容和免责声明校验
- 美股与 A 股配置分离
- A 股 AKShare 预置配置
- run-local 证据索引、批量取证和读取覆盖检查
- 分析师数据反馈聚合（`outputs/data_feedback.json`）与跨 run 汇总命令 `tradingagents feedback`
- 只读 run 流程状态命令 `tradingagents status`（阶段、角色、审核、失败点和下一步）
- 离线流程回归命令 `tradingagents selftest --suite flow`（Markdown/JSON 报告）
- 项目级 Agent skills：`skills/flow-verify`、`skills/run-audit`、`skills/validation-triage`、`skills/derived-value-audit`、`skills/report-finalize-triage`、`skills/session-bridge`（见 [`../skills/README.md`](../skills/README.md)）
- PM 分析师编排配置 `sequential / parallel / auto`，支持 `max_parallel` 和依赖控制
- 只读编排计划命令 `tradingagents plan`
- 下游角色按 `evidence_access` 自动继承上游引用链，并在有界范围内只读核验
- Research Manager 多轮多空辩论（默认 2 轮，Bull/Bear 独立生成 + rebuttal + Judge 综合，transcript 落盘）
- Risk Manager 三方风险辩论（aggressive / conservative / neutral 独立生成 + Judge 综合，`outputs/risk_debate.json`）
- 统一的辩论式分析执行模块 `tradingagents/roles/debate.py`，新增辩论式角色复用
- 报告审核质量闸门：PM 审核 + 结构化补丁 + 字面替换 + 最终确定性校验
- 报告审核兼容摘要 `outputs/report_review.json` 与不可变审核历史 `report/attempts/<NNN>/`
- 校验失败 -> validation -> adjust -> resume 的修正闭环
- V-005 逐项人工确认豁免（`confirmed: true` + `allow_unverified: true`，仅作用于对应 `data_refs`，状态 `partial`，`unknown_evidence` 不可豁免）
- 最终报告默认追加由代码生成的“附：报告修订记录”表格（`report/adjustment_log.md` 与 `report_review.json.adjustment_log` 同步）
- 报告关键证据类型的 canonical payload 归一化（kline、indicators、snapshot、news、macro）
- 有界工具循环使用 `trim_messages` 裁剪历史、确定性截断过大工具结果，并支持 provider 级 TPM 限流
- CLI/日志/异常用户可见文案 i18n（`zh-CN` / `en-US` key 对齐，见 [`i18n-output-audit.zh-CN.md`](i18n-output-audit.zh-CN.md)）

## 报告审核质量闸门

最终报告不会直接采用 Reporter 草稿，而是经过 PM 审核和确定性校验后才允许发布：

```text
Reporter 草稿
  -> PM 审核（问题清单、章节补丁、字面替换）
  -> 平台按范围应用补丁与替换
  -> 确定性校验（引用、章节、禁用词、披露项）
  -> 高风险问题是否真正解决
  -> 通过则落盘，否则保留审计记录并失败
```

字面替换用于精确修正错误数字、证据 ID 或名称，支持 `section / context / report` 三种范围，并可要求 `expected_occurrences`：

- `section`：只替换指定章节，适合定位明确的局部错误
- `context`：要求前后文同时匹配，避免同一字面量被误替换
- `report`：全文替换，必须声明预期出现次数，防止漏改或误改

平台会验证替换次数、替换后是否残留旧值，以及高风险审核问题是否被补丁或替换覆盖。即使最终校验失败，也会保留审核记录。

审核问题会区分影响范围：

- `text_only`：单纯抄错、引用 ID 或名称错误，不影响分析结论，允许确定性替换
- `analysis`：错误数据可能改变或已经影响分析结论、风险评估或情景设定，第一阶段会直接失败并提示用户决定是否重新分析，不自动重跑

每次审核尝试都保存在 `report/attempts/<NNN>/`：

```text
report/
  attempts/
    001/
      draft.md
      review.json
      final.md        # 通过时存在
    002/
      ...
  review_history.json
```

`outputs/report_review.json` 仅作为兼容入口，保存最新审核摘要和 `history_path`；不可变历史在 `report/attempts/` 中，因此后续重新生成报告不会覆盖之前的审核痕迹。

## 结构化数据引用与人工修正

分析师在文字结论之外输出 `data_refs`，把关键数值、单位、期间、口径和 evidence ID 绑定在一起：

```json
{
  "ref_id": "fund-001",
  "metric": "归属于母公司股东的净利润",
  "value": 6.45,
  "unit": "亿元",
  "period": "2026Q3",
  "basis": "attributable",
  "evidence_ids": ["ev-0004"],
  "quote": "归母净利润 644,782,963.88"
}
```

平台会对 `data_refs` 做确定性校验，结果写入角色输出的 `data_ref_validation`：

- `verified`：数值能在引用证据中找到，且 quote/source_path 可核对
- `partial`：数值找到，但期间或口径未独立核对
- `rejected`：数值、证据 ID 或 quote 不成立
- `missing`：角色没有输出 `data_refs`

需要人工修正时使用：

```bash
tradingagents adjust --run-id <run_id> --role fundamentals_analyst \
  --ref-id fund-001 --field value --new-value 6.45 \
  --reason "归母净利润应为 6.45 亿" --evidence-id ev-0004
```

修正不会覆盖原始输出，而是追加 `manual_adjustments` 审计记录；默认要求修正值重新通过证据校验，修正后会删除下游角色缓存，避免继续使用旧结论。

文本字段也可以用同一个命令修正：

```bash
tradingagents adjust --run-id <run_id> --role news_analyst \
  --field narrative --old-text "1832.3" --new-value "183.23" \
  --reason "证据为 183.23 亿元"
```

Reporter 草稿也可以修正：

```bash
tradingagents adjust --run-id <run_id> --role report_generator \
  --field draft_report --old-text "252.8" --new-value "25.28" \
  --reason "证据为 25.28 亿元"
```

`data_ref_validation.downstream_allowed=false` 时，非基础分析师角色会停止执行，必须先修复上游事实或叙述再继续。

支持用 JSON 文件一次提交多条修正：

```json
{
  "adjustments": [
    {
      "role": "news_analyst",
      "ref_id": "dr-001",
      "field": "value",
      "new_value": "183.23",
      "reason": "证据为 183.23 亿元",
      "evidence_ids": ["ev-0028"]
    },
    {
      "role": "news_analyst",
      "field": "narrative",
      "old_text": "1832.3",
      "new_value": "183.23",
      "reason": "修正 10x 错误"
    }
  ]
}
```

```bash
tradingagents adjust --run-id <run_id> --file corrections.json
```

文件模式和 CLI 模式都会追加 `manual_adjustments`，其中 `source` 记录为 `cli` 或 `file`，`source_file` 记录文件路径。

## 查看校验结果与生成修正建议

`tradingagents validation` 可以汇总一次 run 的所有 `data_refs` 和规则校验结果：

```bash
tradingagents validation --run-id <run_id>
tradingagents validation --run-id <run_id> --role news_analyst
tradingagents validation --run-id <run_id> --format json
```

可以直接生成修正建议：

```bash
tradingagents validation --run-id <run_id> \
  --suggest-corrections suggestions.json
```

建议文件包含：

- `adjustments`：可以自动修正的项，例如 10x 数值错误
- `manual_review`：需要人工判断的项，例如单位不识别、派生值缺少公式、多个候选值

`manual_review` 项默认带有空白的 `field`、`new_value`、`reason`，以及 `required_fields`、`recommended_field`、`alternative_fields` 提示。例如派生值缺公式时：

```json
{
  "recommended_field": "formula",
  "alternative_fields": ["source_path"]
}
```

`recommended_field` 只是建议，最终仍要填写具体的 `field`、`new_value`、`reason`。人工确认时补成类似：

```json
{
  "role": "sentiment_analyst",
  "ref_id": "DR-02",
  "confirmed": true,
  "field": "value",
  "new_value": "1.0",
  "reason": "回购上限 1 亿元",
  "evidence_ids": ["ev-0028"]
}
```

`adjust --file` 只会执行 `confirmed: true` 的 `manual_review` 项。

数值校验按基础单位比较：`17.3 亿元` 和 `1,730,000,000 RMB` 是等价表达，都会被接受；`17.3 RMB` 不等价，会被拒绝。希望保留 `17.30亿元` 这种表达时，可以在同一条修正里同时写 `new_value: 17.3` 和 `new_unit: "亿元"`：

```json
{
  "role": "news_analyst",
  "ref_id": "DR003",
  "confirmed": true,
  "field": "value",
  "new_value": 17.3,
  "new_unit": "亿元",
  "reason": "17.30亿元，保留亿元表达"
}
```

`adjust --file` 会一次性应用并校验。

`adjustments` 可以直接作为 `tradingagents adjust --file` 的输入，用户可以先检查、修改，再执行。

## 校验不通过时的处理流程

校验不通过时，当前 run 会停止，不会带着 rejected 数据继续下游。推荐的应用流程是：

```text
tradingagents run
  -> 分析师输出 data_refs
  -> data_refs / 规则校验
  -> 通过：继续 Research Manager -> Trader -> Risk -> Reporter -> PM
  -> rejected / blocking：停止当前 run
        |
        +-> tradingagents validation --run-id <run_id>
        |     查看具体矛盾点：报告值、证据值、quote、failure_kind
        |
        +-> tradingagents validation --run-id <run_id> \
        |      --suggest-corrections suggestions.json
        |     生成可自动修正项和人工判断项
        |
        +-> 用户检查 / 修改 suggestions.json
        |
        +-> tradingagents adjust --run-id <run_id> --file suggestions.json
        |     追加 manual_adjustments，重新校验，清理下游缓存
        |
        +-> tradingagents run --resume <run_id> [--config <同原 run>]
              从受影响角色之后继续；标的自动使用原 run 记录
```

几个关键点：

- `validation` 是只读命令，不会修改 run 数据
- `adjust` 不覆盖原始角色输出，只追加可审计的 `manual_adjustments`
- `suggestions.json` 包含 `adjustments` 和 `manual_review` 两部分；只应用 `adjustments` 可能仍然会被阻断，`manual_review` 也需要用户确认并处理（改值、改单位、补 `formula`，或明确接受风险）
- `manual_review` 项默认 `confirmed: false`；用户确认后改为 `confirmed: true`，并补上具体 `field`、`new_value`、`reason`，`adjust --file` 就会按人工确认的结果执行
- `--resume` 与 `--ticker` 互斥；续跑会自动从 `evidence_manifest.json` 读取原标的，避免文件名和报告内容不一致
- 修正后下游缓存会失效，`--resume` 会重新执行受影响角色及后续流程
- 分析师阶段和 Reporter/报告阶段都使用同一套“校验 -> 修正 -> resume”闭环
- 每次修正、每次报告审核 attempt 都会落盘，便于复盘

## 校验规则框架

确定性校验已经抽成可动态加载的规则。规则可以放在：

```text
config/validation_rules/
plugins/validation_rules/
```

支持 YAML 声明式规则和 Python 自定义规则。每条规则都有 `enabled` 开关，并声明作用域：

- `stage`：`analyst_output` / `report_draft` / `report_final`
- `roles`：角色 ID 列表或 `["*"]`
- `evidence_types`：限定证据类型
- `fields`：限定输出字段
- `severity` / `blocking`：问题级别和是否阻断下游
- `priority`：执行顺序

执行顺序固定为：

1. `priority` 升序
2. 同一 priority 按 `rule_id` 字母序

规则冲突暂不自动消解，需要按 scope、enabled 或 severity 逐案处理。当前内置的 `data_refs` 规则是规则框架的第一个基础规则；`config/validation_rules/` 预置了 `news_fund_flow_scale`、`profit_attribution`、`period_label`、`narrative_amount_scale` 和 `report_numeric_scale`，其中 `narrative_amount_scale` 检查下游分析文本中的 10x 金额错误，`report_numeric_scale` 在 finalize 阶段检查报告中的 10x 数值错误（已支持单位归一与同指标多日聚合 10x 检查）。

本地调试新分析能力时，可以设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`（环境变量或 `.env`）进入"仅校验不拦截"模式：规则照常执行并记录 issues，但不阻断下游。该开关同时影响 PM 审核的 `unresolved high-severity`、`impact=analysis` 门禁，以及 `finalize_report()` 的最终校验错误（引用、章节、禁用词、披露项、字面替换未生效）；被抑制项记录在 `report_review.json` 的 `validation.suppressed` / `validation.suppressed_errors`，详见 [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md) §10.1。

## 编排亮点：生产/消费契约驱动

分析师通过 `produces` / `consumes` 声明数据契约，PM 只依赖这些契约推导拓扑层级，不在编排配置里重复维护依赖关系。`auto` 模式按层级分批并行，`parallel` 模式按 ready 集合动态调度，`sequential` 保持完全兼容。

运行前可以用只读命令查看实际编排，例如：

```bash
tradingagents plan --config config/default.yaml
```

输出会列出首批可执行角色、依赖层级和每个角色的上游依赖；运行日志和 `outputs/orchestration_plan.json` 使用同一份计划，避免“配置里看不出来”的问题。

## 已知延后项

与 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.6/§6.7/§8 和 [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md) 已知限制保持一致：

- 港股（HK/Yahoo）数据缺口：v1.0 标记为 `unsupported` / 已知限制，运行时提前中止留到 v1.x
- `narrative_amount_scale` 仍为启发式 warning（非阻断、`requires_confirmation=true`），只识别中文 `亿元/亿`，英文 narrative 需人工抽查
- `data_refs.value` 合同要求单个数字；原生区间 schema（`value_max`）未实现，区间/文本由提示词和 output_repair 约束
- 派生值写了 `formula` 目前只标 `partial`、不自动复算（v1.x 报告数值审核专项）
- 报告非结构化数值审核（报告数字抽取、两级对账、派生值重算与反例回归）为 v1.x 专项（§6.7），v1.0 发版前不实施
- metric-aware 金额匹配作为候选方案记录、暂不排期（§6.6）
- AKShare 东方财富接口限流、缓存和备用源策略：已实现进程级 TTL 缓存与限流/网络失败冷却；备用源与跨进程退避仍待办
- A 股新闻、政策、行业和社交情绪数据覆盖
- 固定报告头部格式（暂不强制）
- 更多专业分析师及其数据 provider
- 慢速 provider 下 `models.deep.request_timeout` 默认 300s 可能不足，可用 `--set` 覆盖；未修改默认配置

## 维护约定

- 阶段目标、优先级或长期架构决策变化时，同步更新本页和 `analysis-roadmap.zh-CN.md`
- 新增长期文档时，在本页“文档清单”中登记
- `AGENTS.md` 的“项目阶段与必读入口”应始终指向本页和路线图
- 阶段完成后，在本页更新“当前阶段”和“当前已稳定能力”
