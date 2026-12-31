# v1.0 Round 07 测试报告：run.log warning/日志文案 i18n 复查（followup2）

> 状态：完成（2026-12-18）。代码 session（`ses_d7917ccdeffeC8YGKmAP47MOAS`）
> 在基线 `2302cf3 feat(i18n): localize user-visible CLI, log, and error messages` 上完成
> 9 文件改动（未 commit/push/tag）：把 Round 06 新 ORCL run.log 暴露的用户可见
> WARNING/ERROR 文案迁移到 i18n。测试侧独立验证 V1–V5 全部通过，0 程序缺陷、0 open bug。
> 不需要重跑完整 LLM ORCL run（离线验证未发现必须实测的问题）。

## 1. 目标与范围

- V1 diff 审阅：确认只替换用户可见文案来源，不改机器契约/逻辑/门禁/格式。
- V2 i18n 一致性：双 catalog 709 叶子 key 对齐、669→709 只增不改。
- V3 回归：py_compile + pytest 定向套件。
- V4 双语离线抽查：原 run.log 暴露文案走真实代码路径渲染 zh-CN / en-US + CLI。
- V5 Round 06 不回退：豁免行展示、产物未变。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-18 |
| 测试 session | 本 session（build，`WorkBuddyBridge/hy4flash-free`） |
| 代码 session | `ses_d7917ccdeffeC8YGKmAP47MOAS` |
| 主 session（汇报目标） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 基线 | `2302cf3`（HEAD，即工作区 parent） |
| Python / OS | 3.12.9（`.venv`）/ Windows |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（`.env` 未改） |

## 3. 改动文件核对（恰 9 文件，未 commit/push/tag）

`git status --short` 与 `git diff --stat 2302cf3` 均只列出下列 9 个文件，
无 staged 改动、无新 commit（HEAD 仍为 `2302cf3`）：

| 文件 | 迁移内容 |
|---|---|
| `docs/i18n-output-audit.zh-CN.md` | §8 复查结论/迁移清单/验证/行为语义确认 |
| `i18n/zh-CN.yaml`、`i18n/en-US.yaml` | 各新增 40 叶子 key（669→709） |
| `tradingagents/evidence/data_refs.py` | rejected `reason`/`suggestion` 与 warnings 文案 |
| `tradingagents/providers/canonical.py` | `envelope_warnings` / `canonical_schema_errors` 文案 |
| `tradingagents/providers/stocktwits/social.py` | fetch failed 日志 |
| `tradingagents/report/langgraph_generator.py` | `[REPORTER][TOOL]` 截断日志 |
| `tradingagents/roles/langchain_base.py` | 工具输出截断日志 |
| `tradingagents/roles/project_manager.py` | review 格式修复 / attempt 日志 |

## 4. V1 diff 审阅（PASS）

- `git diff 2302cf3` 9 文件逐段审阅（导出到 `tests/manual/round-07/diff_*.txt`）：
  - **机器契约不变**：`failure_kind` 字符串（`value_scale_mismatch`、`value_not_found`、
    `unknown_evidence`、`value_scale_ambiguous`、`source_path_mismatch`、`basis_mismatch`、
    `derived_unverified`、`evidence_unavailable`）全部原样；`_build_rejection` 的 JSON 字段
    结构/类型、`closest_matches`、`suggestion_adjustment`、`report` 快照不变；校验分支、
    默认阻断、异常类型、退出码、返回 `[]` 语义均不变。
  - **仅文案来源替换**：硬编码英文 → `get_i18n().t(...)`，占位符用命名参数传递；
    en-US 文案与原硬编码英文逐字一致（见 V4 离线渲染），zh-CN 为对应中文。
  - `logger.warning("%s ...", arg, ...)` 参数化形式改为 `logger.warning(get_i18n().t(...))`
    单字符串，语义等价。
  - **审计契约串保持跳过**：`report/validation.py` 的 `literal replacement #N is missing
    non-empty new text` 等错误串未被改动（文件不在 diff 中），仍以英文写入并被测试按稳定
    token 断言；`docs/i18n-output-audit.zh-CN.md` §8.1 明确说明了该跳过理由，以及未在
    run.log 出现的 provider（reddit / alpha_vantage / akshare）按 §4 第三方适配器诊断日志
    跳过、本次仅 stocktwits 提升为可本地化。符合文档说明。

## 5. V2 i18n 一致性（PASS，证据 `tests/manual/round-07/i18n_audit.txt`）

- zh-CN / en-US 各 **709** 叶子 key，missing_in_en=0 / missing_in_zh=0。
- 非字符串叶子 0；zh/en 占位符不匹配 0；源码 `.t()` key 引用 291 个，unknown=0。
- **669→709 只增不改**：与基线 `2302cf3` 对比，zh/en 均 baseline=669、removed=0、
  value_changed=0（既有 key 值与新增前完全一致）。
