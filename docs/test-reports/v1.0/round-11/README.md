# v1.0 Round 11 测试报告：NVIDIA 模型美股 `en-US` 真实 run 回归

> 状态：**完成（2026-12-24 21:02:57；Round 11 13/13 passed——XOM 全新重跑 `20261224_114410_784e65` 定稿通过、V-064 引用幻觉未复发；失败样本 `20261224_085903_cacfc4` 原样保留；新模型 `nvidia/nemotron-3.5-super-vl-120b-a12b`，quick 32768 / deep 49152 运行时参数）。BUG-R11-001/002/003 已修复**。
> 目标：在基线 commit `cf57564` 上，用 NVIDIA 运行模型按序跑 13 只美股 `en-US` 真实 run，重点观察金额 x10 量级问题在现有校验/审核门禁下的暴露与处理。
> 模型切换（2026-12-24 用户确认）：`nvidia/nemotron-3-ultra-550b-a55b` 不可用，`.env` 已切换为其蒸馏后继 `nvidia/nemotron-3.5-super-vl-120b-a12b`（同端点 `https://integrate.api.nvidia.com/v1`）。AAPL–JPM（1–8）使用旧模型；NVDA–XOM（9–13）使用新模型，注意对比行为差异。
> 2026-12-23 当日范围：原定跑前 10 只，后因模型/网络中断 `[STOP_TODAY]` 提前停止；JPM 于 21:36:24 503 退避后自然完成（exit=0，PM attempt 1 approved/passed），NVDA–XOM 全部延后到 2026-12-24 续跑。
> 约束：只写 `docs/test-reports/v1.0/round-11/`、`tests/manual/round-11/`、`runs/<run_id>/test_scripts/`；不改源码/配置/模板/plug-in/`.env`/`AGENTS.md`；不手改 `runs/` 产物；不 commit/push/tag；不设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`。

## 1. 测试环境

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-23 ~ 2026-12-24 |
| OpenCode client | `opencode v2.6.6` |
| OpenCode server | `2.6.7`（`opencode api get /api/info`） |
| 测试 session ID | `ses_d5e74dab2ffeOlDOq6nJRNvMLx` |
| 测试 agent 模型 | `WorkBuddyBridge/hy4flash-free` |
| 主 session（协调/实现入口） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 分析运行模型（quick/deep） | AAPL–JPM（1–8）：`nvidia/nemotron-3-ultra-550b-a55b`；NVDA–XOM（9–13）：`nvidia/nemotron-3.5-super-vl-120b-a12b`（来自 `.env`，`https://integrate.api.nvidia.com/v1`） |
| Python | `3.12.9`（`.venv/Scripts/python.exe`） |
| OS | Windows（Windows / win32） |
| 仓库 commit | `cf57564` |
| 工作区状态 | 含未提交 V-045 修复（主会话实现，HEAD 仍为 `cf57564`；`config/default.yaml`、`config/default_cn.yaml`、`tradingagents/llm/langchain_client.py` 修改） |
| 配置 | `config/default.yaml`（含 `models.provider_args.openai.streaming=true`，V-045） |
| report preset | `default` |
| lang | `en-US` |
| 数据源 | yfinance + FRED（美股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认阻断；`.env` 未改） |
| 备注 | 该 NVIDIA 模型历史上金额 x10（量级放大 10 倍）问题突出；用户已授权测试 session 代理人工修订（证据无歧义时 `adjust --file`，解析/单位词表受限但证据可确认时按 V-005 逐项豁免）；`SPCX` 可能为合成/测试标的 |

## 2. 执行顺序与结论

严格串行，一次只跑一只：`AAPL -> AMZN -> DRI -> FUTU -> GS -> INTC -> JNJ -> JPM -> NVDA -> ORCL -> SPCX -> TSLA -> XOM`。

逐标的明细见 [`matrix.md`](matrix.md)。

## 3. 程序 bug 清单

