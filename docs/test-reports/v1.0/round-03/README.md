# v1.0 Round 03 测试计划（发版候选回归）

> 状态：已完成（2026-12-17）。4/4 标的通过（NVDA、JPM en-US；600036、600519
> zh-CN），0 open bug。本轮回跑前两轮代表标的，不扩新范围。

## 1. 目标

- 确认 Round 01/02 修复过的问题没有回归。
- 确认默认阻断模式下 2 美股 + 2 A 股可以完成定稿。
- 确认英文报告、引用、披露、修订记录和 skills 稳定。
- 作为 v1.0 发版前的最终测试门禁。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-17 |
| OpenCode client / server | 2.5.1 / 2.5.1 |
| 测试 session ID / agent / 模型 | `ses_d7e94a5c7ffeD3RDsnhTAOb4JJ` / `build` / `WorkBuddyBridge/hy4flash-free` |
| 实现 session ID / agent / 模型 | `ses_d81a1b762ffeNdb5lVCjGv44ws` / `build` / `WorkBuddyBridge/deepseek-v4.1-flash` |
| 分析运行模型（quick/deep） | `openai/nvidia/nemotron-3-ultra-550b-a55b`（以 effective_config / run.log 为准） |
| Python / OS | `3.12.9`（`.venv`）/ Windows |
| 配置 | `config/default.yaml` / `config/default_cn.yaml` |
| report preset | `default` |
| 数据源 | yfinance + FRED（美股）/ AKShare（A 股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1` |
| 运行参数 | 每个 run 加 `--set models.deep.request_timeout=600`（仅运行时覆盖，不改默认配置） |
| 工作区状态 | 开测时 clean，commit `e76e3e7` |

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
| BUG-R03-001 | NVDA 证据采集因 yfinance/Yahoo 代理未开而中止 | fixed（环境代理，retest 通过） | `20261217_004437_04814e` |
| BUG-R03-002 | holder_concentration_method 对「永续债前5大票面利率」误报，阻断 research_manager | fixed（程序修复，retest 通过） | `20261217_021702_4c3791` |

模板：[`../../BUG-TEMPLATE.yaml`](../../BUG-TEMPLATE.yaml)。

## 6. 验收标准

- [x] 2 美股 + 2 A 股完成，或有明确失败/修正路径（4/4 全部完成定稿）
- [x] 至少 1 个 en-US 报告完成（NVDA、JPM 两份）
- [x] 前两轮修复的问题没有回归（R01-BUG-001/005/009/010、R02-BUG-001 均通过）
- [x] `matrix.md` 完整，run ID 和报告路径可追溯
- [x] 环境记录完整
- [x] 结论写入 `v1.0/README.md`，可被 release notes 引用

## 8. 结论

Round 03 发版候选回归完成：NVDA、JPM（en-US）与 600036、600519（zh-CN）四个代表性
标的均在默认阻断模式（`TRADINGAGENTS_VALIDATION_BLOCKING=1`）下完成 7/7 分析师、
辩论、PM 审核与 finalize，产出可追溯的最终报告。0 个未关闭 bug；2 个 bug 均已
fixed 并 retest 通过（BUG-R03-001 环境代理、BUG-R03-002 校验规则误报）。
run 内数据/引用问题均按 `validation → adjust → resume` 规范处理，未手改
outputs/raw/report、未关闭阻断、未改 `.env`、未改配置/模板/源码（程序修复由实现
session 完成并经独立复核）。前两轮修复点无回归。可进入 v1.0 发版准备。

## 9. 数据核查

Round 03 最终报告逐项数据核查结论见 [`data-audit.md`](data-audit.md)：
4 个 run 流程均通过，但人工核查发现 600036 存在严重未修正数值/期间错误
（如归母 230.77 亿、PPI -2.5%、主力流出 117.5 亿等），600519 存在中等程度
未修正数据/口径问题；NVDA/JPM 仅有轻微覆盖或格式问题。JPM 的 2 条系统
literal replacements 核对正确。相关问题归因于报告正文非结构化数字审核、
期间/口径约束与单次修订复检的校验盲区，已记录为 v1.x 方向，不在本轮发版前
做新校验大改动。

## 7. 启动

```bash
python skills/session-bridge/scripts/session_bridge.py send \
  --to <round-test-session-id> \
  --text-file docs/test-reports/v1.0/round-03/TEST_PLAN.md
```
