# v1.0 Round 02 测试计划

> 状态：**已完成（2026-12-16）**。JPM、JNJ、600519、300750 均通过（600519/300750
> 为修复后新 run 复测通过）；HK-01 为可选覆盖（数据不可用，`unsupported`）。
> 期间发现并修复 3 个程序问题（R02-BUG-001/002/003），全部 fixed 并有复测证据。
> 600519 首次 run `20261215_072351_0f6c9f` 的报告因校验规则误报被错误 /10 修正而作废，
> 已在新 run 重跑。正式开测时按 `matrix.md` 严格执行。测试 session、模型、commit
> 已填入 §2 与 `TEST_PLAN.md`。

## 1. 目标

- 扩大行业和板块覆盖：金融、医疗、消费、创业板/新能源。
- 验证不同报表结构、估值口径和 AKShare 数据覆盖。
- 继续验证英文报告、skills、handoff 和默认阻断模式。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-15 起 |
| OpenCode client | `opencode v2.4.2` |
| OpenCode server | `2.5.1`（`/api/info`） |
| 测试 session ID | `ses_d87c15cdbffe5mgQ5KOHWit2jj` |
| 测试 agent | `build` |
| 测试 agent 模型 | `nvidia/nemotron-3-ultra-550b-a55b` |
| 分析运行模型（quick/deep） | `openai/nvidia/nemotron-3-ultra-550b-a55b`（以 effective_config / run.log 为准） |
| 实现 session ID | `ses_d9aa6bb86ffeB2jmd791hLvfEc` |
| 实现 agent | `build` |
| 实现模型 | `opencode/deepseek-v4.1-flash` |
| Python / OS | `3.12.9`（`.venv`）/ Windows |
| 仓库 commit | 开测 `69730e3`；BUG-001 修复 `3b610f2`；BUG-002/003 修复见 Round 02 收尾提交 |
| 工作区状态 | 开测时 clean（Round 01 修复已提交） |
| 配置 | `config/default.yaml`（美股）/ `config/default_cn.yaml`（A 股） |
| 运行参数 | 每个 run 加 `--set models.deep.request_timeout=600`（Round 01 慢速 provider 经验；仅运行时覆盖，不改默认配置） |
| report preset | `default` |
| 数据源 | yfinance + FRED（美股）/ AKShare（A 股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1` |

## 3. 测试矩阵

见 [`matrix.md`](matrix.md)。

| ID | Market | Ticker | Lang | 目的 |
|---|---|---|---|---|
| R02-US-01 | US | JPM | en-US | 金融/银行 |
| R02-US-02 | US | JNJ | en-US | 医疗健康 |
| R02-CN-01 | A-share | 600519 | zh-CN | 消费龙头 |
| R02-CN-02 | A-share | 300750 | zh-CN | 创业板/新能源 |
| R02-HK-01 | HK | 0700.HK | en-US | 数据不可用止损（可选） |

## 4. 测试规则

- 严格按矩阵执行，不自行更换标的、语言或 preset。
- **严格串行**：一次只跑一个标的/run，不并行启动多个标的；并行会触发 429 并互相影响。
- **发现 bug 就暂停**：写 bug YAML，等待 `[PROGRAM_FIXED]`，resume/retest 当前标的；bug 关闭后才开始下一个标的。
- 不使用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；不修改 `.env`。
- run 内数据/引用问题用 `validation`、`adjust`、`resume`。
- 程序/配置/模板问题停止测试，写 bug YAML，并通过 `session-bridge` 发
  `[TEST_ISSUE]`。
- 测试脚本放 `tests/manual/round-02/` 或 `runs/<run_id>/test_scripts/`；
  不放在仓库根目录。
- 不手改 `outputs/`、`report/`、`raw/`。
- 连续 3 次连接超时暂停本轮，等待用户明确指令后再继续；不要自动重试。
- `impact=analysis` 或数据不可用时停止，不循环 resume。

## 5. Bug 索引

| Bug | 标题 | 状态 | Run |
|---|---|---|---|
| R02-BUG-001 | AKShare 东财限流/断开导致证据采集中止（`market_verified_snapshot` 失败） | fixed (retest passed) | `20261216_032342_208508` |
| R02-BUG-002 | `narrative_amount_scale` 扁平数字池误报阻断 300750；盲信 /10 修正污染已通过的 600519 报告 | fixed (retest passed) | `20261216_032342_208508` / `20261215_072351_0f6c9f` |
| R02-BUG-003 | `fundamentals_analyst` 因 `data_refs.value` 非数值（公司名、区间 `376-410`）两次校验失败中止 | fixed (retest passed) | `20261216_055751_8163c0` |

模板：[`../../BUG-TEMPLATE.yaml`](../../BUG-TEMPLATE.yaml)。

## 6. 验收标准

- [x] JPM、JNJ、600519、300750 均有明确结果（4/4 通过；600519/300750 为复测通过）
- [x] 至少 1 个 en-US 报告完成（JPM、JNJ）
- [x] 所有 bug 状态为 fixed / wontfix / retest（3 fixed，0 open）
- [x] `matrix.md` 完整，run ID 和报告路径可追溯
- [x] 环境记录完整
- [x] Round 02 结论可被 `v1.0/README.md` 引用

## 7. 启动

正式开测时把 `TEST_PLAN.md` 填入实际 session/模型/commit，然后发送：

```bash
python skills/session-bridge/scripts/session_bridge.py send \
  --to <round-test-session-id> \
  --text-file docs/test-reports/v1.0/round-02/TEST_PLAN.md