| bug_id | run_id | ticker | severity | status | 摘要 |
|---|---|---|---|---|---|
| BUG-R11-001 | 20261223_061747_c44b01 | AAPL | question | fixed | market_analyst LLM request #3 连续 3 次 31.4s `Connection error`（V-045 启用 streaming 后复测通过） |
| BUG-R11-002 | 20261223_070443_e8433b | AMZN | blocker | fixed | `assess_resume.py` 在草稿修正并清理 PM 审核缓存后仍读旧 `report_review.json` `impact=analysis`，造成 resume 死锁（V-047） |
| BUG-R11-003 | 20261223_070443_e8433b | AMZN | blocker | fixed | V-045 `streaming: true` 未接入生产 `invoke()` 路径，NVIDIA ~30s 静默断连在 PM review 重现（V-049） |

## 4. 代理人工修订摘要

| run_id | ticker | 修订方式 | 数量 | 摘要 |
|---|---|---|---|---|
| （暂无） | | | | |

### AMZN 代理人工修订摘要（20261223_070443_e8433b）

- 14 项 `market_analyst` `derived_unverified` 拒绝：模型把结构化字段路径写进 `quote`（如 `ev-0026 indicators.rsi=60.69`）却留空 `source_path`；经 `validation --suggest-corrections` + 本地模拟 + `--dry-run`，分 2 批执行 43 项 `adjust --file`（14 项清空 `quote`、15 项 `evidence_ids`/`period`、14 项 `source_path`），全部 `confirmed=false, allow_unverified=false`，修订后 14 verified/3 partial/0 rejected。
- 1 项 `report_generator.draft_report` 引用修正：`[ev-0014–ev-0018; medium priority]` → `[ev-0023; medium priority]`（PM i-0001），使草稿摘要变化并清理 `project_manager` 缓存，触发 PM 重审。
- 1 项主会话批准的代理草稿算术修正（AMZN `adj-0002`）：`5.7×` → `6.8×`（4 处），依据 `ev-0001` Net Debt 2026-09-30 117.342B / 2026-03-31 17.258B = 6.799x；属模型算术错误，不是程序 bug。修正后 `assess_resume.py` 仍被旧 attempt 2 的 `impact=analysis` 卡住，登记为 `BUG-R11-002`，V-047 修复后复测通过。
- PM review attempt 3（`verdict=needs_revision`）的 i-0001 / i-0002 声称 `ev-0001` 不含 Mar 2026 Net Debt / +$38.4B Working Capital，但 `ev-0001` CSV 明确含 `Net Debt,117342000000.0,17258000000.0` 与 `Working Capital,-2882000000.0,38399000000.0`（列 `2026-09-30,2026-03-31`）；PM 试图把正确的 6.8× 改回错误的 5.7×，且 `lr-0001` `expected_occurrences=2` 与草稿 4 处不符导致 finalize 失败。登记为 V-048（模型输出；非程序 bug），主会话批准第二次代理草稿修正（`adj-0003`–`adj-0008`，6 项精确替换，在草稿中显式写出 `ev-0001` CSV 原值与 117.342/17.258=6.799× 计算），仅清理 `project_manager` 缓存，V-047 门禁允许 attempt 4 重审。
- PM review attempt 4（`verdict=approved` 但 i-0001 `impact=analysis`）：仍指 6.8× 与 research_manager/risk_manager 的 5.7× 不一致，称「tool could not read CSV content」；其 `required_fix` 明确允许「If the draft's 6.8× is correct, add a footnote explaining the upstream discrepancy」。已核实 `ev-0001` CSV 仅 5411 字符 / 58 行，`_parse_csv(csv, 100)` 选中 `Net Debt` 行，PM 审阅工具 `create_evidence_tools(include_analysis_outputs=True)` 具备 `get_evidence` / `get_evidence_fields`，属模型未有效调用工具的 V-048 延续；暂停待主会话决定。
- 主会话批准第三次代理草稿修正（`adj-0009`–`adj-0012`，4 项精确替换）：按 attempt 4 `required_fix` 在 Section 2.2 增加「Net debt surge reconciliation (ev-0001)」脚注（CSV 表头与 `Net Debt`/`Working Capital` 原行、117.342/17.258=6.799×、明确 research_manager 与 risk_manager 的 5.7× 均为算术转录错误），并在 1.1/5.3 交叉引用；仅清理 `project_manager` 缓存，V-047 允许 attempt 5 重审。attempt 5 PM review request #1 32.8s `Connection error`，定位为 V-045 流式配置未接入 `invoke()`，登记 `BUG-R11-003`，V-049 修复后 attempt 6 端到端通过。

