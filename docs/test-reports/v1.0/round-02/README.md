# v1.0 Round 02 测试计划

> 状态：**进行中（2026-12-15 启动）**。Round 01 已关闭（US 3/3、A 股 2/2 通过，
> HK-01 `unsupported`）；正式开测时按 `matrix.md` 严格执行。测试 session、
> 模型、commit 已填入 §2 与 `TEST_PLAN.md`。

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
| 仓库 commit | `69730e3` |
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
| - | - | - | - |

模板：[`../../BUG-TEMPLATE.yaml`](../../BUG-TEMPLATE.yaml)。

## 6. 验收标准

- [ ] JPM、JNJ、600519、300750 均有明确结果
- [ ] 至少 1 个 en-US 报告完成
- [ ] 所有 bug 状态为 fixed / wontfix / retest
- [ ] `matrix.md` 完整，run ID 和报告路径可追溯
- [ ] 环境记录完整
- [ ] Round 02 结论可被 `v1.0/README.md` 引用

## 7. 启动

正式开测时把 `TEST_PLAN.md` 填入实际 session/模型/commit，然后发送：

```bash
python skills/session-bridge/scripts/session_bridge.py send \
  --to <round-test-session-id> \
  --text-file docs/test-reports/v1.0/round-02/TEST_PLAN.md
```
