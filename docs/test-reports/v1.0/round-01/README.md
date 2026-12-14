# v1.0 Round 01 测试计划

> 状态：**2026-12-14 暂停，等待用户指令后继续**。
> CN-01 `20261214_071722_ab2918` 已完成全部 7 个分析师，`report_generator`
> 第二次连接超时（2/3）；下次从 reporter 继续。CN-02 002011 尚未开始，
> US-03 TSLA 和 HK-01 为可选覆盖。

## 1. 目标

- 2 个美股 + 2 个 A 股真实 run 完成，或有明确、可执行的失败/修正路径。
- 至少 1 个 `--lang en-US` 报告完成，数值、单位、引用和披露项通过校验。
- 验证 skills、`adjust`/`resume`、进程锁和测试 handoff 流程。
- 形成可引用的发版测试报告和 bug 记录。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-14（计划） |
| OpenCode client | `opencode v2.4.2` |
| OpenCode server | `2.5.1`（`/api/info`） |
| 测试 session ID | `ses_d8cf2166effeIaSih4y9oEE2Lv` |
| 测试 agent | `build` |
| 测试 agent 模型 | `nvidia/nemotron-3-ultra-550b-a55b` |
| 分析运行模型（quick/deep） | `openai/nvidia/nemotron-3-ultra-550b-a55b`（以 effective_config / run.log 为准） |
| 实现 session ID | `ses_d9aa6bb86ffeB2jmd791hLvfEc` |
| 实现 agent | `build` |
| 实现模型 | `opencode/deepseek-v4.1-flash` |
| Python | `3.12.9`（`.venv`） |
| OS | Windows |
| 仓库 commit | `95830c0`（开测前以实际 HEAD 为准） |
| 工作区状态 | 开测前必须 clean，或明确记录待提交修复 |
| 配置 | `config/default.yaml`（美股）/ `config/default_cn.yaml`（A 股） |
| report preset | `default` |
| 数据源 | yfinance + FRED（美股）/ AKShare（A 股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1` |
| 备注 | 测试期间不要修改源码/配置；程序问题走 handoff |

## 3. 测试矩阵

见 [`matrix.md`](matrix.md)。默认标的：

- 美股：NVDA、AAPL（TSLA 为可选额外覆盖）
- A 股：600036、002011
- 港股数据可用性（可选）：0700.HK，预期 `stop_data_unavailable`，不 resume

## 4. 测试规则

- 严格按矩阵执行，不自行更换标的、语言或 preset。
- **严格串行**：一次只跑一个标的/run，不并行启动多个标的；并行会触发 429 并互相影响。
- **发现 bug 就暂停**：写 bug YAML，等待 `[PROGRAM_FIXED]`，resume/retest 当前标的；bug 关闭后才开始下一个标的。
- 不使用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；不修改 `.env`。
- run 内数据/引用问题用 `validation`、`adjust`、`resume`。
- 程序/配置/模板问题停止测试，写 bug YAML，并通过 `session-bridge` 发
  `[TEST_ISSUE]`。
- 测试脚本放 `tests/manual/round-01/` 或 `runs/<run_id>/test_scripts/`；
  不放在仓库根目录。
- 不手改 `outputs/`、`report/`、`raw/`。
- 连续 3 次连接超时就暂停本轮，等待用户明确指令后再继续；不要自动重试。
- `impact=analysis` 或数据不可用时停止，不循环 resume。

## 5. Bug 索引

| Bug | 标题 | 状态 | Run |
|---|---|---|---|
| R01-BUG-001 | English report rejected for 'Analysis Bias' disclosure synonym | fixed | `20261214_054650_281017` |
| R01-BUG-002 | 600036 news refs flagged by threshold parser and fund-flow scale | retest | `20261214_071722_ab2918` |
| R01-BUG-003 | 002011 fundamentals refs use wrong period/column and 10x values | retest | `20261214_073727_2ae1c2` |
| R01-BUG-004 | 0700.HK data gaps surface as validation rejections | wontfix (known limitation) | `20261214_075003_506c9e` |
| R01-BUG-005 | Percentage data refs rejected when evidence stores decimal ratios | fixed | `20261214_063131_5d1bbc` |

模板：[`bugs/BUG-TEMPLATE.yaml`](bugs/BUG-TEMPLATE.yaml)。

## 6. 验收标准

- [ ] 2 美股 + 2 A 股均有明确结果
- [ ] 至少 1 个 en-US 报告完成
- [ ] 所有 bug 状态为 fixed / wontfix / retest，且有结论
- [ ] `matrix.md` 完整，run ID 和报告路径可追溯
- [ ] 测试环境记录完整
- [ ] 发版测试报告可被 release notes 引用

## 7. 启动消息模板

正式开测时通过 `session-bridge` 发送 [`TEST_PLAN.md`](TEST_PLAN.md)：

```bash
python skills/session-bridge/scripts/session_bridge.py send \
  --to <round-test-session-id> \
  --text-file docs/test-reports/v1.0/round-01/TEST_PLAN.md
```

发送前把 `TEST_PLAN.md` 里的 session、模型、commit 和工作区状态替换为实际值。