| run_id | ticker | 修订方式 | 数量 | 摘要 |
|---|---|---|---|---|
| 20261223_070443_e8433b | AMZN | `adjust --file`（data_refs） | 43 | 14 项 `market_analyst` `derived_unverified`：清空结构化 `quote`、补 `source_path`/`evidence_ids`/`period`，全 `allow_unverified=false` |
| 20261223_070443_e8433b | AMZN | `adjust --file`（draft_report，主会话批准） | 1+6+4 = 11 | 引用修正 `ev-0014–ev-0018`→`ev-0023`；算术修正 `5.7×`→`6.8×`（4 处）；显化 `ev-0001` CSV 原值；按 PM attempt 4 `required_fix` 增加对账脚注（V-048 模型输出） |
| 20261223_093455_cd6605 | GS | `adjust --file`（draft_report，主会话批准） | 7+1 = 8 | 7 个编号标题去除 `**` 粗体包装（attempt 1 missing required section 1..7）；1 项草稿引用补 `[ev-0005]`（attempt 2 `lr-0001` context 失配 + 误引 `ev-0027`，V-048 模型输出） |
| 20261223_101854_7cc4cc | INTC | `adjust --file`（data_refs，证据明确） | 8 | 2 项 `derived_unverified`（`dr-030` / `dr-032`）：补 `formula`、清空计算式 `quote`、`evidence_ids` 收敛至 `ev-0004`、补 `source_path`，全 `allow_unverified=false` |
| 20261223_110511_68d4b3 | JNJ | `adjust --file`（data_refs，证据明确） | 1 | `DR-09` `unsupported_unit`：`billion USD per year`→`billion USD`（`ev-0028` 逐字 "4.6 billion dollars a year"，保留 4.6 与 1e9 量级），`allow_unverified=false` |
| 20261224_003342_bf885c | NVDA | `adjust --file`（V-005 逐项人工确认豁免） | 1 | `sentiment_analyst` `ref-015` `dow_daily_pct_change=0.65 %`：`ev-0027` 原文 "rose 0. 65% to 50,106."（源新闻小数点带空格），quote/数值解析失败并误给 1.0；`confirmed=true, allow_unverified=true` 仅豁免该 ref，不改值 |
| 20261224_022703_fb3608 | ORCL | `adjust --file`（证据明确 + V-005） | 8+10+1 = 19 | `sentiment_analyst` 2 项真实 10x 金额修正（`ref-019` 300→3000 亿美元、`ref-020` 20→200 亿美元，依据 `ev-0028` `$300B+`/`$20B`）；`fundamentals_analyst` 5 项 derived `evidence_ids` 去 `ref_*` 改 `ev-0001/0003/0004` + 10 项 `formula`/`inputs` 数值化（值算术已逐项核验）；`ref-024` 40000 jobs 按 `ev-0028` "layoff 40k workers" 做 V-005 逐项豁免（unit 词表/40k 解析受限）；`research_manager` `ref_free_cash_flow_ttm` -5386→-53859.749888 million USD（10x，依据 `ev-0004` `-53859749888 USD`） |
| 20261224_034010_55a997 | SPCX | `adjust --file`（V-005 逐项人工确认豁免） | 1 | `news_analyst` `ref-016` `trump_account_signups=2.3 百万`：`ev-0027` 标题逐字 "2.3 million Trump Account sign-ups"，计数单位词表不含 `百万`；`confirmed=true, allow_unverified=true` 仅豁免该 ref，不改值 |
| 20261224_044254_d975df | SPCX（重跑） | `adjust --file`（V-005 逐项人工确认豁免 + 主会话批准并执行的 `draft_report`） | 2 + 7 = 9 | `sentiment_analyst.ref-019` 与 `research_manager.ref_starlink_subs` `starlink_subscribers=13.6 million subscribers`：`ev-0028` 逐字 `13.6M`（V-005 豁免，不改值）；`draft_report` 7 项精确替换共 12 处（`Analytical tilt`→`Analytical Bias`、`0.49353%`→`49.353%` ×2、`0.12645%`→`12.645%` ×2、`-0.08613%`→`-8.613%` ×2、`0.01794%`→`1.794%`、`0.56755%`→`56.755%`、`-$3,431,000,0064.0`→`-$3,431,000,064.0` ×3，V-060） |
| 20261224_065106_a5c0fe | TSLA | `adjust --file`（仅补 `formula` 字段，值与 quote 不变，非 V-005） | 1 | `sentiment_analyst.ref-007` `stocktwits_bullish_share_of_labeled=66.67%`：补 `formula="8 / (8 + 4) * 100"`（`ev-0028` `bullish=8, bearish=4`，模型原只写在 `basis`），转为 derived `partial`（V-061） |
| 20261224_114410_784e65 | XOM（全新重跑） | `adjust --file`（仅补 `formula` 字段，值与 quote 不变，非 V-005） | 1 | `sentiment_analyst.ref-005` `xom_directional_article_bullish_share=60.0%`：补 `formula="3 / (3 + 2) * 100"`（`ev-0027` 3 bullish / 2 bearish 定向文章，模型原只写在 `basis`），拒绝 `value_scale_mismatch` 误报建议 `6.0`，转 derived `partial`（V-065） |

