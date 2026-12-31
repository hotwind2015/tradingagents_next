# v1.0 Round 10 测试报告：followup5（语言注册表 / 报告草稿漂移）+ followup6（记录列表排序 / 日期覆盖）合并测试

> 状态：**通过（run-level passed；0 程序 bug / 0 open bug，另有 2 项非阻断观察待主 session 判断）**（2026-12-19）。
> 阶段 A 离线复核全部通过；阶段 B 新建 AMZN `en-US` 真实 run `20261219_120121_3daf43` 经 3 项证据无歧义 `adjust --file` 修订（无 `allow_unverified`、无豁免）后 resume 完成，exit=0、报告定稿。未 commit / 未 push / 未 tag；未改源码/模板/i18n/`.env`/`runs/` 产物；未设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`。
> 结论：followup5（V-011/V-012）与 followup6（V-006/V-014）在真实 en-US run 中均按预期工作；65/65 + 78/78 独立检查通过，i18n parity 720/720，py_compile 14/14，定向 pytest 307 passed（专项 39 passed）。

## 1. 目标与环境

- 目标：阶段 A 离线独立复核 followup5（V-011 语言注册表、V-012 报告草稿语言漂移检查）+ followup6（V-006 记录列表读取降序、V-014 日期键/覆盖/`records_date_range`）；阶段 B 用一次真实 `--lang en-US` AMZN run 同时覆盖两项修复。
- 基线：代码提交 `130fa8c`（followup5）+ `07f3f8b`（followup6）；测试时 HEAD `e2f845b`（仅 release notes/checklist 文档更新），工作区干净（本轮写报告前）。
- 约束：不 commit / push / tag；不改源码/模板/i18n/`.env`/`runs/` 产物；不改 `.gitignore`；默认阻断 `TRADINGAGENTS_VALIDATION_BLOCKING=1`；网络中断按 `[TEST_PAUSED]` 记录，不无限重试。
- 合并 diff：`130fa8c` 14 文件（语言注册表 `tradingagents/config/languages.py`、CLI/Orchestrator/RoleRunner/Reporter/PM/漂移检查/提示词 i18n）；`07f3f8b` 4 文件（`tradingagents/evidence/record_dates.py` 新增、`evidence/context/tools.py`、`evidence/indexer.py`、`AGENTS.md`）。

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-19 |
| 测试 session | 本 session（`ses_d7e94a5c7ffeD3RDsnhTAOb4JJ`） |
| 主 session（汇报目标） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 基线 | 代码 `130fa8c` + `07f3f8b`；测试时 HEAD `e2f845b`（仅 release notes/checklist 文档） |
| 阶段 B run | AMZN（美股），`--lang en-US`，`config/default.yaml`，`--set models.deep.request_timeout=600`，`20261219_120121_3daf43` |
| 模型 | `nvidia/nemotron-3-ultra-550b-a55b`（OpenAI 兼容端点，base_url 主机 `integrate.api.nvidia.com`） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（`.env` 未改，无 bypass；`validation.suppressed=[]`、`validation_only=false`） |

## 2. 阶段 A：离线复核（全部通过）

证据目录：`tests/manual/round-10/`。

### A1 基线 / diff 核对
- `git log` 确认 `130fa8c`、`07f3f8b` 为最近两个代码提交；`git show --stat` 文件数与上表一致；工作区干净；`.env` `TRADINGAGENTS_VALIDATION_BLOCKING=1`、`TRADINGAGENTS_LANG=zh-CN`。
- 本 session 未提交、未改任何受跟踪源码/模板/i18n/runs。

### A2 语言注册表（V-011 / V-012）
脚本 `tests/manual/round-10/verify_phase_a.py`（输出 `phase_a_verify.txt`，**65/65 PASS**）：

| 检查 | 结果 |
|---|---|
| 别名归一 `en_US`/`en-US`/`EN_us`/`en`/`English` → `en-US`；`zh_CN`/`zh-CN`/`ZH_cn`/`zh`/`简体中文`/`中文` → `zh-CN` | PASS |
| `language_prompt_word` / `language_drift_class` 走注册表（`English` / `简体中文`；`en` / `zh`） | PASS |
| 未知值 `fr-FR`/`de-DE`/空串/`japanese` → `ValueError`（不静默回退） | PASS |
| `set_i18n("en_US")` → canonical `en-US` + `languages.en_us == English`；`set_i18n("zh_CN")` → `zh-CN` + `简体中文` | PASS |
| CLI `--lang fr-FR --help`、`run --lang fr-FR`、`--lang=ja_JP` → exit 2，stderr 含 `error:`、原值与支持语言码 | PASS |
| CLI 帮助本地化：`--lang en_US --help` 英文（`Config-driven...`、`Override the report language`，无 CJK）；`--lang zh_CN --help` 中文（`配置驱动的多智能体投资分析`、`覆盖报告语言`） | PASS |
| 报告提示词（default preset，经生产 `PromptRenderer.render_string` 渲染实际模板）：`en_US`/`en-US` 的 system/user/forced_final 均为 `English`（`请用 English 为 AMZN 撰写报告`、`报告正文必须使用 English`）；`zh_CN`/`zh-CN` 均为 `简体中文`；无未渲染 `{{ output_language }}` | PASS |
| 分析师提示词（真实路径 `renderer.render("analysts/market_spec.yaml", prepare_context(ctx))` 后 YAML 解析）：`en_US`/`en-US` system+user 为 `English`；`zh_CN`/`zh-CN` 为 `简体中文` | PASS |
| PM `_output_language` 与 Reporter `_prompt_context.output_language` 对 `en_US`/`zh_CN` 分别返回 `English`/`简体中文` | PASS |
| `save_report_files(lang="en_US")` → 文件名 `_en-US_`、HTML `<html lang="en-US">`（无 `_en_US_`）；`zh_CN` → `_zh-CN_`、`<html lang="zh-CN">` | PASS |
| `output.lang` canonical 写入 `effective_config.yaml`：`Orchestrator.run` 将 `output.lang` ProvenanceField 归一为 canonical 后 `write_snapshot`，下游 `base_ctx.lang`/`RoleRunner.output_language` 均用 `final_lang`（代码路径复核）；真实 run 落盘值在阶段 B 验证 | PASS（代码路径）；阶段 B 已复核 |

说明：`EvidenceManifest`（schema v1）本身没有语言字段，本次未新增；`output.lang` 的持久化位置为 `effective_config.yaml` 快照（`fields.output.lang.value: en-US`）、报告/草稿文件名与 HTML `lang`。

### A3 报告草稿语言漂移（V-012，warning-only）
- `report_generator` 输出 `fields.draft_report` 为长中文、目标 `en-US` → 记录 warning `run.report_draft_language_drift`（实际文案：`角色 report_generator 的 draft_report 语言与目标语言不一致：期望 en，检测到 zh。报告草稿建议与目标语言保持一致。`）；返回 True，不抛错、不改输出字段。
- 同一输出目标 `zh-CN` → 不告警；`draft_report` 为英文 + 短中文 `narrative`（如“报告草稿已生成。”）目标 `en-US` → **不误报**（证明读取的是 `fields.draft_report` 而非短摘要 narrative）。
- 非 Reporter 角色（`risk_manager`）仍检查 `narrative`：英文 narrative + 目标 `zh-CN` → `run.output_language_drift` warning。
- 未知 `output_language` 传给 `expected_language` → `ValueError`。
- `RoleRunner` 调用点（`role_runner.py:105/151`）仅记录 warning、不检查返回值、不阻断；不改变角色输出与校验门禁。

### A4 记录列表读取排序 / 日期覆盖（V-006 / V-014）
临时 run（非真实 run，不修改 `runs/`）构造 6 条 raw 证据：

| 检查 | 结果 |
|---|---|
| `get_evidence`：akshare 持股列表（`截至日期` 文件顺序升序）→ 返回 `2026-09-30 / 2024-06-30 / 2004-04-12` 最新在前；yfinance 内部人列表（`Start Date`）→ `2026-12-01` 最新在前；通用 `date` 列表同样降序；无日期键列表保持原序 | PASS |
| raw 证据文件在全部 `get_evidence`/`get_evidence_fields`/`list_evidence` 调用后字节完全一致（`phase_a_verify.py` 前后 `read_bytes()` 对比） | PASS |
| `get_evidence_fields` 单条 `holders` limit=2 → 最新 2 行在前，`records_row_selection=latest_by_date`，`records_date_range={start_date:2024-06-30,end_date:2026-09-30}`，`records_date_range_by_field.holders` 同步 | PASS |
| `get_evidence_fields` 单条 `transactions`（`Start Date`）limit=3 → 最新 3 行在前，范围 `2025-11-02..2026-12-01` | PASS |
| 多字段不同日期范围（`holders` + `transactions`）→ `records_date_range_by_field` 两字段各自范围，不误合并顶层 `records_date_range` | PASS |
| 多字段相同日期范围 → 各字段范围 + 合并顶层 `records_date_range` 一致 | PASS |
| 批量 `evidence_ids=[ev-0001, ev-0002]` → `count=2`，每条记录各自最新在前 + 各自 `records_date_range` | PASS |
| `indexer._coverage`：akshare 持股列表推导 `2004-04-12..2026-09-30`、`records=3`；yfinance `Start Date` 列表推导 `2025-05-21..2026-12-01`、`records=4`；显式 `start_date/end_date/records` 优先且不被覆盖；仅缺 `end_date` 时由列表补 `2026-09-30`；无日期键列表日期保持 null（`records` 仍计数） | PASS |
| `create_indexer` 扫描后条目 coverage 暴露上述范围；`list_evidence` 输出显示 `range=2004-04-12..2026-09-30` 与 `range=2025-05-21..2026-12-01` | PASS |

### A5 i18n parity / 语法 / 定向 pytest

| 检查 | 结果 | 证据 |
|---|---|---|
| i18n 双 catalog parity | **720/720**，union 720，missing_en=0、missing_zh=0、非字符串叶子=0；新增 `errors.unknown_language`、`run.report_draft_language_drift` 双语均存在，`parity=PASS` | `i18n_parity.txt` |
| `py_compile`（followup5/6 涉及 14 文件） | 14/14 OK | `py_compile.txt` |
| 定向 pytest：`tests/evidence tests/run tests/roles tests/cli tests/report tests/language_registry --ignore=tests/report/test_report_generation.py` | **307 passed**（37.69s） | `pytest_targeted.txt` |
| followup5/6 专项 pytest：`tests/language_registry tests/run/test_language_check.py tests/evidence/test_record_dates.py` | **39 passed**（10.78s） | `pytest_followup56.txt` |

说明：`tests/report/test_report_generation.py` 为本地既有缺陷（导入 `ReportGenerator`/`ReportConfig` 但 L149 使用未定义 `ReportRole`），不属于本轮基线改动，按约定排除并保留现状。`tests/` 为 Git 忽略目录，未改忽略策略、未强制添加。

## 3. 阶段 B：AMZN `en-US` 真实 run

### 3.1 命令与执行时间线

- 启动命令：`.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang en-US run --ticker AMZN --config config/default.yaml --set models.deep.request_timeout=600`（默认阻断）。
- 网络预检：`integrate.api.nvidia.com:443` TCP 可达，API key 存在；`.env` 保持 `TRADINGAGENTS_VALIDATION_BLOCKING=1`、`TRADINGAGENTS_LANG=zh-CN`。
- 日志/审计：`tests/manual/round-10/AMZN_en-US.stdout.log`（首次）、`AMZN_en-US_resume1.stdout.log`（resume）；`analyze_phase_b.py` 输出 `analyze_phase_b.txt`（**78/78 PASS**）；辅助记录 `record_lists_real_run.txt`、`details_scan.txt`、`final_artifact_scan.txt`。

| 阶段 | 时间/耗时 | 结果 |
|---|---|---|
| 首次 run | 819.1s，exit=1 | 4 分析师完成；`sentiment_analyst` dr-06 rejected 阻断下游（预期门禁），`research_manager` 及下游未运行 |
| adjust 1–3 | — | `adjust --file` 修订 `dr-06` 3 项（先 formula，再 unit、inputs；先 dry-run 再 apply，exit=0），`sentiment_analyst` rejected=0、状态 partial、`downstream_allowed=true`；无 `allow_unverified`/无豁免 |
| resume 1 | 1695.8s，exit=0 | 证据补齐 `ev-0029`；4 分析师复用缓存；`research_manager` → `trader` → `risk_manager` → `report_generator` → PM 审核 → finalize 全部完成，报告 #1 生成 |

首次 run 分析师状态（修订前/后记录）：`market_analyst` partial（14 verified/5 partial/0 rejected，10 rule warnings）；`news_analyst` partial（3/7/0，14 warnings）；`fundamentals_analyst` partial（26/38/0，74 warnings）；`sentiment_analyst` 首次 rejected dr-06（`stocktwits_bullish_bearish_ratio`，value 70，unit `% bullish of tagged`，`failure_kind=unsupported_unit`），修订后 partial（6 verified/3 partial/0 rejected，5 warnings）。`research_manager` partial（23 verified/15 partial/0 rejected，28 warnings）；`trader`/`risk_manager` 无 data_refs。全部 `downstream_allowed=true`（有 data_ref_validation 的角色）。

### 3.2 dr-06 修订明细（3 项 `manual_adjustments`，证据无歧义）

原输出模型把 StockTwits 派生比率 `bullish/(bullish+bearish)=7/(7+3)=70%` 写成数值 70、但单位使用白名单外的 `% bullish of tagged`，且未填 `formula`/`inputs`，导致 70 在 ev-0028 原文中无法按派生口径核验；证据 `raw/ev-0028.json` 明确 `bullish=7`、`bearish=3`（`total=30`、`bullish_pct=23`、`bearish_pct=10`）。

| adjustment_id | 字段 | 原值 → 新值 | 证据 |
|---|---|---|---|
| adj-0001 | `formula` | `''` → `'bullish / (bullish + bearish) * 100 = 7 / (7 + 3) * 100 = 70'` | ev-0028（先应用 formula 解除拒绝；对应 `adjust_sentiment_formula.json`） |
| adj-0002 | `unit` | `'% bullish of tagged'` → `'%'` | ev-0028（对应 `adjust_sentiment_unit_inputs.json`） |
| adj-0003 | `inputs` | `[]` → `['bullish=7', 'bearish=3']` | ev-0028（同上文件第 2 项） |

全部 3 项：`source=file`、`confirmed=false`、`allow_unverified=false`、`status=applied`、`ref_after` 完整快照、reason 齐全；未手改 `runs/` 输出、未使用 V-005 豁免；修订后 narrative 中 "Bullish/Bearish ratio = 7:3 ≈ 70/30" 与修正口径一致，无需 narrative 改文。dry-run 证据：`adjust_formula_dryrun.txt`、`adjust_unit_inputs_dryrun.txt`；apply 证据：`adjust_formula_apply.txt`、`adjust_unit_inputs_apply.txt`；角色输出审计 `record_lists_real_run.txt`（audit_ok: True）。

### 3.3 最终报告 / 语言 / 审核（78/78 检查通过）

- 产物：
  - `report/AMZN_default_en-US_20261219_120121_3daf43.md`（sha256 `5e32a1cf694c54ac0702f0cbc4ccf7dbaf37b77b4abbe6eeb11bb55fd983061a`，19325 B；sha 由 `validation._sha256` 对规范化 LF 文本计算，Windows CRLF 原始字节哈希为 `73c3814b…`）；
  - `report/AMZN_default_en-US_20261219_120121_3daf43.html`（24340 B，`<html lang="en-US">`）；
  - `report/draft_AMZN_default_en-US.md`（17505 B）、`report/attempts/001/{draft.md,review.json,final.md,AMZN_default_en-US_20261219_120121_3daf43.html}`、`report/review_history.json`、`report/adjustment_log.md`。
- 文件名/HTML lang canonical：全部 `_en-US_`，无 `_en_US_`；`effective_config.yaml` 的 `fields.output.lang = {value: en-US, source: cli}`，无 `en_US`/`zh_CN` 变体。
- 报告正文英文：35 个标题全部英文，章节 `1`–`7` + `Appendix: Report Revision Log` 齐全；**正文 CJK=0**、latin=10341；`validate_report(final, required_sections=1..7, evidence_ids)` **0 errors**；禁用交易建议/收益承诺检查通过。
- 披露项：`Disclaimer`（`not constitute investment advice`）、`Analysis Tendency`、情景参考措辞（`scenario`）齐全；无中文披露；无禁止交易词。
- 修订附录：`adjustment_log.count=6`（3 项 PM literal replacements + 3 项 sentiment manual adjustments），`full_sha256` 与 final md sha 一致，`body_sha256=7ddff8…` 与 patch 后正文一致。附录中 3 行 System sentiment 修订的 reason 为测试修正文件人工输入的中文（84 个 CJK 字符），报告标题/正文/披露全部英文；属测试数据，不是平台语言漂移。
- PM 审核：`attempt=1`，`review_id=rr-0001`，`verdict=approved`，`status=passed`；4 个 `low` / `text_only` citation issues（df 编号错引）；4 条 literal replacement 中 3 条 `applied`（i-0001..i-0003）、1 条 `already_satisfied`（i-0004，草稿该处原本已是 `df-0001`，0 处替换）；无 section patch；`validation.before/after=[]`、`suppressed=[]`、`suppressed_errors=[]`、`validation_only=false`、`manual_review=[]`、`warnings=[]`。
- 引用：manifest `items=29`；最终报告解析到 `28` 个引用 evidence ID（`citations_in_final=28`）；`ev-0029` 未引用（见观察 1）。
- `run.log`：142 行；23 条 WARNING/ERROR（22 WARNING + 1 ERROR；该 ERROR 是首次 run 在 sentiment dr-06 拒绝后按门禁停止下游的预期日志 `Upstream roles have rejected data refs...`，adjust+resume 后 exit=0、run complete）；语言漂移 warning 0 条（包括 report draft drift），无 raw i18n key 泄漏；`report_generator` 的 `draft_report` 英文未触发误报。

### 3.4 证据记录列表最新在前 / 日期范围（真实 run）

真实 run 29 个证据中 11 个含顶层记录列表（ev-0005、ev-0006、ev-0007–ev-0013、ev-0025、ev-0027），全部通过：

| 证据 | 类型 / 日期键 | 原始 / 工具返回排序 | 范围 / coverage |
|---|---|---|---|
| ev-0005 | `global_news_raw` / `published_at`，20 行 | 最新 2026-12-19T10:10:02Z 起；`get_evidence`/`get_evidence_fields(limit=10)` 降序 | 工具 `records_date_range` 2026-12-18T18:21..2026-12-19T07:11；indexer coverage 2026-12-18T22:33..2026-12-19T07:11（来自记录列表） |
| ev-0006 | `insider_raw` / `Start Date`，150 行 | 最新 2026-12-01 起；`get_evidence_fields(limit=10)` 降序且 `records_row_selection=latest_by_date`；limit=5 范围 2026-11-20..2026-12-01 | indexer coverage `2025-05-21..2026-12-01 records=150`（无显式 params，来自 `Start Date` 列表）；`list_evidence` 显示 `range=2025-05-21T00:00:00..2026-12-01T00:00:00` |
| ev-0007–ev-0013 | `macro_raw` / `date`，各 12/40 行 | 最新日期在前；`get_evidence_fields` limit=10 降序并带 `records_date_range` | indexer coverage 推导自 `data` 列表（如 ev-0007 `2025-12-01..2026-11-01`、ev-0011 `2026-10-22..2026-12-18`）；list_evidence 展示 |
| ev-0025 | `market_raw_kline` / `date`，251 行 | 最新 2026-12-18 起（文件原顺序升序）；工具降序，limit=10 范围 2026-12-07..2026-12-18 | raw 内容 2025-12-19..2026-12-18；indexer coverage 2025-12-19..2026-12-19（显式请求窗口 params 优先；观察 3 / V-016 类） |
| ev-0027 | `news_raw` / `published_at`，20 行 | 最新 2026-12-19T10:17:01Z 起；工具降序，limit=10 范围 2026-12-18T18:59..2026-12-19T02:00 | raw 文章实际 2026-12-18..2026-12-19；indexer coverage 2026-12-12..2026-12-19（显式请求窗口 params 优先，V-016 已知延后项） |

- 所有工具调用前后 raw 证据文件字节完全一致（`raw_evidence_bytes unchanged=True`，29 文件）；`get_evidence` 返回排序结果与 `sort_payload_record_lists` 一致；`get_evidence_fields` 多字段/单条/批量均保留各自 `records_date_range_by_field`（ev-0005/0006/0027 等）。
- `indexer` coverage 与契约一致：显式日期（payload/params）优先，缺省时由顶层记录列表推导（ev-0006 Start Date、ev-0005/0007–0013 等）；`list_evidence` 展示对应 range。

### 3.5 报告最新/覆盖断言 vs 证据（真实数据核对）

| 报告断言（Data Coverage） | 实际证据 | 结论 |
|---|---|---|
| Financial statements through Q3 2026（ev-0001–0004） | ev-0001/0002/0003 CSV 最新列为 `2026-09-30`；ev-0004 当前指标（P/E 21.37、市值 2.858T） | 一致 |
| insider transactions through 2026（ev-0006） | ev-0006 `Start Date` 最新 `2026-12-01`（150 行，范围 2025-05-21..2026-12-01） | 一致 |
| technical indicators and price through 2026-12-18（ev-0014–0026） | ev-0014–0024 非空值最新 `2026-12-18`（`2026-12-19` 为 null）；ev-0025 最新 `2026-12-18`；ev-0026 `latest_date=2026-12-18` | 一致 |
| news and social sentiment 2026-12-18 to 2026-12-19（ev-0027, ev-0028） | ev-0027 20 篇文章实际日期 2026-12-18..2026-12-19；ev-0028 StockTwits 30 条（7 bullish/3 bearish/20 unlabeled）无日期字段 | 一致（sentiment 范围按采集日） |
| macro data through 2026-12-18（ev-0010, ev-0011, ev-0013） | ev-0011 最新 `2026-12-18`；ev-0010 `2026-12-17`；ev-0013 `2026-12-11`（宏观数据集最新到 12-18） | 一致 |
| “Reddit sentiment not available” | 最终 manifest 有 ev-0029（resume 补齐，2026-12-19T12:19:06Z），2 条 Reddit posts；报告未引用 | **观察 1（不一致，见 §5）** |

### 3.6 非阻断观察（交主 session 判断，未写 bug YAML）

1. **resume 补齐的 ev-0029 与报告覆盖声明不一致**：首次 run 在 12:03 左右 Reddit provider 返回空（`run.log` warning 跳过，manifest 无该类型）；resume 于 12:19:06 重新拉取缺失类型得到 `ev-0029`（2 posts，r/wallstreetbets/r/stocks/r/investing）。4 个分析师在首次 run 已完成并缓存（12:05–12:14），resume 复用缓存未读取 ev-0029；后续 report_generator/PM review 虽在 ev-0029 落盘后运行，最终报告 Data Coverage 仍写 "Reddit sentiment not available"、`ev-0029` 未被引用（29 条证据引用 28 条）。这是 resume 证据补齐/缓存时序导致的覆盖声明不一致，非 followup5/6 回归、非校验门禁失败；是否立 v1.x issue（或在 resume 时对受影响缓存失效/禁止补齐）请主 session 判断。
2. **`report_generator.json` 的 `narrative` 为硬编码中文**：en-US run 的 `outputs/report_generator.json.narrative` 为 `报告草稿已生成，等待 PM 审核: runs/.../draft_AMZN_default_en-US.md`（11 个 CJK 字符）；这是既有短摘要，不进入最终报告；V-012 检查按设计只读 `fields.draft_report`，Phase A 已验证短 narrative 不误报。属既有内部输出 i18n 债务，非本轮 followup5/6 回归；最终报告正文不受影响。
3. **coverage 请求窗口 vs 内容范围**：ev-0027 indexer coverage `2026-12-12..2026-12-19`（请求窗口） vs 文章实际 `2026-12-18..2026-12-19` 属 release notes 已记录延后的 V-016；ev-0025 coverage 结束 `2026-12-19` 为请求窗口（周六无交易）vs 实际最后交易日 `2026-12-18`，同类显式日期优先行为。
4. **附录 3 行中文 reason**：测试修正文件的 `reason` 为中文，平台修订附录原样展示（84 CJK）；报告正文 0 CJK；非语言漂移缺陷，正式操作建议按目标语言填写 reason。

## 4. 结论与交接

- **阶段 A：通过**（65/65 独立检查、parity 720/720、14/14 py_compile、307 passed 定向 pytest / 39 passed 专项）；0 程序 bug。
- **阶段 B：通过（run-level passed）**：AMZN `en-US` 新 run `20261219_120121_3daf43` 经 3 项证据无歧义 `adjust --file` 修订（无 `allow_unverified`/无豁免）后 resume exit=0；最终报告英文、1–7 章 + 附录、披露齐全、文件名/HTML lang canonical、`effective_config` canonical `en-US`；PM attempt 1 approved/passed、`validate_report` 0 errors；真实 run 11 个记录列表读取最新在前、日期键 `Start Date`/`published_at`/`date`/`records_date_range` 正确、raw 字节不变、coverage 契约通过；78/78 审计检查通过。
- **0 程序 bug / 0 open bug**；2 项非阻断观察（ev-0029 resume 时序覆盖声明、`report_generator.json` 短摘要硬编码中文）+ 2 项已知/测试数据说明（V-016 请求窗口、附录测试中文 reason）已记录并交主 session 判断是否另行处理。
- 未 commit / push / tag；未改 `.env`、源码、模板、i18n、既有 runs；未设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；未手改 `runs/20261219_120121_3daf43` 产物（仅按规则 `adjust --file` 与 `run --resume`）。
- 证据文件：`tests/manual/round-10/{analyze_phase_b.py,analyze_phase_b.txt,record_lists_real_run.txt,details_scan.txt,final_artifact_scan.txt,phase_a_verify.txt,i18n_parity.txt,py_compile.txt,pytest_targeted.txt,pytest_followup56.txt,AMZN_en-US.stdout.log,AMZN_en-US_resume1.stdout.log,adjust_*.txt,adjust_*.json}`。
