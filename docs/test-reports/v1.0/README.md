# v1.0 发版测试轮次

> 状态：Round 01 已完成（2026-12-15）：US-01/02/03 与 CN-01/02 均通过，HK-01 为
> 可选覆盖（`unsupported`）。CN-02 以 `--set models.deep.request_timeout=600` 完成
> retest。Round 02 已完成（2026-12-16）：JPM、JNJ、600519、300750 通过
> （600519/300750 为修复后新 run 复测通过），HK-01 `unsupported`，3 个 bug 全部 fixed。
> Round 03 已完成（2026-12-17）：发版候选回归，NVDA、JPM；600036、600519
> 四个标的全部通过，0 open bug（2 个 bug 均 fixed 并 retest 通过）；数据核查
> 结论见 [`round-03/data-audit.md`](round-03/data-audit.md)（2 份报告存在未修正
> 数据问题，已记录为 v1.x 校验盲区）。v1.0 发版前测试门禁通过。Round 04 交叉语言
> 专项已完成（2026-12-17）：R04-XL-01（NVDA / zh-CN）与 R04-XL-02
> （600036 / en-US）均通过，3 个 bug 全部 fixed，0 open。Round 05 V-005 逐项
> 人工确认豁免专项已完成（2026-12-18）：ORCL run 端到端 + 定向 pytest 均通过，
> 3 条人工确认豁免（r10/r17/dr51）在报告附录正确披露，0 open bug，既有校验
> 体系未被破坏。Round 06 发版前代码检查 + 重新跑 ORCL 已完成（2026-12-18）：31 文件
> i18n/豁免行改动 diff 审阅确认仅文案来源迁移；i18n 669/669 key 一致、CLI 8 例双语、
> py_compile 27 文件 + pytest 254 passed、豁免行展示 12 passed；新建 ORCL run
> `20261218_025451_bd7d07` 经用户确认的 3 项修正/豁免后端到端通过，attempt 2 approved，
> 豁免行新展示与产物一致性符合预期，旧 run `20261217_143746_6b34b4` 未修改，0 open bug。
> Round 07 run.log warning/日志文案 i18n 复查（followup2）已完成（2026-12-18）：基线
> `2302cf3` 上 9 文件 diff 审阅仅文案来源迁移、i18n 669→709 只增 key、py_compile + pytest
> 254 passed、双语离线日志/CLI 抽查 en-US 与原英文逐字一致且 zh-CN 无硬编码英文、Round 06
> 无回退，V1–V5 全 passed，0 open bug。Round 08 XOM（Exxon Mobil，美股能源）新标的端到端
> 真实测试已完成（2026-12-18）：run `20261218_041222_f59982` 经 22 项证据确定的 adjust
> 修订（无 allow_unverified）后端到端通过、报告定稿、校验门禁按设计工作；run.log 本地化
> 发现 1 处 langchain_base 格式修复框架句未本地化（followup2 覆盖遗漏，轻量 [TEST_ISSUE]
> 交接、非阻断）。0 程序 bug / 0 open bug。Round 08 followup3 复核（2026-12-18）：基线
> `e9f0038` 上代码 session 修复 R08-ISSUE-001（langchain_base 6 处日志框架迁 i18n，zh/en
> 各 709→715 key），本 session 独立验证 diff/i18n parity/py_compile+34 passed/双语渲染
> 全通过 → R08-ISSUE-001=fixed/verified；另发现 3 处 log_exception 框架前缀未迁移（异常
> 路径、真实 run 未触发、非阻断）记为 R08-FU3-OBS-001 轻量交接。Round 08 followup4 离线复核
> （2026-12-18）：基线 `d905c91` 上恰 13 文件改动（3 处 log_exception 框架 i18n + 9 模板数值
> 单位规则加固），本 session 独立验证 F1–F4 全通过（parity 718/718、9 模板×zh/en 渲染成功、
> py_compile+303 passed）→ R08-FU3-OBS-001=fixed/verified，0 观察项遗留 / 0 程序 bug。
> 未跑真实 LLM run（Round 09 另行）。正式开测时以各轮 `TEST_PLAN.md` 和环境记录为准。Round 09
> ORCL 提示词数值规则加固效果验证（2026-12-18）：run `20261218_084016_af7fa7` 在 analysts 阶段因
> Connection error（网络中断）[TEST_PAUSED]，非程序 bug；已落盘 3 分析师 + 29 证据、resume_allowed=true
> （adjust_then_resume）；首轮 10x 错误较 Round 06 未减少（sentiment 7 个 scale + 3 not_found，
> `$638B/$300B` 同类错误重现，部分 run/样本有限属警示性观察）；日志本地化无回退（8 条 0 英文句子）。
> 用户 2026-12-19 决定**放弃本次 Round 09 run**（不续跑、不标记通过）；Round 01–08 已通过，发版门禁不受影响；
> 该 run 保留在 `runs/` 供复盘，提示词数值规则仍由 `data_refs` 校验闸门拦截。Round 10 合并测试
> （followup5 语言注册表/报告草稿漂移 + followup6 记录列表排序/日期覆盖）已完成并通过
> （2026-12-19）：阶段 A 离线复核 65/65 独立检查、i18n parity 720/720、py_compile 14/14、定向
> pytest 307 passed（followup5/6 专项 39 passed）；阶段 B AMZN `en-US` 真实 run `20261219_120121_3daf43`
> 首次因 sentiment dr-06 无歧义证据缺陷被默认阻断（exit=1），按证据 `adjust --file` 3 项（无 allow_unverified/
> 无豁免）后 resume1 exit=0，报告定稿（英文正文 0 CJK、披露齐全、文件名/HTML lang canonical、PM attempt 1
> approved）；真实证据记录列表最新在前/日期范围/coverage 契约通过（`analyze_phase_b.py` 78/78）。0 程序 bug /
> 0 open bug；2 项非阻断观察（resume 补齐 ev-0029 未被缓存分析师引用；`report_generator.json.narrative` 硬编码
> 中文短摘要）+ V-016 已知延后项/测试 reason 中文说明已记录，交主 session 判断。Round 11 NVIDIA 模型
> 美股 `en-US` 回归（2026-12-23~24）13/13 passed，XOM 全新重跑定稿、V-064 引用幻觉未复发；BUG-R11-001/002/003
> 已修复；失败样本 `20261224_085903_cacfc4` 原样保留。Round 12 Qwen/混元/deepseek 模型 A 股 `zh-CN`
> 回归（2026-12-25~26）9 只全部通过（9/9），BUG-R12-001~004 已修复，独立审计发现 B-01/V-067、
> B-02/V-068、D-01/V-069（部分改进），修复提交 `4bc6c00`、`5f6c27d`、`5b81731`、`1421cc4`。2026-12-29
> §6.8.9 校验方向调整验收通过：BUG-DRD-001..012 全部 `fixed_verified`，四只全新真实 run（300308、600392、
> 002011、AAPL 英文）报告审计通过且 `rejected=0`；详见 [`data-refs-direction/README.md`](data-refs-direction/README.md)。
> Round 13（2026-12-29~30）10 只（5 旧 + 5 新；A 股 `zh-CN` 5 + 美股 `en-US` 5）默认阻断下全部通过
> （10/10 passed），BUG-R13-001..021 中 20 个 `fixed_verified`、BUG-R13-009 维持 `open`
> （observation，归 §6.9）；详见 [`round-13/README.md`](round-13/README.md)。

