# v1.0 Round 04 测试计划（交叉语言专项）

> 状态：待启动（2026-12-17）。数据核查（`round-03/data-audit.md`）完成后安排。
> 本轮验证交叉语言输出：美股出中文报告、A 股出英文报告。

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

| ID | Market | Ticker | Lang | Preset | Config | 目的 |
|---|---|---|---|---|---|---|
| R04-XL-01 | US | NVDA | zh-CN | default | `config/default.yaml` | 美股出中文报告 |
| R04-XL-02 | A-share | 600036 | en-US | default | `config/default_cn.yaml` | A 股出英文报告 |

- 复用 Round 03 已通过的代表标的，不新增标的。
- 若 R04-XL-01 因数据/模型问题需 retest，可改用 JPM；若 R04-XL-02 需 retest，可改用 600519；更换标的须在本轮 README 记录原因。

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

- [ ] 2 个交叉语言 run 完成，或有明确失败/修正路径
- [ ] 至少 1 份美股中文报告完成并通过校验
- [ ] 至少 1 份 A 股英文报告完成并通过校验
- [ ] 矩阵完整，run ID 和报告路径可追溯
- [ ] 结论记录到 `round-04/README.md` 与 `v1.0/README.md`

## 7. 启动

```bash
.venv/Scripts/python.exe skills/session-bridge/scripts/session_bridge.py send \
  --to ses_d7e94a5c7ffeD3RDsnhTAOb4JJ \
  --text-file docs/test-reports/v1.0/round-04/TEST_PLAN.md
```
