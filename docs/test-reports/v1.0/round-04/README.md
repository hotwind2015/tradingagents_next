# v1.0 Round 04 测试计划（交叉语言专项）

> 状态：已完成（2026-12-17）。数据核查（[`../round-03/data-audit.md`](../round-03/data-audit.md)）完成后启动。
> 本轮验证交叉语言输出：美股出中文报告、A 股出英文报告。
> R04-XL-01（NVDA / zh-CN）通过；R04-XL-02（600036 / en-US）在修复
> BUG-R04-001（i18n key）、BUG-R04-002（替换匹配 U+202F）、BUG-R04-003
> （finalize analysis_issues 门禁）后通过。2/2 passed，3 bugs fixed，0 open，
> 详见文末结论与 `matrix.md`。

## 1. 目标

- 验证 `--lang` 与市场/配置解耦时，报告正文、角色 narrative、披露项和引用格式按目标语言输出。
- 验证美股配置（`config/default.yaml`）在 `--lang zh-CN` 下可完成默认阻断模式的完整流程。
- 验证 A 股配置（`config/default_cn.yaml`）在 `--lang en-US` 下可完成默认阻断模式的完整流程。
- 观察英文报告中的中文残留、披露项语言、章节标题语言与数值单位表达。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-17 |
| OpenCode client / server | 2.5.1 / 2.5.1 |
| 测试 session ID / agent / 模型 | `ses_d7e94a5c7ffeD3RDsnhTAOb4JJ` / `build` / `WorkBuddyBridge/hy4flash-free` |
| 实现 session ID / agent / 模型 | `ses_d81a1b762ffeNdb5lVCjGv44ws` / `build` / `WorkBuddyBridge/deepseek-v4.1-flash` |
| 分析运行模型（quick/deep） | `openai/nvidia/nemotron-3-ultra-550b-a55b`（以 effective_config / run.log 为准） |
| Python / OS | `3.12.9`（`.venv`）/ Windows |
| 配置 | `config/default.yaml`（美股）/ `config/default_cn.yaml`（A 股） |
| report preset | `default` |
| 数据源 | yfinance + FRED（美股）/ AKShare（A 股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1` |
| 运行参数 | 每个 run 加 `--set models.deep.request_timeout=600`（仅运行时覆盖，不改默认配置） |
| 工作区状态 | 基于 `e76e3e7`；含 Round 03 收尾未提交改动（`adjustment_log.py`、`holder_concentration.py`、测试报告/文档） |

## 3. 测试矩阵

见 [`matrix.md`](matrix.md)。

| ID | Market | Ticker | Lang | Preset | Config | 目的 |
|---|---|---|---|---|---|---|
| R04-XL-01 | US | NVDA | zh-CN | default | `config/default.yaml` | 美股出中文报告 |
| R04-XL-02 | A-share | 600036 | en-US | default | `config/default_cn.yaml` | A 股出英文报告 |

- 复用 Round 03 已通过的代表标的，不新增标的。
- 若 R04-XL-01 需 retest，可改用 JPM；若 R04-XL-02 需 retest，可改用 600519；更换标的须在本轮 README 记录原因。

## 4. 测试规则

- 严格按矩阵执行，不更换语言或 preset；更换标的仅限上述备选并记录。
- **严格串行**：一次只跑一个标的/run，不并行启动多个标的。
- **发现回归就暂停**：写 bug YAML，等待 `[PROGRAM_FIXED]`，retest 当前标的；关闭后才继续。
- 不使用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；不修改 `.env`。
- run 内数据/引用问题用 `validation`、`adjust`、`resume`。
- 程序/配置问题停止测试，写 bug YAML，并通过 `session-bridge` 发 `[TEST_ISSUE]`。
- 连续 3 次连接超时暂停本轮，等待用户明确指令后再继续。
- `impact=analysis` 或数据不可用时停止，不循环 resume。
- 不修改已生成的 Round 03 run 产物。
- 不手改 `outputs/`、`report/`、`raw/`。

## 5. 核查重点（语言专项）

- 最终报告标题、章节标题、正文、免责声明、披露项是否为目标语言。
- 角色输出（`outputs/*.json` narrative）是否出现明显语言漂移，`run.output_language_drift` warning 是否合理。
- 引用 `[ev-XXXX]` 格式、数值/单位表达（亿元/billion 等）是否正确。
- 报告审核与最终校验是否通过；`report_review.json` 与 `adjustment_log.md` 是否完整。

## 6. 报告与验收

- 轮次目录：`docs/test-reports/v1.0/round-04/`
- 矩阵：`docs/test-reports/v1.0/round-04/matrix.md`
- bug 目录：`docs/test-reports/v1.0/round-04/bugs/`
- 写入白名单：`docs/test-reports/v1.0/round-04/`、`tests/manual/round-04/`、`runs/<run_id>/test_scripts/`

验收标准：

- [x] 2 个交叉语言 run 完成，或有明确失败/修正路径
- [x] 至少 1 份美股中文报告完成并通过校验
- [x] 至少 1 份 A 股英文报告完成并通过校验
- [x] 矩阵完整，run ID 和报告路径可追溯
- [x] 结论记录到 `round-04/README.md` 与 `v1.0/README.md`

## 7. 结论

### R04-XL-01 — 通过（NVDA / `config/default.yaml` / `--lang zh-CN`）

- run `20261217_054916_846941`，最终报告 `runs/.../report/NVDA_default_zh-CN_20261217_054916_846941.md`。
- 分析师阶段 sentiment 2 个派生计数 ref 缺 `formula`（XL-01 授权 adjust 补 formula，转 partial）。
- resume1 attempt 1 审核 approved，finalize validation passed。语言专项全部通过：
  报告 CJK 76%、7 个中文章节标题、中文披露项、情景已标注、`[ev-XXXX]` 引用合规、
  中文单位、角色 narrative 中文无漂移、0 rejected/0 blocking、57 引用。判为通过。

### R04-XL-02 — 通过（600036 / `config/default_cn.yaml` / `--lang en-US`）

- run `20261217_063804_150769`。证据 28 条。分析师阶段 8 ref 被拒 + 1 阻断规则，
  按授权 `adjust --file`（12 项）修正后 4 角色 rejected=0、resume gate=true。
- BUG-R04-001：en-US 缺 `providers.akshare.news.*` i18n key → raw key 摘要；程序会话已修复
  （补 news + fundamentals 段，en-US/zh-CN key parity 通过，28 provider 测试通过）。
  该修复无法追溯本 run 已采集证据，仅对新采集生效。
- BUG-R04-002（fixed）：resume1 9 角色全部跑通（0 rejected/0 blocking），但 finalize 失败。
  PM review attempt 1 正确检出 10 个 impact=analysis 10x 单位错误并给出 7 条正确的
  literal_replacements；但 draft 用 U+202F（窄不换行空格，53 处）分隔数字与单位，
  PM 的 `old` 用普通空格，7 条替换全部 stale_target，分析级问题未解决。
  依规则 `impact=analysis` → 停止、不 loop-resume、不手改产物，已发 `[TEST_ISSUE]`
  （handoff `ho-20261217-153313-BUG-R04-002`）。程序已修复替换匹配：现在归一
  U+202F/NBSP 与 Markdown 强调，并要求 PM review `old` 逐字复制草稿。独立复核：
  7/7 替换 applied，全部 10x 错误消除。
- BUG-R04-003（fixed）：用户选择「用现有审核重跑 finalize（不做 fresh LLM review）」。
  确定性模拟发现 `analysis_issues` 门禁未调用 `_issue_addressed`，即便 10 个问题都
  已由 applied 替换的 `fixes_issues` 解决仍阻断。程序已修复门禁（已覆盖的 analysis
  问题不再阻断，未覆盖的仍失败）。
- 最终通过：用缓存 review 重跑 finalize（attempt 2，status=passed，
  `validation.after=[]`，7 条 literal_replacements applied，0 section patches），
  resume exit=0。最终报告
  `runs/20261217_063804_150769/report/600036_default_en-US_20261217_063804_150769.md`
  （25198 bytes）。语言专项核查：正文 CJK 0.40%（45 个字符为 PM 修复保留的「亿元」
  注释与新闻段中文媒体专名）、7 个英文编号标题、英文免责声明与全部披露项、无中文
  披露残留、无 i18n raw-key 泄漏、97 个方括号引用（含合法多 ID 组）/40 条 manifest
  citations、英文单位（billion/CNY/million）、9 角色 0 rejected/0 blocking、无语言
  漂移 warning、角色 narrative CJK 0–3%。10 个 亿元→billion 10x 错误全部修正
  （230→23、263.04→26.304 等）。未使用 validation bypass、未修改 `.env`、未手改
  run 产物。

### 本轮汇总

- 交叉语言专项：2 / 2 passed（NVDA zh-CN、600036 en-US）。
- Bug：3 fixed / 0 open（BUG-R04-001 i18n key、BUG-R04-002 literal replacement
  Unicode/Markdown 归一、BUG-R04-003 finalize analysis 门禁）。
- 已知限制延续：英文报告的 `亿元→billion` 单位换算目前依赖 PM review 检出 +
  literal_replacements 修正，报告级 `report_numeric_scale` / `narrative_amount_scale`
  仍只识别中文 `亿元/亿`；本轮 10x 错误由 PM review 正确检出并修正。

## 8. 启动

```bash
.venv/Scripts/python.exe skills/session-bridge/scripts/session_bridge.py send \
  --to ses_d7e94a5c7ffeD3RDsnhTAOb4JJ \
  --text-file docs/test-reports/v1.0/round-04/TEST_PLAN.md
```