### GS 代理人工修订摘要（20261223_093455_cd6605）

- attempt 1：草稿 7 个二级编号标题写成 `## **1. ...**` … `## **7. ...**`，`validate_report()` `_HEADING_SECTION_NUMBER_PATTERN` 要求标题文本以数字开头，7 个 required section 全判缺失；主会话 `ho-R11-007` 批准 7 项精确标题格式替换（内容不变，仅删 `**`），仅清理 `project_manager` 缓存。
- attempt 2：PM `verdict=approved` 但 `lr-0001` 的 `context_before`/`context_after` 非逐字（漏 `- **...**`）且都在目标句之前，平台正确拒绝；`lr-0001` 还误引 `[ev-0027]`（`ev-0027` 无 Nvidia -4%/Marvell -9% 与 consumer confidence），实际证据是 `ev-0005` 两条原文标题。主会话 `ho-R11-008` 批准 1 项精确替换补 `[ev-0005]`（修复 i-0001/i-0002），attempt 3 approved/passed、0 issues。均属 V-048 模型输出偏差，非程序 bug。

### INTC 代理人工修订摘要（20261223_101854_7cc4cc）

- 首次运行在 `fundamentals_analyst` 阻断：`dr-030` Current Ratio (2.21) 与 `dr-032` Debt to Equity (0.38) 的 `quote` 写入计算过程（如 `Derived: 82574/37396 = 2.21 (ev-0001)`）却未填 `formula`/`source_path`，被 `derived_unverified` 拒绝；数值本身直接见于 `ev-0004` `fields["Current Ratio"]=2.208` 与 `fields["Debt to Equity"]="38.108% (0.38x)"`。
- 因 `adjust --dry-run` 非累积且 `validate_data_refs` 先检查 `_quote_has_calculation` 再检查 `source_path`，分 2 批：先补 `formula`（`82574/37396`、`38.108%/100`）使状态转 `partial`，再清空 `quote`、收敛 `evidence_ids` 至 `ev-0004`、补 `source_path`；共 8 项，全 `confirmed=false, allow_unverified=false`，resume 1 次完成全部下游与 PM attempt 1 approved/passed。

### ORCL 金额 x10 与 derived 引用修正摘要（20261224_022703_fb3608）

- 首次运行在 `sentiment_analyst` / `fundamentals_analyst` 阻断 8 项：`value_scale_mismatch` 2 项（真实 10x 金额错误）、`unsupported_unit` 1 项（`40k workers`/`jobs`）、`unknown_evidence` 5 项（模型把 `ref_*` 当作 `evidence_ids`）。`validation --suggest-corrections` 自动给出 2 项 10x 修正建议；其余按证据逐项核验后分 2 批 `adjust --file`（因 dry-run 不对同 ref 累积，先改 `evidence_ids`、再改 `formula`/`inputs`），resume 1 次。
- `research_manager` 在 resume 中又暴露 1 项真实 10x 金额错误：`free_cash_flow_ttm` 报 `-5386 million USD`，`ev-0004` 原文 `-53859749888 USD` = `-53859.749888 million USD`；按建议修正后 resume 1 次完成全部下游与 PM attempt 1 approved/passed。
- 本轮 3 处 10x 均由 `data_refs.value_scale_mismatch` 确定性阻断并正确修正，未进入报告；`narrative_amount_scale` 启发式 warning 仍为 0。