```

## 8. Round 02 结论（2026-12-16）

- 结果：JPM、JNJ、600519、300750 共 4 个必测标的在默认阻断模式下通过；HK-01 为可选覆盖，标记 `unsupported`。
- 复测：
  - 600519 新 run `20261216_045935_3ac949` 通过（营收 1310 亿、归母净利 645 亿、存货 614 亿、OCF 840 亿、FCF 826 亿，已回查 `raw/` 核对）。
  - 300750 新 run `20261216_062720_02d04b` 通过（营收 4421.37 亿、归母净利 645.30 亿、OCF 616.25 亿、FCF 194.58 亿、存货 1448 亿、应收账款 1129 亿，已回查 `raw/` 核对）。
- Bug：3 项全部 fixed，无 open/retest 遗留。
- 关键修复：
  - R02-BUG-001：AKShare kline/spot 进程级缓存 + 限流/网络失败冷却（`tradingagents/providers/akshare/_cache.py`），复测单次 spot 下载、东财冷却 300s、快照来自缓存，无占位证据落盘。
  - R02-BUG-002：`data_refs.amount_in_number_index()` 增加基础单位 vs 裸数字匹配（1e-3）；新增 `amount_scale_probe()`（基础单位、裸数字 1e-6）；`narrative_amount_scale` 降为 warning 非阻断且 `requires_confirmation=true`，`validation --suggest-corrections` 只写入 `manual_review`；`research_manager` 提示词要求派生值必填 `formula/inputs`。
  - R02-BUG-003：5 个角色提示词与 output_repair 明确"`data_refs.value` 必须是单个数字；区间拆成下限/上限两条 ref；名称/日期/评级等放 narrative"；`_parse_number()` 报错改为可执行文本。
- 运行限制：测试模型为 `nvidia/nemotron-3-ultra-550b-a55b`，偶发约 340s 的网关超时，按 provider 侧问题处理（沿用 `--set models.deep.request_timeout=600`）；本轮未因超时增加程序修复。
- 规则演进结论：本轮确认"扁平数字池 + 固定容差"在财报规模下结构性误报，已改为"warning 提示 + 需人工确认"；metric-aware 金额匹配因跨数据源字段/口径不统一暂不排期，记录为候选方案（`docs/analysis-roadmap.zh-CN.md` §6.6），待 Round 03+ 样本分布后再决定是否在 v1.0 启用。
- 遗留改进项（非阻断）：
  - `data_refs` 的 `quote` 非逐字导致大量 `partial`（300750 共 80+ 条，rejected 0），可后续在提示词中约束 quote 写法；
  - 派生值只校验 `formula/inputs` 非空，未实际重算（例如 `SUM(HOLDER_1_SHARES to HOLDER_10_SHARES)` 只是占位描述）；
  - 模型侧输出区间/非数值引用仍可能失败，原生区间 schema 仅作为候选记录。
