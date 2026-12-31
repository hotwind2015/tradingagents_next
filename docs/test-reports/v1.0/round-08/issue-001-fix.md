# R08-ISSUE-001 修复验证记录（followup3 复核）

> 验证日期：2026-12-18。验证 session：本 session（测试/复核）。结论：**fixed / verified**。
> 基线 HEAD `e9f0038 feat(i18n): localize remaining run-log warnings and validation messages`；工作区 4 文件未提交改动（未 commit / 未 push / 未 tag）。

## 1. 背景

Round 08（XOM）报告 `docs/test-reports/v1.0/round-08/README.md` §5/E4 发现 1 处轻量非阻断 i18n 缺口：`tradingagents/roles/langchain_base.py:229-233` 的输出格式修复 warning 框架 `MARKET_ANALYST[OUTPUT] final response failed validation; attempting one bounded format repair: …` 为硬编码英文（followup2 同句式覆盖遗漏，`project_manager.review_format_repair` 已迁移）。

主 session 先提交干净基线 `e9f0038`，代码 session 完成 followup3 修复。本记录独立验证该修复。

## 2. F1 diff 审阅（`git diff e9f0038`，证据 `tests/manual/followup3/diff_*.txt`）

4 文件、`88 insertions / 25 deletions`：

| 文件 | 变更 |
|---|---|
| `tradingagents/roles/langchain_base.py` | 6 处 logger 框架由硬编码英文改为 `get_i18n().t(...)`：`output_format_repair`（核心 warning）、`output_repair_validated`（ INFO）、`context_window_pruned` + `_no_tools`（2×WARNING）、`llm_request_failed` + `_no_tools`（2×ERROR） |
| `i18n/zh-CN.yaml` / `i18n/en-US.yaml` | 各新增 6 个 `roles.langchain_base.*` key |
| `docs/i18n-output-audit.zh-CN.md` | 新增 §9（followup3 记录与 triage） |

- **en-US 与原硬编码逐字一致**：`output_format_repair` = `{role_id}[OUTPUT] final response failed validation; attempting one bounded format repair: {error}`；`llm_request_failed` 保留 `:.1f`（`elapsed=12.3s`）。
- **结构 token 保留**：`[OUTPUT]` / `[LLM]` / `[TOOL]` 与 `role_id` 占位符未丢失。
- **契约不变**：未改异常类型、错误语义、退出码、校验逻辑、默认阻断、JSON schema/字段；`raise` 的 `ValueError` 类型与 `exc` 透传保持原样。新增 key 仅用于 `logger.*` 展示框架。

## 3. F2 i18n parity（证据 `tests/manual/followup3/i18n_parity.txt`）

| 检查 | 结果 |
|---|---|
| zh-CN / en-US 叶子 key 数 | **715 / 715**（followup2 709 → +6，与审计文档 §9.2 一致） |
| 单边 key | 0 |
| 非字符串叶子 | 0 |
| 占位符不一致 | 0（含 `{elapsed:.1f}` 双 catalog 一致） |
| raw key 泄漏 | 0 |
| `langchain_base.py` 源码 key 引用 | 11 个唯一 key，全部存在于双 catalog（缺失 0） |
| 6 个新 key 双 catalog 到位 | True |

## 4. F3 回归

- `py_compile tradingagents/roles/langchain_base.py`：**exit=0**。
- 定向 pytest（`test_langchain_log_i18n.py` + `test_context_budget.py` + `test_context_retry.py`）：**17 passed**。
- `tests/roles/` 全量：**34 passed**（证据 `tests/manual/followup3/pytest_targeted.txt`、`pytest_roles.txt`）。

## 5. F4 双语离线渲染（不联网/不跑 LLM，证据 `tests/manual/followup3/render_check.out`）

走真实 `set_i18n() / get_i18n().t()` 渲染路径：

| key | zh-CN | en-US |
|---|---|---|
| output_format_repair | `MARKET_ANALYST[OUTPUT] 最终响应校验失败；尝试一次有界格式修复：bad json` | `MARKET_ANALYST[OUTPUT] final response failed validation; attempting one bounded format repair: bad json`（与旧英文逐字一致 ✓） |
| output_repair_validated | `…[OUTPUT] 格式修复校验通过` | `…[OUTPUT] format repair validated` |
| context_window_pruned(_no_tools) | 中文框架，预算/次数占位符正确 | 原英文一致 |
| llm_request_failed(_no_tools) | `…[LLM] 第3次请求失败，耗时 12.3s` | `…request #3 failed after 12.3s`（`{elapsed:.1f}` 精度保留 ✓） |
| tool_output_truncated（既有迁移未回退） | `market_analyst 工具 get_evidence 输出从 4200 tokens 截断以适配模型上下文窗口` | 原英文一致 ✓ |

无 raw key / 未解析占位符。

## 6. 边界观察（轻量 [TEST_ISSUE] 交接，非阻断）

源码另有 3 处 `log_exception` 框架前缀仍为硬编码英文，性质与已迁移的 `llm_request_failed` 同类（用户可见 ERROR/WARNING 日志框架），且审计文档 §9.2 triage 未明确列出其去向：

| 行 | 文案 | 触发条件 |
|---|---|---|
| `langchain_base.py:250-257` | `{role}[OUTPUT] response remained invalid after the bounded format repair` | 格式修复后 `parse_output` 再次失败（异常路径） |
| `langchain_base.py:548-555` | `{role}[TOOL] failed {tool} after {elapsed:.1f}s`（level=WARNING） | 工具调用抛异常 |
| `langchain_base.py:734-741` | `{role}[LLM] output repair request failed after {elapsed:.1f}s` | 格式修复 LLM 请求失败 |

判断：均属异常/格式修复失败路径，Round 08 真实 run 未触发这些分支，`run.log` 本地化审计不受影响；可解读为 §4「内部契约异常消息」而保留。但因其为 `log_exception` 的**用户可见框架**（非契约异常消息本身），与本次已迁移的 `llm_request_failed` 同性质，triage 未明确覆盖 → 记录为 **[TEST_ISSUE] R08-FU3-OBS-001**（open，交主 session/代码 session 判断是否补 key 或确认为 §4 跳过）。**不影响 R08-ISSUE-001 的 fixed/verified 结论**，非阻断 v1.0。

## 7. 结论

- **R08-ISSUE-001 = fixed / verified**：输出格式修复 warning 框架已在 zh-CN 为中文、en-US 与原英文逐字一致；无 raw key；同族 5 类日志框架一并迁移；既有迁移未回退；F1–F4 全通过。
- 工作区改动未 commit / push / tag，HEAD 仍 `e9f0038`；未 bypass / 未改 .env / 未手改 runs/。
- 新增轻量观察 R08-FU3-OBS-001 已通过 session-bridge 交接，由主 session 决定处理。