- **调用点占位符覆盖**：6 个改动 .py 的 `get_i18n().t()` 调用，required ⊆ provided，
  缺口 0（含 `{value:g}` / `{quoted:g}` 等格式说明符，str.format 原生支持，语义同原 f-string）。

## 6. V3 回归（PASS）

- `py_compile` 6 个改动 Python 文件：exit 0（`data_refs.py` 中一处深缩进的
  `get_i18n().t` 经编译确认合法）。
- pytest 定向套件（与代码 session 口径一致）：
  `tests/evidence tests/run tests/validation tests/cli tests/report/test_adjustment_log.py
  tests/report/test_literal_replacements.py tests/roles tests/llm` → **254 passed in 19.25s**。
- `tests/` 本地断言调整确认仅用于验证、未入库：`git check-ignore` 显示
  `tests/evidence/test_data_refs.py`、`tests/run/test_adjustments.py` 被 `.gitignore:225`
  忽略，`git ls-files tests/` 返回 0 个跟踪文件。

## 7. V4 双语离线抽查（PASS，证据 `tests/manual/round-07/offline_spotcheck.txt`）

不联网、不跑 LLM，用真实代码路径渲染（data_refs `validate_data_refs`、canonical
`envelope_warnings`/`canonical_schema_errors`、stocktwits `fetch` 并 patch `urlopen`
抛 `HTTP Error 403: Forbidden`、日志模板直接渲染）+ CLI 子进程：

| 检查 | zh-CN | en-US |
|---|---|---|
| Missing translation key / raw key 泄漏 | 无 | 无 |
| `unknown_evidence` / `value_not_found` rejected + JSON 结构（`closest_matches`/`suggestion_adjustment`） | 正常 | 正常 |
| 10x scale suggestion（`{value:g}` 渲染 173 / 17.3） | 中文正确 | 与原英文逐字一致 |
| stocktwits fetch failed 日志 + 返回 `[]` | `StockTwits 获取 ORCL 失败：HTTP Error 403: Forbidden` | `StockTwits fetch failed for ORCL: HTTP Error 403: Forbidden` |
| canonical envelope/schema 告警 | 中文正确 | 与原英文逐字一致 |
| langchain_base / langgraph_generator / project_manager 日志模板 | 中文正确 | 与原 run.log 英文逐字一致 |
| zh-CN 无硬编码英文句子（机器 token 除外） | 通过 | — |
| `validation --help` 退出码/无 raw key | rc=0 | rc=0 |
| `validation --run-id missing --runs-dir <empty>` 退出码/无 raw key | rc=1 | rc=1 |

6 条 legacy 英文原文（`reported value/unit does not match the amount in the quote`、
`value was not found in the cited evidence`、10x suggestion、`tool output ... truncated
from ... to fit the model context window`、`StockTwits fetch failed for ORCL: ...`、
`financials_raw payload is missing period metadata:`）在 en-US 渲染中逐字保留。

## 8. V5 Round 06 不回退（PASS）

- 豁免行展示代码 `tradingagents/report/adjustment_log.py` 不在本次 9 文件 diff 中；
  `test_adjustment_log.py` 12 passed（含 254 套件内），原值只一次 +
  `未修改（保留原值）` / `Unchanged (original kept)` 行为未回退。
- 双 catalog 669→709 只新增 key（V2 已核对），未删改既有 key。
- Round 06 报告产物未触碰：
  - 旧 run `20261217_143746_6b34b4` 6 个基线文件 SHA 全匹配。
  - 新 run `20261218_025451_bd7d07` 最终报告 LF 归一化 sha `1bd1102b...` 与
    `report_review.json.adjustment_log.full_sha256` 一致（磁盘为 CRLF，口径差异已澄清）；
    `review attempt=2 / verdict=approved / validation.after=[]`。

## 9. 结论

- **Round 07 通过：V1–V5 全 PASS，0 程序缺陷、0 open bug、无需开 bug YAML。**
- 改动范围恰为任务书列出的 9 个文件，全部未 commit/push/tag；`.env` 未改；
  未手改任何 `runs/` 产物；`tests/` 本地断言调整未入库。
- 未重跑完整 LLM ORCL run：离线验证已覆盖原 run.log 暴露的全部目标文案路径，
  未发现必须实测的问题（避免无谓 API 消耗）。
- 证据：`tests/manual/round-07/`（diff_*.txt、i18n_audit.txt、pytest_targeted.txt、
  offline_spotcheck.txt）。