## 5. 已知限制与残留风险

- 新模型行为差异（NVDA，2026-12-24）：`nvidia/nemotron-3.5-super-vl-120b-a12b` 在 `research_manager` 辩论阶段 2 次触发 `finish_reason=length`（`quick.max_tokens=16384` 不足；1 次 `bull_rebuttal`、1 次 `research_manager` 本身），按设计显式失败、不自动续写；另出现多次 `get_evidence_fields` 参数把 list 写成 JSON 字符串、1 次格式修复。主会话 `ho-R11-009` 决定：后续新模型标的统一使用运行时 `--set models.quick.max_tokens=32768`（与 `deep.max_tokens=32768` 对齐），本轮中途不改 `config/default.yaml` / `config/default_cn.yaml`，Round 11 结束后再评估是否将 32768 设为默认；不绕过任何校验门禁。
- SPCX 首跑（20261224_034010_55a997，模型输出问题，非程序 bug，留样不修改）：所有 8 个角色分析完成、28 证据齐全、data_refs 98/67/0/1；但 `report_generator` 草稿仅 9391 B，在 Section 3 句中提前结束（未触发 `finish_reason=length`，属新模型过早停止生成），缺章节 4–7 及必需披露 `Analytical Bias`（头部写 `Analyst Tilt: Neutral`）。PM attempt 1 `needs_revision`，2 项 high `impact=analysis`，`assess_resume.py` 返回 `resume_allowed=false` / `recommended_action=ask_user_reanalysis`。主会话 `ho-R11-011` 决策：保留该 run 留样，允许一次全新重跑（新 run_id、不 resume、不手改草稿）；若重跑仍早停/结构失败则标记 `model_output_incomplete` 放弃并进入 TSLA。
- SPCX 重跑收尾（2026-12-24 14:05:24）：主会话批准 V-060 草稿 7 项修正（`draft_report`）后自行执行了 `adjust --file` 与 resume（测试 session 随后的 dry-run 因此报旧串未找到；已核对 `manual_adjustments` adj-0001..0007 与 `run.log` 确认为主会话并行操作）。PM attempt 2 提出 2 个新问题（`i-0001` 引用 `ev-0024` MFI 误作价格/成交量证据；`i-0002` Section 1 `161.4%` 与 Section 2 data_ref `1.614%` 不一致），PM 在 finalize 中用自带 2 项 `literal_replacements` 精确替换成功（`r-0001` 去掉 `ev-0024`，`r-0002` 在 Section 1 注明 `data_ref value 1.614 labeled as %` 并对账），`validation.before/after` 均为空、`status=passed`，attempt 2 `verdict=needs_revision` 但 `status=passed`，生成最终报告 24299 B（sha `c374a77e…`），manifest citations 30。`assess_resume.py` `phase=completed, next_action=complete`。残余模型输出语义问题：`fundamentals_analyst` 某 TTM revenue growth data_ref 值为 `1.614` 单位 `%`（应为 `161.4%` 或 ratio `1.614`），属 V-060 同类小数比率/% 标签混淆；报告正文已披露对账，未阻断定稿。
- TSLA（12/13，20261224_065106_a5c0fe）外部模型服务中断暂停（非程序 bug）：
  - 首跑 14:51–15:09：`sentiment_analyst.ref-007`（`stocktwits_bullish_share_of_labeled=66.67%`）因模型把计算公式写在 `basis` 而未填 `formula` 被判 `value_not_found`（`ev-0028` 明确 `bullish=8, bearish=4`）；用 `adjust --file` 仅补 `formula="8 / (8 + 4) * 100"`（值与 quote 不变），转为 derived `partial`（17 verified / 1 partial / 0 rejected），非 V-005 豁免。
  - resume 1（deep=32768）：`research_manager` 因 `finish_reason=length` 截断失败（V-054 同类模型输出问题）；用运行时 `--set models.deep.max_tokens=49152` resume 2 后 `research_manager`（44 条 warning、0 rejected）、`trader`、`risk_manager`、草稿（14201 B，sha `a7366daa…`）全部完成并缓存。全 run data_refs 合计 121 verified / 64 partial / 0 rejected / 0 exempted，120 warnings（118 data_refs + 2 period_label），0 blocking，无 x10 / `narrative_amount_scale` 告警；28 证据（仅可选 `sentiment_social_reddit` 缺口，Arctic Shift HTTP 301）。
  - PM review 连续 3 次（attempt 001/002/003，16:37 / 16:38 / 16:41，含恢复 `deep=32768` 的一次受控对照）均在 request #1 后 32.8–32.9s 报 `Connection error`（attempts `review.json` 已记录 `status=failed`）。独立最小探针（`max_tokens=1024`，提示词仅 `"Reply with exactly: OK"`）在流式（32.1s）与非流式（32.7s）下同样报 `Connection error`，而 `GET https://integrate.api.nvidia.com/v1/models` 1.57s 返回 HTTP 200 → 判定为 `nvidia/nemotron-3.5-super-vl-120b-a12b` 推理端点外部服务中断（V-063），非程序 bug，不登记 BUG YAML。按主会话 `ho-R11-014` 决策暂停。
  - 恢复与通过（16:50:20–16:57:17）：16:49:49 最小探针 1.58s 返回 `"OK"`（streaming=true），`assess_resume.py` 确认 `resume_allowed=true`、`next_action=run_review` 后用 `--set models.quick.max_tokens=32768 --set models.deep.max_tokens=49152` 一次 resume 通过（exit=0）。PM attempt 4 `verdict=needs_revision` 但 `status=passed`：唯一 issue 为 `i-0001`（high `text_only`），草稿把披露标签写成 `**Analysis tilt:**`（白名单不含），PM 用自带 `literal_replacements` `lr-0001`（report scope、expected=1、matched=1、replaced=1）改为 `**Analytical Bias:**` 后 `validation.after=[]`、`status=passed`。最终报告 `runs/20261224_065106_a5c0fe/report/TSLA_default_en-US_20261224_065106_a5c0fe.md`（15200 B，sha `beac29b17f85…`），35 citations。TSLA 最终 data_refs 121 verified / 64 partial / 0 rejected / 0 exempted（无 V-005 豁免），120 warnings（118 data_refs + 2 period_label），0 blocking，无 x10 / `narrative_amount_scale` 告警。
