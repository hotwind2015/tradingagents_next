# v1.0 Round 01 测试计划

> 状态：**已完成（2026-12-15）**。US-01/02/03 与 CN-01 通过；CN-02
> `20261214_073727_2ae1c2` 在连续 3 次 300s 连接超时后按止损暂停，用户批准后以
> `--set models.deep.request_timeout=600` 重试通过。HK-01 为可选覆盖（数据不可用，
> `unsupported`）。最低要求 2 美股 + 2 A 股已达成。

## 1. 目标

- 2 个美股 + 2 个 A 股真实 run 完成，或有明确、可执行的失败/修正路径。
- 至少 1 个 `--lang en-US` 报告完成，数值、单位、引用和披露项通过校验。
- 验证 skills、`adjust`/`resume`、进程锁和测试 handoff 流程。
- 形成可引用的发版测试报告和 bug 记录。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-14 ~ 2026-12-15 |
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
| 仓库 commit | `9a72e68` + Round-01 修复 `0a0a69d`（PM review 草稿绑定 / 破坏性章节补丁 / 字面替换 stale_target） |
| 工作区状态 | 开测时 clean；CN-02 retest 使用 `9a72e68` + 未提交的 `0a0a69d` 修复，结束后一并提交 |
| 配置 | `config/default.yaml`（美股）/ `config/default_cn.yaml`（A 股） |
| 运行参数 | CN-02 retest 使用 `--set models.deep.request_timeout=600`（默认 300s 对慢速 provider 不足） |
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
- run 内数据/引用问题用 `validation`、`adjust`、`resume`。模型侧错误（符号、
  单位、量级、期间、列）只有在证据值明确且无歧义时才自动修正；同一 ref
  连续 adjust 2 次仍无法通过校验，或必须用 `--allow-unverified` 才能保存时，
  停止自动修正，写暂停说明（run ID、role、ref_id、证据值/quote、已尝试的
  修正），通过 `session-bridge` 发 `[TEST_PAUSED]`，等待用户人工确认。
- 禁止用 `--allow-unverified` 保存与证据冲突的值；该开关只用于证据不可读/
  缺失且用户明确确认的场景。不确定时保留证据原值和原单位（例如
  `-48888.61 万元`），不要为了表述顺畅强行换算成亿元。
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
| R01-BUG-002 | 600036 news refs flagged by threshold parser and fund-flow scale | fixed | `20261214_071722_ab2918` |
| R01-BUG-003 | 002011 fundamentals refs use wrong period/column and 10x values | fixed (retest passed) | `20261214_073727_2ae1c2` |
| R01-BUG-004 | 0700.HK data gaps surface as validation rejections | wontfix (known limitation) | `20261214_075003_506c9e` |
| R01-BUG-005 | Percentage data refs rejected when evidence stores decimal ratios | fixed | `20261214_063131_5d1bbc` |
| R01-BUG-006 | Revision log shows superseded manual adjustments and wrong intermediate conversion | fixed | `20261214_071722_ab2918` |
| R01-BUG-007 | 002011 stop rule: 3 consecutive connection timeouts on research_manager judge | fixed (runtime timeout override) | `20261214_073727_2ae1c2` |
| R01-BUG-008 | TSLA yfinance fundamentals rate limited on first attempt | wontfix (data availability, proxy used) | `20261215_012743_f26cae` |
| R01-BUG-009 | PM review cache reused across drafts (stale review) | fixed | `20261215_013345_ba318f` |
| R01-BUG-010 | PM section patch silently replaced a whole section with one subsection | fixed | `20261215_013345_ba318f` |
| R01-BUG-011 | TSLA finalized with validation-only mode and recorded as passed | wontfix (process rule) | `20261215_013345_ba318f` |

模板：[`bugs/BUG-TEMPLATE.yaml`](bugs/BUG-TEMPLATE.yaml)。

## 6. 验收标准

- [x] 2 美股 + 2 A 股均有明确结果（US 3/3、A 股 2/2 通过）
- [x] 至少 1 个 en-US 报告完成（3 个 en-US 报告通过）
- [x] 所有 bug 状态为 fixed / wontfix / retest，且有结论（0 open / 8 fixed / 3 wontfix）
- [x] `matrix.md` 完整，run ID 和报告路径可追溯
- [x] 测试环境记录完整
- [x] 发版测试报告可被 release notes 引用

## 7. 启动消息模板

正式开测时通过 `session-bridge` 发送 [`TEST_PLAN.md`](TEST_PLAN.md)：

```bash
python skills/session-bridge/scripts/session_bridge.py send \
  --to <round-test-session-id> \
  --text-file docs/test-reports/v1.0/round-01/TEST_PLAN.md
```

发送前把 `TEST_PLAN.md` 里的 session、模型、commit 和工作区状态替换为实际值。

## 8. Round 01 结论（2026-12-15）

- 结果：US 3/3、A 股 2/2 在默认阻断模式下通过；HK-01 为可选覆盖，标记 `unsupported`。
- Bug：11 项全部有结论（8 fixed / 3 wontfix），无 open/retest 遗留。
- 关键修复：R01-BUG-005（百分比 data_refs 与小数比率等价）、R01-BUG-006（修订记录按净变更合并）、R01-BUG-009（PM review 与草稿摘要绑定）、R01-BUG-010（拒绝破坏性章节补丁）。
- 运行建议：慢速 provider 下 deep 请求默认 300s 可能不足；CN-02 使用 `--set models.deep.request_timeout=600` 完成，未修改 `config/default_cn.yaml` 默认值。
- 遗留文字瑕疵：CN-02 最终报告“报告撰写说明”出现字面占位符 `ev-XXXX`，被校验列为人工复核项（非阻断）；后续可在 Reporter 提示词中要求不要输出占位符示例。