## 轮次索引

| Round | 目的 | 标的 | 状态 |
|---|---|---|---|
| [round-01](round-01/README.md) | 核心流程 + 英文报告 | NVDA、AAPL、TSLA；600036、002011；0700.HK（可选） | 已完成（5 passed / HK unsupported） |
| [round-02](round-02/README.md) | 扩大行业/板块覆盖 | JPM、JNJ；600519、300750；0700.HK（可选） | 已完成（4 passed / HK unsupported；600519/300750 retest passed） |
| [round-03](round-03/README.md) | 发版候选回归 | NVDA、JPM；600036、600519 | 已完成（4 passed / 0 open bug；2 fixed；数据核查见 [data-audit](round-03/data-audit.md)） |
| [round-04](round-04/README.md) | 交叉语言专项 | NVDA（zh-CN）；600036（en-US） | 已完成（2 passed / 0 open bug；3 fixed） |
| [round-05](round-05/README.md) | V-005 逐项人工确认豁免专项 | ORCL（zh-CN，`20261217_143746_6b34b4`） | 已完成（2 passed / 0 open bug；3 条豁免附录披露） |
| [round-06](round-06/README.md) | 发版前代码检查 + 重新跑 ORCL | 31 文件 diff + ORCL（zh-CN，`20261218_025451_bd7d07`） | 已完成（6 passed / 0 open bug；豁免行新展示 + 端到端复验） |
| [round-07](round-07/README.md) | run.log warning/日志文案 i18n 复查 | 9 文件 diff（基线 `2302cf3`） | 已完成（V1–V5 全 passed / 0 open bug；双语离线抽查 + Round 06 不回退） |
| [round-08](round-08/README.md) | XOM 新标的端到端真实测试（美股能源） | XOM（zh-CN，`20261218_041222_f59982`） | 已完成（端到端 passed / 22 项证据修订 / 1 轻量 i18n 覆盖遗漏交接 / 0 open bug） |
| [round-09](round-09/README.md) | 提示词数值单位规则加固效果验证 | ORCL（zh-CN，`20261218_084016_af7fa7`） | abandoned（网络中断 Connection error；3 分析师已完成，首轮 7 scale+3 not_found；0 程序 bug；用户 2026-12-19 决定放弃该 run，不续跑、不标记通过） |
| [round-10](round-10/README.md) | followup5 语言注册表/漂移 + followup6 记录列表排序/日期覆盖合并测试 | 阶段 A 离线复核 + AMZN（en-US，`20261219_120121_3daf43`） | 已完成（阶段 A 65/65；AMZN en-US run 经 3 项证据修订 + resume 通过、报告定稿、78/78 检查；0 open bug；2 项观察待主 session 判断） |
| [round-11](round-11/README.md) | NVIDIA 模型美股 `en-US` 回归（金额 10x 观察） | 13 只美股：AAPL、AMZN、DRI、FUTU、GS、INTC、JNJ、JPM、NVDA、ORCL、SPCX、TSLA、XOM | 已完成（13/13 passed；XOM 全新重跑 `20261224_114410_784e65` 定稿、V-064 引用幻觉未复发；BUG-R11-001/002/003 已修复；失败样本 `20261224_085903_cacfc4` 原样保留） |
| [round-12](round-12/README.md) | Qwen/混元/deepseek 模型 A 股 `zh-CN` 回归 | 9 只 A 股：600519、300750、600036、601138、300432、002959、301018、000973、000908 | 已完成（9/9 passed；BUG-R12-001~004 修复，审计发现 B-01/V-067、B-02/V-068、D-01/V-069 部分改进；修复提交 `4bc6c00`、`5f6c27d`、`5b81731`、`1421cc4`） |
| [data-refs-direction](data-refs-direction/README.md) | §6.8.9 校验方向调整（直接引用绑定证据、派生严格复算）分类矩阵 + 全新真实重跑与报告审计 | 300308、600392、002011（zh-CN）+ AAPL（en-US） | 已验收通过（2026-12-29）：BUG-DRD-001..012 全部 `fixed_verified`；44/44 反例、flow selftest 11/11、pytest 380 passed、i18n 754/754；四只新 run `rejected=0` 报告审计通过（`20261228_113750_b33b0a`、`20261228_151509_88f7b7`、`20261229_015408_dc45f9`、`20261228_131648_8365a3`）；非阻断观察项已记录 |
| [round-13](round-13/README.md) | Round 13 §6.8.9 校验方向 10 标的回归（5 旧 + 5 新） | 300432、600036、000973、JPM、XOM；000333、600276、KO、CAT、PFE（A 股 `zh-CN` 5 + 美股 `en-US` 5） | 已完成（2026-12-30）：10/10 passed；BUG-R13-001..021（20 `fixed_verified`，BUG-R13-009 `open` observation 归 §6.9）；累计 rejected 125 全部按 §6.0.1 分类处理，0 豁免、未用 `--allow-unverified`；修复提交见 `docs/release-notes/1.0.0.md` |

