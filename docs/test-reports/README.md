# 测试模式与发版测试报告

> 用于 v1.0 发版前的真实 run 测试。测试 session 和实现 session 通过
> `session-bridge` 交互；本目录保存可提交的测试结论、bug 记录和发版证据。
>
> 当前轮次：[`v1.0/README.md`](v1.0/README.md)（Round 01–08、10、11、12 均已通过；
> Round 09 因网络中断放弃；Round 11 13/13 美股 `en-US` 通过；Round 12 九只 A 股
> 9/9 通过；§6.8.9 校验方向调整验收见 [`v1.0/data-refs-direction/README.md`](v1.0/data-refs-direction/README.md)）

## 1. 目录约定

```text
docs/test-reports/
  README.md                      # 本文件：测试模式和通用规范
  BUG-TEMPLATE.yaml              # 共享 bug 模板
  v1.0/
    README.md                    # 三轮索引、最终验收、已知限制
    round-01/
      README.md
      matrix.md
      TEST_PLAN.md
      bugs/
      evidence/excerpts/
    round-02/
      README.md
      matrix.md
      TEST_PLAN.md
      bugs/
    round-03/
      README.md
      matrix.md
      TEST_PLAN.md
      bugs/
```

本地测试产物：

```text
runs/<run_id>/                   # 证据、报告、日志、attempt（本地保留）
.planning/archive/<round>-test-artifacts-<date>/  # 本轮一次性测试脚本/日志（tests/manual 已取消，不写入 tests/；旧内容归档于 .planning/archive/tests-pre-normalization-20261229/）
```

规则：

- 测试 agent 只允许写 `docs/test-reports/v1.0/<round>/` 和本轮一次性产物归档目录
  （如 `.planning/archive/<round>-test-artifacts-<date>/`），以及
  `runs/<run_id>/test_scripts/`。**不得写入 `tests/`**（`tests/manual/` 已取消，
  见 AGENTS.md §6.0）。
- 不允许在仓库根目录创建 `fix_*.py`、`test_*.py`、`*.json` 等临时文件。
- 不允许手改 `outputs/`、`report/`、`raw/`；数据修正统一走
  `tradingagents adjust` / `run --resume`。

## 2. 角色与权限

| 角色 | 可以做什么 | 不可以做什么 |
|---|---|---|
| 测试 session | 运行 CLI、skills、selftest；用 `adjust`/`resume` 修正 run 内数据；写本轮 test-reports 和一次性产物归档 | 修改 `tradingagents/`、`config/`、`templates/`、`plugins/`、`AGENTS.md` 等源码/配置；向 `tests/` 写手工脚本/日志 |
| 实现 session | 独立复核 bug 分类、修改代码/配置/模板、运行定向测试、回复 `[PROGRAM_FIXED]` | 直接手改 run 输出；绕过 `adjust`/`resume`；拿到 bug 未经复核就改 |
| 用户 | 决定是否重新分析、是否提交、是否接受已知限制 | - |

实现与测试使用独立对话/session（可由主 session 创建子 session 承担其中一侧）；
主对话保留决策、协调和用户沟通，避免开发与测试上下文相互污染。

判断标准（详见 AGENTS.md §6.0.1，**先分类、再处理**）：

- 先问「ref 语义是否真的对、有没有逐字 quote/证据支持」，再问「规则是否误判」；bug 报告里的 `expected`/建议方向不是权威。
- **模型输出错**（value/unit/quote/metric 与证据不符、派生计算错）→ run 内人工修订：`validation`、`adjust`/`adjust --file`、`resume`，并记录在案。
- **校验器误拒**（语义正确、有证据支持但被规则拒绝）且**人工修正不可行或会降低可信度** → 才停下来写 bug 报告（含分类字段）并发 `[TEST_ISSUE]`，由实现 session 独立复核后再改。
- 只能靠 `--allow-unverified` 绕过但有确定性证据支持的 → 不豁免，按上一条处理；`--allow-unverified` 仅用于确实无法由证据验证且用户显式确认的项。
- 不确定 → 发 `question` 级别报告，由主 session/实现 session 判断。

### 2.1 执行节奏

- **严格串行**：一次只跑一个标的/run，不并行启动多个标的；并行容易触发 429，且日志/缓存会互相干扰。
- **发现 bug 就暂停**：写 bug YAML，等待实现侧 `[PROGRAM_FIXED]`，然后 resume/retest 当前标的；bug 关闭后才开始下一个标的。
- **不要抢跑**：当前标的没有明确结果（passed / blocked / unsupported）前，不启动下一个标的。
- **超时**：连续 3 次连接超时暂停本轮，等待用户指令。

## 3. 测试环境记录

每轮开始前填写，并写入本轮 `README.md`：

| 字段 | 示例 |
|---|---|
| 测试日期 | 2026-12-14 |
| OpenCode client | `opencode --version` |
| OpenCode server | `opencode api get /api/info` 的 `version` |
| 测试 session ID | `ses_...` |
| 测试 agent | `build` |
| 测试 agent 模型 | `providerID/modelID` |
| 分析运行模型（quick/deep） | `providerID/modelID`（来自 effective_config / run.log） |
| 实现 session ID | `ses_...` |
| 实现模型 | `providerID/modelID` |
| Python | `python --version` |
| OS | Windows / macOS / Linux |
| 仓库 commit | `git rev-parse --short HEAD` |
| 工作区状态 | clean / 包含未提交修复 |
| 配置 | `config/default.yaml` / `config/default_cn.yaml` |
| report preset | `default` / `us-simple` / `us-professional` |
| 数据源 | yfinance + FRED（美股）/ AKShare（A 股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认阻断） |
| 备注 | API 限流、网络超时、已知数据缺口 |

