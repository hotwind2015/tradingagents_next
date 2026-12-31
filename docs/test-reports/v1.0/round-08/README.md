# v1.0 Round 08 测试报告：XOM（Exxon Mobil）新标的端到端真实测试（zh-CN）

> 状态：完成（2026-12-18）。按 `.planning/tasks/prerelease-test-round08-xom.md` 对美股能源新标的 XOM 做一次完整端到端真实测试（`--lang zh-CN`、`config/default.yaml`、`--set models.deep.request_timeout=600`、默认阻断、`.env` 不动）。
> 结论：**通过（run-level passed）**——端到端成功、最终报告生成、校验门禁按设计工作；run.log 本地化发现 1 处 followup2 覆盖遗漏（非阻断，交接代码 session 评估）；0 程序 bug、0 open bug。未 commit。

## 1. 目标与范围

- E1 新建 XOM run（非 resume），记录 run_id。
- E2 处理 data_refs/rejected：按用户 2026-12-18 规则，证据明确无歧义的数值/单位/派生口径修正走 `adjust --file`（含 narrative 一致性修正），需 `allow_unverified` 的歧义项暂停交接。
- E3 resume 至最终报告。
- E4 核查 run.log 用户可见 WARNING/ERROR 的 zh-CN 本地化（followup2 覆盖项；机器 token 保持英文属预期）。
- E5 核查最终报告产物一致性（validation、PM review、section patch、adjustment_log、sha）。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-18 |
| 测试 session | 本 session（`WorkBuddyBridge/hy4flash-free`，build） |
| 主 session（汇报目标） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 基线 | `2302cf3`（HEAD，未变；followup2 9 文件 + Round 07 报告文档均未 commit） |
| run_id | `20261218_041222_f59982` |
| 标的 / 市场 | XOM（Exxon Mobil），美股能源 |
| 配置 | `config/default.yaml`（recipe `full_migration_v2`），`models.deep.request_timeout=600` |
| 语言 / 模型 | zh-CN；quick=deep=`openai/nvidia/nemotron-3-ultra-550b-a55b` |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（`.env` 未改，无 bypass） |
| 数据源 | yfinance（kline/fundamentals/news/snapshot）、StockTwits、FRED、AKShare 预置（多数 provider 因区域/权限无数据，按缺口披露） |

## 3. 执行时间线

| 阶段 | 时间 | 结果 |
|---|---|---|
| E1 首次 run | 12:12–12:13 | exit=1：analysts 阶段 5 个 rejected（sentiment 3×value_scale_mismatch + fundamentals 2×derived_unverified） |
| E2 修订 1 | — | `adjust --file` 3 项 scale（sentiment 10x 换算）+ 8 项 derived（fundamentals formula/inputs/value/quote），全部证据确定、无 allow_unverified |
| E3 resume1 | 12:29–12:39 | exit=1：research_manager 6 个 rejected（5 抄录缺陷 + 1 FCF 口径混淆） |
| E2 修订 2 | — | `adjust --file` research_manager 10 项 data_ref + 1 项 narrative 一致性（FCF 191→184.72），无 allow_unverified |
| E3 resume2 | 12:44–12:57 | exit=0：trader/risk_manager/report_generator/PM finalize 全部完成，报告 #1 生成 |

## 4. 修订明细（22 项 manual_adjustments，全部证据确定、无豁免）

### 4.1 sentiment_analyst（3 项，value_scale_mismatch）
`$X Billion`→亿美元的 10x 单位换算错误；quote 逐字给出原文，`suggestion_adjustment` 明确正确值：
- dr-01 Papua LNG：$13.85 Billion → 13.85 **→ 138.5**（ev-0027）
- dr-05 Q3 净利润：$15.41 billion → 15.41 **→ 154.1**（ev-0029）
- dr-06 Q3 FCF：$19.1 billion → 19.1 **→ 191**（ev-0029）

narrative 未引用这 3 个错误值，无需文本修正。角色状态 verified（15 verified/0 rejected）。

