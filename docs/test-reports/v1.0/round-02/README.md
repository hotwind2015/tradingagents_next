# v1.0 Round 02 测试计划

> 状态：计划中。Round 01 的 bug 关闭后开始；正式开测时替换为当轮实际的
> 测试/实现 session ID，并按 `matrix.md` 严格执行。标的为建议值，Round 01
> 结束后可调整。

## 1. 目标

- 扩大行业和板块覆盖：金融、医疗、消费、创业板/新能源。
- 验证不同报表结构、估值口径和 AKShare 数据覆盖。
- 继续验证英文报告、skills、handoff 和默认阻断模式。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 待定 |
| OpenCode client | 开测时填写 |
| OpenCode server | 开测时填写 |
| 测试 session ID | 开测时填写 |
| 测试 agent | `build` |
| 测试 agent 模型 | 待定（预计 `nvidia/nemotron-3-ultra-550b-a55b`） |
| 分析运行模型（quick/deep） | 开测时从 effective_config / run.log 填写 |
| 实现 session ID | 开测时填写 |
| 实现 agent | `build` |
| 实现模型 | `opencode/deepseek-v4.1-flash` |
| Python / OS | 开测时填写 |
| 仓库 commit | 开测时填写 |
| 工作区状态 | 开测时必须 clean，或明确记录待提交修复 |
| 配置 | `config/default.yaml`（美股）/ `config/default_cn.yaml`（A 股） |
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
