# v1.0 Round 03 测试计划（发版候选回归）

> 状态：计划中。Round 02 关闭后开始；本轮回跑前两轮代表标的，不扩新范围。
> 标的为建议值，Round 02 结束后可调整。

## 1. 目标

- 确认 Round 01/02 修复过的问题没有回归。
- 确认默认阻断模式下 2 美股 + 2 A 股可以完成定稿。
- 确认英文报告、引用、披露、修订记录和 skills 稳定。
- 作为 v1.0 发版前的最终测试门禁。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 待定 |
| OpenCode client / server | 开测时填写 |
| 测试 session ID / agent / 模型 | 开测时填写 |
| 实现 session ID / agent / 模型 | 开测时填写 |
| 分析运行模型（quick/deep） | 开测时从 effective_config / run.log 填写 |
| Python / OS / commit | 开测时填写 |
| 配置 | `config/default.yaml` / `config/default_cn.yaml` |
| report preset | `default` |
| 数据源 | yfinance + FRED（美股）/ AKShare（A 股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1` |
| 工作区状态 | 开测时必须 clean |

## 3. 测试矩阵

见 [`matrix.md`](matrix.md)。

| ID | Market | Ticker | Lang | 目的 |
|---|---|---|---|---|
| R03-US-01 | US | NVDA | en-US | Round 01 代表，回归 |
| R03-US-02 | US | JPM | en-US | Round 02 代表，回归 |
| R03-CN-01 | A-share | 600036 | zh-CN | Round 01 代表，回归 |
| R03-CN-02 | A-share | 600519 | zh-CN | Round 02 代表，回归 |

## 4. 测试规则

- 严格按矩阵执行，不更换标的、语言或 preset。
- 不做新功能扩展；只验证前两轮修复和核心流程。
- **严格串行**：一次只跑一个标的/run，不并行启动多个标的。
- **发现回归就暂停**：写 bug YAML，等待 `[PROGRAM_FIXED]`，retest 当前标的；关闭后才继续。
- 不使用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；不修改 `.env`。
- run 内数据/引用问题用 `validation`、`adjust`、`resume`。
- 程序/配置问题停止测试，写 bug YAML，并通过 `session-bridge` 发
  `[TEST_ISSUE]`。
- 连续 3 次连接超时暂停本轮，等待用户明确指令后再继续。
- `impact=analysis` 或数据不可用时停止，不循环 resume。

## 5. Bug 索引

| Bug | 标题 | 状态 | Run |
|---|---|---|---|
| - | - | - | - |

模板：[`../../BUG-TEMPLATE.yaml`](../../BUG-TEMPLATE.yaml)。

## 6. 验收标准

- [ ] 2 美股 + 2 A 股完成，或有明确失败/修正路径
- [ ] 至少 1 个 en-US 报告完成
- [ ] 前两轮修复的问题没有回归
- [ ] `matrix.md` 完整，run ID 和报告路径可追溯
- [ ] 环境记录完整
- [ ] 结论写入 `v1.0/README.md`，可被 release notes 引用

## 7. 启动

```bash
python skills/session-bridge/scripts/session_bridge.py send \
  --to <round-test-session-id> \
  --text-file docs/test-reports/v1.0/round-03/TEST_PLAN.md
```