### 4.2 fundamentals_analyst（8 项，2×derived_unverified）
ev-0006 的派生值缺 formula/inputs；quote 加数与该证据记录完全一致，可确定性重算：
- ref-052 11月高管授予：补 formula/inputs；原值 767500 算术错误（8 笔 Grant 实际求和 **810400**），同步修正 value/quote。
- ref-053 内部人抛售：补 formula/inputs；quote 明示精确值 **21660**（25000 仅为 approx），同步修正 value/quote。

角色状态 partial（51 verified/9 partial/0 rejected，派生未独立重算属 warning）。

### 4.3 research_manager（10 data_ref + 1 narrative，6 个 rejected）
从上游已验证 ref 抄录时丢口径或用错证据/单位；每项均在 ev 或上游 ref 中有逐字/确定性依据：
- ref_q3_fcf：value 191→**184.72**（ev-0002 财报=FCF 18472000000；派生 coverage=0.507=93.67/184.72 佐证内部口径）。
- ref_q3_eps：补 formula/inputs（15413000000 / ~4.14B = 3.72，quote 逐字）。
- ref_current_ratio：evidence_ids `ev-0001`→`ev-0001,ev-0004`（ev-0004 含逐字 1.193；上游 fundamentals ref-017 同值同证据 verified）。
- ref_macd_hist：unit `价格单位`→`price`、evidence_ids `ev-0015`→`ev-0026`（ev-0015 无 macdh 字段；ev-0026.indicators.macdh=-1.16，上游 market ref-018 同值同证据）。
- ref_insider_grants / ref_insider_sales：补 formula/inputs（与 fundamentals ref-052/053 同口径，值 810400/21660）。
- narrative：research_conclusion「自由现金流 191 亿美元」→「184.72 亿美元」保持与修正后 data_ref 一致（用户规则允许的"证据可确定的 narrative 一致性修正"）。

角色状态 partial（25 verified/19 partial/0 rejected）。

> 所有 22 项：`source=file`、`confirmed=false`、`allow_unverified=false`、`status=applied`、`has_ref_after=true`、`evidence_ids` 与详细 reason 齐全；审计见 `tests/manual/round-08/adjustments_audit.txt`。未手改任何 runs 输出、未 bypass、未改 .env。

## 5. E4 run.log 本地化审计（证据 `tests/manual/round-08/runlog_audit.txt`）

完整 run.log 198 行、28 条 WARNING/ERROR：

| 日志族 | 本地化状态 |
|---|---|
| `validation.engine` 校验汇总 | ✅ zh-CN（warning/failed 为机器 status token） |
| `roles.debate` 论点引用超限 | ✅ zh-CN |
| `data` canonical 信封/期间告警（3 条） | ✅ zh-CN（"financials_raw 载荷缺少期间元数据…"） |
| `roles.langchain_base` 工具输出截断（2 条） | ✅ zh-CN（"输出从 N tokens 截断以适配模型上下文窗口"） |
| `roles.project_manager` 审核格式修复框架 | ✅ zh-CN（"审核结果校验失败；尝试一次有界格式修复"） |
| 上游阻断 `[ERROR]` | ✅ zh-CN |
| **`roles.langchain_base` 输出格式修复框架（1 条）** | ⚠️ **未本地化**：`MARKET_ANALYST[OUTPUT] final response failed validation; attempting one bounded format repair: …`（硬编码英文） |
| 冒号后模型 contract 错误串 | 属 §4/§8.1 明确跳过（如 `Market Analyst response did not contain a valid JSON object`、`PM review cannot approve with unresolved high-severity issues`） |
| machine token | `value_scale_mismatch`/`value_not_found`/`verified`/`warning`/`failed` 保持英文，符合预期 |

**发现（非阻断，非程序逻辑 bug）**：`tradingagents/roles/langchain_base.py:229-233` 的格式修复框架句未纳入 followup2 i18n 迁移。审计文档 §8.2 对该文件只迁移了 `tool_output_truncated`，而 `roles/project_manager.py` 的**同句式** `review_format_repair` 已迁移（`[OUTPUT] … review failed validation; attempting one bounded format repair: {error}`）。属同类用户可见日志的覆盖遗漏，建议代码 session 评估是否补一条 key（与 `roles.project_manager.review_format_repair` 对称）。该日志触发于首次 run 的一次有界格式修复（平台按设计修复成功，不影响结果）。本次测试不改程序，按 `[TEST_ISSUE]` 轻量交接（见 §7）。

