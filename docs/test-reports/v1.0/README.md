# v1.0 发版测试轮次

> 状态：Round 01 已完成（2026-12-15）：US-01/02/03 与 CN-01/02 均通过，HK-01 为
> 可选覆盖（`unsupported`）。CN-02 以 `--set models.deep.request_timeout=600` 完成
> retest。Round 02 已启动（2026-12-15），Round 03 已规划。正式开测时以各轮
> `TEST_PLAN.md` 和环境记录为准。

## 轮次索引

| Round | 目的 | 标的 | 状态 |
|---|---|---|---|
| [round-01](round-01/README.md) | 核心流程 + 英文报告 | NVDA、AAPL、TSLA；600036、002011；0700.HK（可选） | 已完成（5 passed / HK unsupported） |
| [round-02](round-02/README.md) | 扩大行业/板块覆盖 | JPM、JNJ；600519、300750；0700.HK（可选） | 进行中（2026-12-15 启动） |
| [round-03](round-03/README.md) | 发版候选回归 | NVDA、JPM；600036、600519 | 计划中 |

## 执行规则

- 严格串行：一次只跑一个标的/run，不并行启动多个标的；并行会触发 429 并互相影响。
- 发现 bug 就暂停：写 bug YAML，等待 `[PROGRAM_FIXED]`，resume/retest 当前标的；bug 关闭后才开始下一个标的。
- 模型侧数据错误只有在证据值明确且无歧义时才自动 adjust；同一字段连续 2 次修正仍失败，或必须使用 `--allow-unverified` 时，暂停并等待用户人工确认，不强行保存与证据冲突的值。
- 连续 3 次连接超时暂停本轮，等待用户指令。

## 最终验收

- [x] 至少 2 个美股 + 2 个 A 股在默认阻断模式下完成，或有明确、可执行的失败/修正路径（Round 01：US 3/3、A 股 2/2）
- [x] 至少 1 个 `--lang en-US` 报告完成，数值、单位、引用和披露项通过校验（Round 01：3 个）
- [ ] Round 03 回归通过，前两轮修复的问题没有重现
- [ ] 每轮环境记录完整（session、模型、OpenCode、Python/OS、commit、配置、数据源）
- [ ] 每轮 bug 状态为 fixed / wontfix / retest，且有结论
- [ ] 已知限制与 release notes 一致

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

模板：[`../BUG-TEMPLATE.yaml`](../BUG-TEMPLATE.yaml)。

## 已知限制

- `report_numeric_scale` / `narrative_amount_scale` 仍只识别中文 `亿元/亿`；英文 `billion/million` 需要人工抽查。
- 港股 Yahoo 数据缺口可能以 validation rejected 形式出现，而不是运行时提前停止；resume 闸门避免循环续跑。v1.0 将 HK 标记为 unsupported / 已知限制，运行时提前中止留到 v1.x。
- 连续 3 次连接超时暂停本轮，等待用户指令后再继续。
- 慢速 provider 下 `models.deep.request_timeout` 默认 300s 可能不足（Round 01 CN-02 需要 600s）；目前通过 CLI `--set` 覆盖，未修改默认配置。

## 发版引用

Release notes 引用本文件、Round 03 的 `README.md` 和 `matrix.md`，不复制完整日志。
原始 run、报告和 attempt 保留在 `runs/<run_id>/`。