## 执行规则

- 严格串行：一次只跑一个标的/run，不并行启动多个标的；并行会触发 429 并互相影响。
- 发现 bug 就暂停：写 bug YAML，等待 `[PROGRAM_FIXED]`，resume/retest 当前标的；bug 关闭后才开始下一个标的。
- 模型侧数据错误只有在证据值明确且无歧义时才自动 adjust；同一字段连续 2 次修正仍失败，或必须使用 `--allow-unverified` 时，暂停并等待用户人工确认，不强行保存与证据冲突的值。
- 连续 3 次连接超时暂停本轮，等待用户指令。

## 最终验收

- [x] 至少 2 个美股 + 2 个 A 股在默认阻断模式下完成，或有明确、可执行的失败/修正路径（Round 01：US 3/3、A 股 2/2）
- [x] 至少 1 个 `--lang en-US` 报告完成，数值、单位、引用和披露项通过校验（Round 01：3 个）
- [x] Round 03 回归通过，前两轮修复的问题没有重现（4/4 标的通过，R01/R02 修复点无回归）
- [x] Round 04 交叉语言专项通过：`--lang zh-CN` 美股报告（NVDA）与 `--lang en-US`
  A 股报告（600036）均完成，正文/披露/引用/单位按目标语言输出，默认阻断下 finalize
  通过（2/2 passed，3 bug fixed / 0 open）