## 4. 测试标的矩阵

默认 v1.0 发版矩阵：

| ID | Market | Ticker | Lang | Preset | Config | 目的 |
|---|---|---|---|---|---|---|
| US-01 | US | NVDA | en-US | default | `config/default.yaml` | 高波动半导体 + 英文报告 |
| US-02 | US | AAPL | en-US | default | `config/default.yaml` | 大盘稳定 + 英文报告 |
| US-03 | US | TSLA | en-US | default | `config/default.yaml` | 额外美股覆盖（可选） |
| CN-01 | A-share | 600036 | zh-CN | default | `config/default_cn.yaml` | 大盘金融 |
| CN-02 | A-share | 002011 | zh-CN | default | `config/default_cn.yaml` | 中盘工业 |
| HK-01 | HK | 0700.HK | en-US | default | `config/default.yaml` | 数据不可用止损（可选，预期不 resume） |

要求：

- 至少 2 个美股 + 2 个 A 股完整跑通，或有明确、可执行的失败/修正路径。
- 至少 1 个 `--lang en-US` 报告完成，数值、单位、引用和披露项通过校验。
- HK-01 只用于验证 `stop_data_unavailable` / `stop_empty_evidence`，不计入 2+2。

## 5. Bug 报告

每个需要程序修改的问题写一个 YAML 文件，模板见
`docs/test-reports/BUG-TEMPLATE.yaml`。

必填字段：

- `id`、`title`、`status`、`severity`
- `run_id`、`ticker`、`lang`、`preset`、`phase`
- `symptom`、`expected`
- `evidence.log`、`evidence.report`（本地路径）
- `suspected_area`、`impact`
- `owner`、`resolution`、`verification`

状态：`open` / `triaged` / `fixed` / `wontfix` / `retest`。

## 6. Handoff 协议

测试 session 发：

```text
[TEST_ISSUE]
handoff_id: ho-R01-001
bug_id: BUG-R01-001
run_id: ...
severity: fixable
log: runs/.../run.log
symptom: ...
expected: ...
```

实现 session 回：

```text
[PROGRAM_FIXED]
handoff_id: ho-R01-001
summary: ...
changed_files: ...
verification: ...
next: ...
```

测试 session 复跑后回：

```text
[TEST_PASSED]
handoff_id: ho-R01-001
run_id: ...
final_report: runs/.../report/...
```

规则：

- 一次消息处理一个主要问题；多个小问题可合并。
- 发送默认异步，不同时 `--wait`。
- 测试 agent 不要反复重试已知程序问题；发一次后等实现侧回复。
- 实现侧修复后更新 bug 的 `resolution` / `verification`。
- 实现侧可以运行 `session_bridge.py watch-bugs` 监控本轮 `bugs/`，新增 YAML 会自动转发；测试 agent 仍应写 bug YAML，必要时再手动发 `[TEST_ISSUE]`。
- 长轮次建议用 automation 每分钟执行一次 `watch-bugs --once --skip-existing`，避免单个长驻 shell 进程被工具超时终止。

## 7. 停止条件

测试 agent 遇到以下情况应停止并报告，而不是继续重试：

- 连续 3 次连接超时（可能是访问权限/限流）：暂停本轮，等待用户明确指令后再继续；不要自动重试。
- `stop_data_unavailable` / `stop_empty_evidence`：关键证据无法获取。
- `ask_user_reanalysis`：PM review 存在 `impact=analysis`，由用户决定是否重跑。
- 明确是程序/配置/模板问题，测试侧无法通过 `adjust`/`resume` 解决。
- `TRADINGAGENTS_VALIDATION_BLOCKING=0` 被意外启用；必须恢复默认阻断。

## 8. 轮次开始

1. 交换测试 session ID 和实现 session ID。
2. 创建 `docs/test-reports/v1.0/round-XX/`、`bugs/`、`evidence/excerpts/`。
3. 填写本轮 `README.md` 的环境记录。
4. 把测试标的、语言、preset、配置、权限边界和停止条件写入 `[TEST_PLAN]`。
5. 通过 `session-bridge` 发给测试 session。
6. 测试 session 按矩阵执行，填写 `matrix.md`。
7. 遇到程序问题写 bug 并 handoff；实现侧修复后回 `[PROGRAM_FIXED]`。
8. 轮次结束写总结，更新 bug 状态和发版证据。

## 9. 发版证据

本轮 `README.md` 作为发版测试报告主入口，包含：

- 测试环境记录；
- 标的矩阵和 run ID；
- bug 列表及状态；
- 已知限制/未修复项；
- 与 `docs/release-notes/` 的对应关系；
- 原始产物路径（`runs/...`，本地保留，不提交大文件）。

Release notes 只引用测试报告和关键结论，不复制完整日志。