- XOM（13/13，20261224_085903_cacfc4）与 finalize 失败：新跑带运行时 `--set models.quick.max_tokens=32768 --set models.deep.max_tokens=49152`，16:59:04 启动。28 证据（仅可选 `sentiment_social_reddit` 缺口，Arctic Shift HTTP 500/301）。17:20:29 `research_manager` 多空辩论 `bear_rebuttal` 请求 #1 在 32.9s 报 `Connection error`（V-063 外部端点断连），按 `STOP_ON_CONNECTION_ERROR` 当时停止且未重试。之后 18:23:36 有一次续跑（非本测试 session 发起）完成全部角色与草稿：`research_manager` 42/44/0/0（80 warnings）、`trader`、`risk_manager`、`report_generator` 草稿 20962 B（sha `b860dacd…`，19:28:20）。全 run data_refs 合计 99 verified / 118 partial / 0 rejected / 0 exempted，216 warnings（214 data_refs + 2 period_label），0 blocking，无 x10 / `narrative_amount_scale` 告警。PM attempt 1 `verdict=needs_revision` 提出 3 issues：`i-0001`（high `impact=analysis`：草稿引用 37 个不存在的 `ev-0030`–`ev-0086`，允许范围为 `ev-0001`–`ev-0028`）；`i-0002`（high `text_only`：披露标签 `Analysis Tilt`/`Analysis tilt`，PM 用 2 项 `literal_replacements` `lr-0001`/`lr-0002` 各匹配/替换 1 处修好）；`i-0003`（medium `impact=analysis`：有效 ID 系统性错位，如流动比率引 `ev-0014` RSI、ROE/ROA 引 `ev-0011` 收益率曲线/`ev-0012` VIX、RSI 引 `ev-0004` 基本面、CPI 引 `ev-0001` 资产负债表，覆盖 §2.1–2.5、§3.1–3.5、§4.1–4.3、§5.1、§6.1）。`finalize_report()` 报 3 条校验错误（`unknown evidence citations`、`unresolved high-severity review issues`、`analysis-impacting review issues require user-initiated re-analysis`）并正确拒绝落盘，仅保留 `report/attempts/001/draft.md` + `review.json`，manifest citations=0。`assess_resume.py`：`phase=finalize, status=failed, resume_allowed=false, recommended_action=ask_user_reanalysis`（2 项 `impact=analysis`）；属新模型严重引用幻觉/ID 整体偏移（V-064，V-048/V-060 家族新形态，非程序 bug，非端点问题）。主会话 `ho-R11-017` 决定：今晚不再重跑，失败样本原样保留且不再 resume；下个 session 用新 run_id 全新重跑（不 resume、不手改草稿），命令 `.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang en-US run --ticker XOM --config config/default.yaml --set models.quick.max_tokens=32768 --set models.deep.max_tokens=49152`；若再现严重引用幻觉/错位则标记 `model_output_incomplete` 并以 12/13 收尾、不重复重试。
- XOM 全新重跑通过（13/13，20261224_114410_784e65，`ho-R11-017` 用户批准，新 run_id、不 resume 旧 run、不手改草稿；19:44:11–21:02:57，1 次 resume）：
  - 首跑 19:44–20:03 在 `sentiment_analyst.ref-005` `xom_directional_article_bullish_share=60.0%` 触发 `value_scale_mismatch`（`report 60 % looks like a 10x scale error; closest evidence value is 6 %`）。`ev-0027` 明确 5 篇定向 XOM 新闻中 3 bullish / 2 bearish，60% = `3/(3+2)*100` 正确；`--suggest-corrections` 建议 `new_value=6.0` 是把证据中无关数字（`6 million tonnes`、`66-year-old`）当最接近值的**启发式误报（V-065）**，未采纳。按 TSLA `ref-007`（V-061）同样模式仅补 `formula="3 / (3 + 2) * 100"`（值/单位/quote 不变，非 V-005），转 derived `partial`、0 rejected 后 resume ×1。
  - resume 后 `research_manager`（55 warnings）、`trader`、`risk_manager`、`report_generator` 全部完成；27 证据（可选 `sentiment_social_reddit` HTTP 500/301 与 `sentiment_social_stocktwits` 403 缺口），41 citations，**最终报告引用 ID 全部落在 `ev-0001`–`ev-0027`、0 幻觉 ID（V-064 未复发）**；全 run data_refs 82 verified / 95 partial / 0 rejected / 0 exempted，186 warnings（184 data_refs + 2 period_label），0 blocking，无真实 x10 错误。
  - PM attempt 1 `verdict=needs_revision` 但 `status=passed`：2 issues 均 `text_only`（`i-0001` high `Analytical tilt` 披露标签；`i-0002` medium 技术指标引用 ID 错位），PM 自带 10 项 `literal_replacements` 全部命中应用（含 2 处标签与 8 处指标 ID 修正），`validation.after=[]`。最终报告 `runs/20261224_114410_784e65/report/XOM_default_en-US_20261224_114410_784e65.md`（18301 B，sha `c3d4dfd35524…`；HTML 20990 B），`assess_resume.py` `phase=completed, next_action=complete`。失败样本 `20261224_085903_cacfc4` 原样保留；**Round 11 最终 13/13 passed**。
- 启发式 warning（如 `narrative_amount_scale`、`value_scale_mismatch` 误报）只记录、不阻断，不当作程序 bug；若连续多只标的误报/阻断则按程序 bug 登记。
- 程序 bug 立即暂停、写 `bugs/BUG-R11-XXX.yaml` 并 `[TEST_ISSUE]`，等待 `[PROGRAM_FIXED]` 后再 resume/retest 当前标的。
- `SPCX` 若出现 `stop_data_unavailable` / `stop_empty_evidence`，记录 blocked/unsupported，不循环 resume。
- 不 commit / push / tag，不发送密钥或完整报告正文。