- [x] Round 05 V-005 逐项人工确认豁免专项通过：ORCL run 端到端 + 定向 pytest（120 passed）
  均通过，3 条人工确认豁免（r10/r17/dr51）在报告附录正确披露，既有校验体系与默认
  阻断未被破坏（2/2 passed / 0 open bug）
- [x] Round 06 发版前代码检查 + 重新跑 ORCL 通过：31 文件 diff 审阅仅文案来源迁移、i18n
  669/669 key 一致、CLI 8 例双语、py_compile 27 文件 + pytest 254 passed、豁免行展示
  12 passed；新建 ORCL run `20261218_025451_bd7d07` 经用户确认修正后端到端通过，attempt 2
  approved，豁免行新展示与 full/body_sha256 一致性符合预期，旧 run 未修改（6/6 passed /
  0 open bug）
- [x] Round 07 run.log warning/日志文案 i18n 复查通过：基线 `2302cf3` 上 9 文件 diff 仅
  文案来源迁移、机器契约/逻辑/门禁/格式不变；i18n 669→709 只增 key；py_compile + pytest
  254 passed；双语离线日志/CLI 抽查 en-US 与原英文逐字一致、zh-CN 无硬编码英文、无 raw
  key、退出码一致；Round 06 豁免行/产物无回退（V1–V5 全 passed / 0 open bug）
- [x] Round 08 XOM 新标的端到端真实测试通过：`20261218_041222_f59982` 经 22 项证据确定
  修订（3 10x + 8 派生 + research_manager 10 抄录 + 1 narrative，无 allow_unverified）后
  端到端成功、报告定稿；默认阻断/PM section_patch 覆盖 high/analysis issue 按设计放行；
  final.md sha=full_sha256、adjustment_log.count=22 一致；run.log 28 条 27 条本地化、
  1 处 langchain_base 格式修复框架句英文未本地化（轻量 TEST_ISSUE 交接、非阻断）
- [x] 每轮环境记录完整（session、模型、OpenCode、Python/OS、commit、配置、数据源）
- [x] 每轮 bug 状态为 fixed / wontfix / retest，且有结论（Round 01/02/03/04/05/06/07/08/11/12 均 0 open）
- [x] Round 11 NVIDIA 模型美股 `en-US` 回归 13/13 passed（XOM 全新重跑定稿、BUG-R11-001/002/003 已修复）
- [x] Round 12 Qwen/混元/deepseek 模型 A 股 `zh-CN` 回归 9/9 passed（BUG-R12-001~004 已修复）
- [x] §6.8.9 校验方向调整验收通过（2026-12-29）：BUG-DRD-001..012 全部 `fixed_verified`；44/44 反例矩阵、flow selftest 11/11、pytest 380 passed、i18n 754/754；四只全新真实 run（300308、600392、002011、AAPL 英文）报告审计通过且 `rejected=0`
- [x] Round 13 §6.8.9 校验方向回归 10/10 passed（2026-12-30）：5 A 股 `zh-CN` + 5 美股 `en-US`（5 旧 + 5 新），默认阻断、0 豁免、未用 `--allow-unverified`；BUG-R13-001..021 中 20 个 `fixed_verified`、BUG-R13-009 `open` observation（归 §6.9）
- [x] 已知限制与 release notes 一致