## 6. E5 最终报告与产物一致性（证据 `tests/manual/round-08/final_artifacts.txt`）

- **端到端**：exit=0，报告 `report/XOM_default_zh-CN_20261218_041222_f59982.md`（24121 B）+ html 生成。
- **PM review**：attempt=1，verdict=`needs_revision`，2 issues（i-0001 high/analysis FCF 双口径不一致；i-0002 medium/text_only 引用来源）；PM 生成 1 个 section_patch 应用到 4.1 节（补财报口径 184.72 + "部分新闻引用191，可能含不同统计口径" + 补引 ev-0002/ev-0004），`_issue_addressed` 按 section 重叠判定 issues 已覆盖 → 按设计不阻断，finalize 通过。这是**设计行为，非 bug**（未用 suppression：`validation.suppressed=[]`、`suppressed_errors=[]`、`validation_only=false`、`validation.status=passed`）。
- **报告正文**：4.1 节"191"仅出现在 patch 后的合规披露语境；无错误值残留。结构完整（1–7 章 + 附：报告修订记录）；含免责声明/分析倾向；28 条 ev 引用；无禁用词。
- **产物一致**：final.md（顶层 = attempt001）sha `b5aea490…` = `report_review.adjustment_log.full_sha256`；`body_sha256` `ee7a62ed…` = patch 后草稿；`adjustment_log.count=22` = 3 角色 manual_adjustments 总数 22；修订附录含全部 22 项（含 1 项 narrative 人工一致性修正）。

## 7. 结论与交接

- **Round 08 通过：端到端成功、报告定稿、门禁按设计工作；0 程序 bug、0 open bug。**
- 22 项修订全部证据确定、无 `allow_unverified`、无 bypass、无手改 runs 产物、`.env` 未改、未 commit。
- **[TEST_ISSUE]（轻量，非阻断）**：`roles/langchain_base.py:229-233` 输出格式修复框架句未本地化（followup2 同句式覆盖遗漏）。不影响功能/门禁，建议后续补 i18n key（对称 `roles.project_manager.review_format_repair`）。已通过 session-bridge 交接主 session 评估，是否修复由主 session/代码 session 决定。
- **更新（followup3 复核，2026-12-18）**：代码 session 已完成修复（基线提交 `e9f0038`，工作区 4 文件改动未 commit）；本 session 独立验证 F1–F4 全通过，**R08-ISSUE-001 = fixed / verified**，详见 [`issue-001-fix.md`](issue-001-fix.md)。修复将 6 处日志框架迁至 i18n（核心 `output_format_repair` + 同族 5 类），zh/en 各 715 key parity、py_compile + 34 passed、双语渲染 en-US 与原英文逐字一致。复核另发现 3 处同类 `log_exception` 框架前缀仍为英文（异常路径、真实 run 未触发），记为轻量观察 [TEST_ISSUE] R08-FU3-OBS-001 交接判断，不影响本 issue 结论。
- 证据目录：`tests/manual/round-08/`（rejected_details / ev0006_inspect / research_rejected / adjustments_audit / validation_* / offline 日志 / runlog_audit / final_artifacts 等）。
- **更新（followup4 复核，2026-12-18）**：代码 session 完成 followup4（基线 `d905c91`，恰 13 文件改动）；本 session 离线复核 F1–F4 全通过：**R08-FU3-OBS-001 = fixed / verified**（3 处 log_exception 框架迁 i18n、en-US 逐字一致、全文件 12/12 框架 i18n、0 硬编码遗留），0 观察项遗留。另含提示词数值单位规则加固（9 模板 × zh/en 渲染成功、规则齐全靠前、pm_review 沿用既有 schema、契约无冲突）。详见 [`followup4-verify.md`](followup4-verify.md)。未跑真实 LLM run（Round 09 另行）。