## Bug 汇总

| Bug | Round | 标题 | 状态 |
|---|---|---|---|
| R01-BUG-001 | 01 | English report rejected for 'Analysis Bias' disclosure synonym | fixed |
| R01-BUG-002 | 01 | 600036 news refs flagged by threshold parser and fund-flow scale | fixed |
| R01-BUG-003 | 01 | 002011 fundamentals refs use wrong period/column and 10x values | fixed (retest passed) |
| R01-BUG-004 | 01 | 0700.HK data gaps surface as validation rejections | wontfix (known limitation) |
| R01-BUG-005 | 01 | Percentage data refs rejected when evidence stores decimal ratios | fixed |
| R01-BUG-006 | 01 | Revision log shows superseded manual adjustments and wrong intermediate conversion | fixed |
| R01-BUG-007 | 01 | 002011 stop rule: 3 consecutive connection timeouts on research_manager judge | fixed (runtime timeout override) |
| R01-BUG-008 | 01 | TSLA yfinance fundamentals rate limited on first attempt | wontfix (data availability, proxy used) |
| R01-BUG-009 | 01 | PM review cache reused across drafts (stale review) | fixed |
| R01-BUG-010 | 01 | PM section patch silently replaced a whole section with one subsection | fixed |
| R01-BUG-011 | 01 | TSLA finalized with validation-only mode and recorded as passed | wontfix (process rule) |
| R02-BUG-001 | 02 | AKShare eastmoney throttling aborts evidence collection (market_verified_snapshot) | fixed (retest passed) |
| R02-BUG-002 | 02 | narrative_amount_scale flat-index false positives; blind /10 correction corrupted 600519 report | fixed (retest passed) |
| R02-BUG-003 | 02 | fundamentals_analyst failed on non-numeric data_refs value (company name, range 376-410) | fixed (retest passed) |
| R03-BUG-001 | 03 | NVDA evidence aborted because Yahoo/yfinance proxy was not enabled | fixed (environment proxy, retest passed) |
| R03-BUG-002 | 03 | holder_concentration_method false-positived on 永续债前5大票面利率, blocking research_manager | fixed (retest passed) |
| R04-BUG-001 | 04 | en-US missing i18n keys providers.akshare.news.* -> raw-key evidence summaries | fixed |
| R04-BUG-002 | 04 | en-US finalize blocked: PM literal_replacements ASCII space vs draft U+202F -> stale_target; 10 impact=analysis 10x errors | fixed |
| R04-BUG-003 | 04 | en-US finalize still blocked: analysis_issues gate ignores _issue_addressed, 10 fully-fixed analysis issues still fail finalize | fixed |
| R08-ISSUE-001 | 08 | langchain_base output-format-repair log sentence not localized (followup2 same-pattern coverage gap, non-blocking) | fixed / verified (followup3, 2026-12-18) |
| R08-FU3-OBS-001 | 08 | 3 remaining log_exception frames hardcoded English (exception paths, not triggered in real run, non-blocking) | fixed / verified (followup4, 2026-12-18) |
| BUG-R11-001 | 11 | Deterministic NVIDIA Connection error at market_analyst LLM request #3 (AAPL en-US) | fixed |
| BUG-R11-002 | 11 | `assess_resume.py` stale `impact=analysis` gate blocks resume after user-approved draft correction invalidates PM review cache (V-047) | fixed |
| BUG-R11-003 | 11 | V-045 streaming config inert on `.invoke()` call paths; NVIDIA ~30s Connection error recurs at PM review (V-049) | fixed |
| BUG-R12-001 | 12 | `units.yaml` quantity whitelist lacks `辆/千辆/万辆/亿辆`, false `unsupported_unit` on valid vehicle-count data_refs | fixed |
| BUG-R12-002 | 12 | `_threshold_claims` misparses Chinese `成/成数` wording (`接近九成`): bound 9.0 instead of 90 -> false `value_not_found` | fixed |
| BUG-R12-003 | 12 | `profit_attribution` false-positives on numeric substrings and ratio refs | fixed |
| BUG-R12-004 | 12 | `source_path` resolution uses raw ascending record order while evidence tools return newest-first, causing false mismatch | fixed |
| BUG-DRD-001 | data-refs-direction | `_label_matches_basis` rejected non-net-profit labels under `basis=consolidated` (`basis_mismatch`) | fixed_verified |
| BUG-DRD-002 | data-refs-direction | `RECORD_DATE_KEYS` missing `报告日`; akshare financial CSV period misjudged `source_path_mismatch` | fixed_verified |
| BUG-DRD-003 | data-refs-direction | Direction-word opposite-sign check hurt magnitude metrics and unsigned counts/durations; ignored negative numbers in quote | fixed_verified |
| BUG-DRD-004 | data-refs-direction | Threshold claims (`超百家` etc.) parsed but not consumed on direct path -> `value_not_found` | fixed_verified |
| BUG-DRD-005 | data-refs-direction | `--suggest-corrections` emitted placeholder `adjustments` for non-unique derived rejections | fixed_verified |
| BUG-DRD-006 | data-refs-direction | `元/股` direct reference rejected (`r17`/`r_eps`/`r_bvps`) | fixed_verified |
| BUG-DRD-007 | data-refs-direction | `basis=attributable` falsely rejects per-share and deducted-profit labels without explicit 归母 marker | fixed_verified |
| BUG-DRD-008 | data-refs-direction | Derived validation rejects equivalent quarter/date periods and mixed source-category basis labels | fixed_verified |
| BUG-DRD-009 | data-refs-direction | `source_path` date check false-rejects transaction records whose period matches 变动期间 | fixed_verified |
| BUG-DRD-010 | data-refs-direction | Cross-period derived formulas (YoY growth / cross-date sum) rejected `period_mismatch` unless output period is a text range | fixed_verified |
| BUG-DRD-011 | data-refs-direction | `低开/高开` direction words missing from negative/positive patterns; signed 涨跌幅 refs falsely rejected | fixed_verified |
| BUG-DRD-012 | data-refs-direction | Plain Chinese word 「计算」 in quote misroutes direct refs to derived path and rejects them | fixed_verified |
| BUG-R13-001 | 13 | `百分点` direct ref false rejection when evidence writes `个百分点` | fixed_verified |
| BUG-R13-002 | 13 | `adjust` cannot atomically fix a derived ref needing both `formula` and `value` (`fields` multi-field support) | fixed_verified |
| BUG-R13-003 | 13 | Negative `百分点` ref with metric `变动` rejected; sign inference not enabled | fixed_verified |
| BUG-R13-004 | 13 | Cumulative-quarter dates (`2026年第1-3季度`) unparsed, top-level record lists fall back to raw ascending order | fixed_verified |
| BUG-R13-005 | 13 | Currency-prefixed unit labels (`$ billion`, `$/share`) not normalized against evidence units | fixed_verified |
| BUG-R13-006 | 13 | Malformed decimal with a space (`15. 2%`) split into two numbers | fixed_verified |
| BUG-R13-007 | 13 | Template `name=value` input constants not supported by `parse_derived_spec` | fixed_verified |
| BUG-R13-008 | 13 | Evidence-internal derived marker (`（计算值）` / `计算方式`) misroutes direct ref to derived path | fixed_verified |
| BUG-R13-009 | 13 | `units.yaml` ratio dimension (`%`/`倍`/`x`/`ratio`) treated as dimensionless for derived refs; unit switch without value conversion not rejected | open (observation; roadmap §6.9) |
| BUG-R13-010 | 13 | Compound count/duration unit `report days` not registered and literal adjacency check rejects non-adjacent unit | fixed_verified |
| BUG-R13-011 | 13 | Derived `0 - amount` / sum with leading literal zero rejected as `dimension_mismatch` | fixed_verified |
| BUG-R13-012 | 13 | Derived ratios mixing consolidated/attributable inputs rejected as `basis_mismatch` | fixed_verified |
| BUG-R13-013 | 13 | Currency-prefixed amount with descriptive price noun (`$147 price target`) overwritten by `price` dimension | fixed_verified |
| BUG-R13-014 | 13 | Macro series refs with separate-header unit labels (`Index 1982-1984=100`) rejected as `value_not_found` | fixed_verified |
| BUG-R13-015 | 13 | Unregistered English count nouns separated by modifier words (`64 Straight Dividend Raises`) rejected | fixed_verified |
| BUG-R13-016 | 13 | Evidence `coverage.records` count rejected because validator only scans raw payload text | fixed_verified |
| BUG-R13-017 | 13 | English number word + hyphenated duration (`ten-year high`) rejected | fixed_verified |
| BUG-R13-018 | 13 | Full-width Roman numeral phase label (`Ⅱ期`) rejected as `value_not_found` | fixed_verified |
| BUG-R13-019 | 13 | `adjust --file` cannot clear `formula`/`inputs` (`fields` str()-ified, empty inputs error) | fixed_verified |
| BUG-R13-020 | 13 | English number word + count noun (`among six oil and fuel companies`) rejected | fixed_verified |
| BUG-R13-021 | 13 | Finalize literal-replacement leftover check evaluated per apply step instead of final report | fixed_verified |

模板：[`../BUG-TEMPLATE.yaml`](../BUG-TEMPLATE.yaml)。

## 已知限制

- `report_numeric_scale` 已支持单位归一（`元/万元/亿元/亿`、`billion/million CNY`）与同指标多日聚合 10x 检查；`narrative_amount_scale` 仍只识别中文 `亿元/亿`，英文 narrative 需人工抽查。
- 港股 Yahoo 数据缺口可能以 validation rejected 形式出现，而不是运行时提前停止；resume 闸门避免循环续跑。v1.0 将 HK 标记为 unsupported / 已知限制，运行时提前中止留到 v1.x。
- 连续 3 次连接超时暂停本轮，等待用户指令后再继续。
- 慢速 provider 默认 `models.deep.request_timeout` 为 600s，可用 `--set` 覆盖。
- `narrative_amount_scale` 为启发式 warning（非阻断、`requires_confirmation=true`）：大型财报数字池的扁平匹配已收紧 plain 容差，但随机金额仍可能巧合命中；不得据此自动改写数值。metric-aware 金额匹配因跨数据源字段/口径不统一暂不排期（候选方案见 `docs/analysis-roadmap.zh-CN.md` §6.6）。
- `data_refs.value` 合同要求单个数字；模型输出区间字符串（如 `376-410`）或文本（如公司全称）时角色会校验失败并中止，提示词与 output_repair 已显式约束，但原生区间 schema（`value_max`）未实现，留作候选。
- §6.8.9 校验方向调整后的已知非阻断观察项（详见 [`data-refs-direction/README.md`](data-refs-direction/README.md)）：英文报告模板免责声明硬编码中文（`templates/report/*/report_spec.yaml`）；`走低/走高` 等方向词及英文 `open lower/higher` 未纳入方向推断；`计算方式` 类派生标记易误判；300308 表格行 `元/股` 裸数字 `source_path`。这些项均不阻断校验，留待发版后按需处理。
- Round 13 遗留观察（不阻塞，详见 [`round-13/README.md`](round-13/README.md) §6.4）：单位字面归一缺口（`USD/share` 无货币符号语境、`USD per share`、`GW`↔`gigawatts`、`bpd`↔`barrels/day`、`percentage points` vs `%`、`cents per dollar`、`report days`、ratio 维度 BUG-R13-009）；派生区间期间月份粒度（`2026-08` vs 区间串）；`fields.` 路径前缀容错；英文近似词/方向词既有观察；提示词可加强（CSV 行索引、`formula` 引用 `inputs` ref_id、派生区间期间示例、PM 同 old 跨章节替换写法）；英文模板中文免责声明、Reddit 301、StockTwits/WorkBuddy 网络波动。

## 发版引用

Release notes 引用本文件、Round 03 的 `README.md` 和 `matrix.md`，不复制完整日志。
原始 run、报告和 attempt 保留在 `runs/<run_id>/`。
