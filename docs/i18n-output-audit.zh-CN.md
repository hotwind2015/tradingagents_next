# v1.0 发版前 i18n 输出一致性专项（代码侧）审计记录

> 实施会话：`ses_d7917ccdeffeC8YGKmAP47MOAS`
> 日期：2026-12-18
> 分支：`develop`（改动保留在工作区，未 commit）
> 对应验收项：`docs/release-checklist.zh-CN.md` §2.2

## 1. 目标与范围

用户反馈产品多语言输出不统一（典型例子：`tradingagents/run/adjustments.py` 的异常文案、`run.log` 中大量硬编码英文/中文）。本专项按 §2.2 把**用户可见文案**统一到 i18n key，**只改文案来源，不改程序逻辑**。

本次改动范围：

- `tradingagents/` 下 CLI 帮助/错误/状态、CLI 捕获并展示的异常、`run.log` 中用户可见的 `logger.info/warning/error`；
- `i18n/zh-CN.yaml`、`i18n/en-US.yaml` 双语音节同步；
- 用户追加的 `tradingagents/report/adjustment_log.py` 人工确认豁免行展示调整（见 §6）。

明确不在范围：`docs/release-checklist.zh-CN.md`、`docs/release-notes/*`、`README*`、`templates/`、`config/`、`plugins/`、`.env`、`.gitignore`、`runs/`。文档 session 负责的文档只同步了因文案改动必须修正的极少数行（见 §6）。

## 2. Triage 规则

依据 checklist §2.2「内部调试异常、第三方库日志不强制」与本任务授权：

| 档位 | 判定标准 | 处理 |
|------|----------|------|
| 必做 | CLI 帮助/参数/状态/提示；CLI 捕获并在终端展示的 `ValueError` / `RuntimeError` / `FileNotFoundError` 等；`run.log` 中面向用户的 `logger.info/warning/error`；数据引用/规则校验的用户可见结果 | 全部迁移到 `get_i18n().t()`（CLI 用注入的 `i18n.t()`） |
| 优先模块 | `run/adjustments.py`、`cli/commands/*`、`run/*`、`evidence/*`、`validation/*`、`config/loader.py`、`llm/*` | 全量迁移 |
| 可不迁移（写明理由，§4） | 纯内部不变量/调试异常；第三方数据源适配器的运行诊断日志；角色/报告内部契约校验（数据结构键名、配置约束）；i18n 自举错误；明确 `logger.debug` 诊断 | 保留原文，登记理由，列为 v1.x 后续候选 |

约束：不改变异常类型、错误语义、退出码、校验逻辑、默认阻断策略与数据格式；只替换文案来源。若文案被测试按字符串匹配，则更新本地忽略的测试断言或记录风险。

## 3. 已迁移清单

本轮共新增 **122 处 `i18n.t()` 调用点**，双 catalog 各新增约 **119 个叶子 key**（最终两侧各 669 个叶子 key，完全对齐）。

### 3.1 CLI（`cli/commands/*`，显式 `i18n: I18n`，无内部 `get_i18n()`）

| 文件 | 迁移内容 | 主要 key |
|------|----------|----------|
| `adjust.py` | 单项修正参数缺失校验 | `cli.subcommands.adjust.args_required / old_text_required / ref_id_required` |
| `validation.py` | 输出目录缺失异常；`_format_text` 的 `report/threshold bound/evidence/context:/quote:` 片段 | `cli.subcommands.validation.outputs_dir_missing / report_part / threshold_bound_part / evidence_part / context_part / quote_part`；`_load_role_outputs` 增加 `i18n` 形参 |
| `evidence.py` | `(empty)` 空表提示；`_print_table` 增加 `i18n` 形参 | `cli.subcommands.evidence.empty` |
| `feedback.py` | 非法根节点内联错误 | `cli.subcommands.feedback.invalid_root` |

### 3.2 运行与修正（`run/*`）

| 文件 | 迁移内容 | 主要 key |
|------|----------|----------|
| `adjustments.py` | 全部 26 条：manifest/输出缺失、值类型、`data_refs`/文本字段校验、双门槛校验（`allow_unverified` 需 `confirmed=true`）、`unknown_evidence` 不可豁免、批量条目字段/失败、规则校验刷新日志 | `errors.adjust.*`（27 keys）、`errors.evidence_manifest_not_found`、`run.adjust.validation_refresh_failed` |
| `data_router.py` | provider 未声明/类型不一致/未声明类型 | `errors.provider_type_unsupported / provider_type_mismatch / provider_type_undeclared` |
| `orchestrator.py` | PM 引用类型异常 | `errors.pm_citations_not_list` |
| `registry.py` | 插件入口点加载失败、插件未注册 | `errors.plugin_entry_point_load_failed / plugin_not_registered` |
| `role_runner.py` | `prepare_context` 签名不支持 | `errors.unsupported_prepare_context_signature` |
| `run_lock.py` | run 被占用、目录缺失 | `errors.run_locked / run_dir_not_found` |

### 3.3 证据与校验（`evidence/*`、`validation/*`、`config/*`）

| 文件 | 迁移内容 | 主要 key |
|------|----------|----------|
| `evidence/data_refs.py` | 单位配置加载警告、`data_refs` 结构校验、空 `data_refs` 警告、校验汇总/豁免/拒绝/正文冲突/警告日志 | `evidence.errors.*`、`evidence.logs.*` |
| `evidence/context/tools.py` | 中文工具错误（目标/ID/role 必填）、类型别名歧义、manifest/配置错误、YAML 解析错误 | `evidence.tools.*`、`errors.evidence_manifest_not_found` |
| `evidence/indexer.py` / `store.py` / `type_audit.py` / `context/loader.py` | raw 文件/载荷结构、索引失败、封印/哈希链/JSON 完整性、类型配置目录、加载警告 | `evidence.indexer.*`、`evidence.store.*`、`errors.evidence_type_config_dir_missing`、`evidence.tools.load_warning` |
| `validation/engine.py` | 规则执行失败、仅校验模式警告、汇总与拒绝日志 | `validation.engine.*` |
| `validation/loader.py` | 规则 YAML/字段/类型/契约错误、加载失败日志 | `validation.loader.*` |
| `config/loader.py` | 配置文件必须是映射对象 | `errors.config_mapping_required` |

### 3.4 LLM（`llm/*`）

| 文件 | 迁移内容 | 主要 key |
|------|----------|----------|
| `config.py` / `service.py` | 未知模型档位 | `errors.unknown_model_tier`（复用已有 key） |
| `anthropic_client.py` / `google_client.py` | 可选依赖缺失安装提示 | `errors.llm_provider_dependency_missing`（复用已有 key） |
| `rate_limiter.py` | rpm 非正、TPM 窗口等待、限流器冲突、请求限流重试日志 | `llm.rpm_positive / tpm_window_wait / limiter_rpm_exists / limiter_tpm_exists / owner_rate_limited_retry / owner_async_rate_limited_retry` |
| `langchain_client.py` | LangChain 请求限流重试日志 | `llm.langchain_rate_limited_retry / async_langchain_rate_limited_retry` |
| `context.py` | 消息裁剪失败/裁剪摘要 | `llm.trim_failed / context_trimmed` |

## 4. 明确未迁移项及理由

以下按 checklist §2.2「内部调试异常、第三方库日志不强制」及任务书「可不迁移：纯内部调试异常、第三方库日志、仅程序内部使用的数据结构键值」保留原文，列为 v1.x 后续候选：

| 模块 | 代表文案 | 理由 |
|------|----------|------|
| `roles/*`（约 150 条） | `PM review verdict must be approved or needs_revision`、`Market Analyst response did not contain a valid JSON object`、`{label}.debate.max_rounds must be an integer` 等 | 角色/辩论的**内部契约与数据结构校验**（字段类型、枚举、配置约束、LLM 响应结构）。属于开发期内部异常，含稳定技术标识符（字段名、`role_id`、枚举值），被测试按 `match="max_rounds"` 等匹配；不是 CLI 帮助/状态/用户提示，保持英文更利于诊断。 |
| `report/validation.py`（18 条）、`report/citations.py`、`report/llm_generator.py`、`report/langgraph_generator.py` | `section_patches entries must be objects`、`literal replacement #{index} ...`、`[REPORTER][TOOL] start %s` | 报告/PM 审核的内部契约校验与 `verbose` 诊断日志（AGENTS.md §11：Reporter 详细执行日志默认关闭）。`literal_replacements` 错误串写入 `report_review.json` 作审计契约，被 `validation` CLI 与测试按稳定 token 匹配；不属于终端用户提示。 |
| `providers/*`（约 110 条） | `No data available for {symbol}`、`Alpha Vantage rate limit exceeded`、`东财新闻获取失败 {symbol}: {e}` | 第三方数据源适配器的**运行诊断日志/供应商报错**（ticker、source 名、供应商术语为稳定技术标识符），符合「第三方库日志不强制」。其中 `logger.debug` 明细为纯调试。 |
| `llm/rate_limiter.py`、`llm/langchain_client.py` | `LLM retry loop exited unexpectedly` | 内部不变量（retry 循环意外退出），正常路径不可达，属调试断言。 |
| `graph/compiler.py` | `No execution function provided for node`、`Graph execution stalled` | 内部图执行不变量，开发期契约错误。 |
| `prompt/renderer.py` | `template ... references unknown variables` | 模板作者期内部校验，含变量名/白名单等技术标识。 |
| `utils/i18n.py`（4 条） | `Translation catalog must contain a mapping`、`Missing translation key ...` | i18n 自举错误（读取 catalog 之前/缺失 key 告警），迁移会造成自引用或掩盖真实缺失 key，必须保持原文。 |

> 说明：`evidence/store.py` 的哈希链/封印完整性错误、「no data」类 provider `Exception` 中携带的供应商免责声明文字也按上述同类理由保留；其可序列化数据格式与异常类型均未改变。

## 5. 验证

所有命令在仓库根目录执行，解释器 `.venv/Scripts/python.exe`。

| 验证项 | 命令 | 结果 |
|--------|------|------|
| 语法 | `py_compile $(git diff --name-only -- '*.py')` | 通过（exit 0） |
| key/占位符 parity | 临时脚本 `C:\Users\Wind\AppData\Local\Temp\opencode\i18n_check.py` | 双 catalog 各 669 叶子 key；无缺失、无非字符串叶子、占位符一致、源码引用 key 全部存在 |
| 定向测试 | `pytest -q tests/evidence tests/run tests/validation tests/cli tests/report/test_adjustment_log.py tests/report/test_literal_replacements.py tests/roles tests/llm` | **254 passed** |
| 调整日志专项 | `pytest -q tests/report/test_adjustment_log.py` | **12 passed** |
| CLI 帮助 zh-CN | `--lang zh-CN adjust --help` | 中文帮助，无 raw key |
| CLI 帮助 en-US | `--lang en-US adjust --help` / `validation --help` | 英文帮助，无 raw key |
| `adjust --file` 双门槛错误 zh-CN | `--lang zh-CN adjust --run-id fake --file <含 allow_unverified 无 confirmed 的 JSON>` | 终端输出「修正失败：manual_review 中使用 allow_unverified 时必须同时设置 confirmed=true」，exit 1 |
| `adjust --file` 双门槛错误 en-US | 同上 `--lang en-US` | `Adjustment failed: manual_review items with allow_unverified must also set confirmed=true`，exit 1 |
| `validation` 目录缺失 zh-CN | `--lang zh-CN validation --run-id no-such-run --runs-dir <empty>` | 「读取校验结果失败：输出目录不存在：...」，exit 1 |
| `validation` 目录缺失 en-US | 同上 `--lang en-US` | `Failed to read validation results: Outputs directory not found: ...`，exit 1 |

未发生 `Missing translation key`、raw key 泄漏或异常类型/退出码变化。

说明：全量 `pytest tests` 存在 4 个**与本专项无关**的既有收集错误（`tests/test_temp.py` 引用不存在的 `templates/project_manager.j2`、`tests/test_flow.py`/`test_fund_flow.py` 的 akshare 参数/网络问题、`tests/test_data_suggestions.py`），以及既有失败 `tests/report/test_report_generation.py`（`ReportRole` 未定义且依赖真实 LLM）。这些在改动前即存在，未纳入本次验收。

本地忽略目录 `tests/` 中因文案 i18n 化而调整的断言：

- `tests/cli/test_validation_command.py`：`FakeI18n.t` 兼容带 kwargs 的占位符拼接，使数值仍可见；
- `tests/evidence/test_data_refs.py`：改用与语言无关的关键字（`unit`/`evidence_ids`/`376-410`/`narrative`）断言；
- `tests/llm/test_rate_limiter_tpm.py`：改用 `tpm=200000` / `TPM=100` 等数值 token 断言；
- `tests/report/test_adjustment_log.py`：豁免行新增文案断言（见 §6）。

## 6. 用户追加：报告修订附录豁免行展示调整

用户反馈 ORCL 报告中人工确认豁免行「原内容/修订后内容」显示为两个相同值（如 `24.4 billion USD / 24.4 billion USD`），观感不佳。

改动：

- `tradingagents/report/adjustment_log.py`：`_LABELS` 新增 `unchanged` key——zh-CN `未修改（保留原值）`、en-US `Unchanged (original kept)`；`_manual_adjustment_rows()` 中 `status=manual_override` 的豁免行把「修订后内容」由重复原值改为该文案，「原内容」仍为原值。
- `tests/report/test_adjustment_log.py`：`test_manual_override_with_unchanged_value_is_disclosed_as_exemption` 断言原值只出现一次（`block.count(...) == 1`），并检查中/英文新文案。
- `docs/manual-review.zh-CN.md`（§3.2.2、§4 表格说明）、`docs/validation-guide.zh-CN.md`（§10.2）：补充豁免行「原内容=原值、修订后内容=未修改（保留原值）/Unchanged (original kept)」的说明；原「即使 old == new 也列出」语义不变。

验证：`pytest -q tests/report/test_adjustment_log.py` → 12 passed。

## 7. 剩余风险与后续候选

1. **未迁移三档**（§4）：若后续要求 full coverage，建议分三个独立 PR 推进——角色契约错误、报告校验审计串、provider 诊断日志；每档需同步更新对应测试断言。不要在本 v1.0 发版窗口内扩大范围。
2. **`I18n.t()` 首参名为 `key`**：库层调用不要传 `key=` 关键字（本次 `rate_limiter.py` 已遇到并改为 `limiter_key=` 规避）；新增占位符时避免使用 `key` 作为参数名。
3. **默认 locale 为 `zh-CN`**：未显式 `set_i18n()` 的测试会得到中文文案，写断言时优先使用与语言无关的数值/字段名 token。
4. **本地忽略的测试**：`tests/` 断言调整仅用于本次本地验证，不入主仓库；主 session 汇总时无需处理。
5. **行为语义**：本专项**未改**任何异常类型、错误语义、退出码、校验逻辑、默认阻断策略或数据格式；仅替换用户可见文案来源。`adjustment_log` 豁免行仅改变附录展示文案，未改写入 `manual_adjustments` 的数据。

## 8. 补充任务：Run 06 新 ORCL run.log 用户可见 WARNING/ERROR 复查（followup2）

> 基线：`2302cf3 feat(i18n): localize user-visible CLI, log, and error messages`（Round 06 测试已通过，工作区干净）。
> 触发：`runs/20261218_025451_bd7d07/run.log`（含 resume）暴露首批迁移后仍残留的硬编码展示文案。
> 任务书：`.planning/tasks/prerelease-i18n-code-followup2.md`。

### 8.1 复查结论与分类

对 run.log 全部 42 条 WARNING/ERROR 逐条溯源，结论如下：

- **已 i18n、无需改动**：`validation.engine` 的 `{role} 校验：{status}（{count} 条问题）；详情见角色输出` 与 `{role} 校验未通过：`（key `validation.engine.validation_summary` / `validation_rejected`；其中 `warning`/`failed` 为机器 status token，保留）；`roles.debate` 的论点引用超限告警（`run.debate_evidence_per_claim_limit` 等）；`run.data_router` 的「数据提供者…未返回可用证据」「证据类型…已跳过」；上游阻断 `[ERROR]`。用户列出的这几类在本基线上**已完成本地化**，本次未重复改。
- **本次迁移（user-visible 展示文案）**：见 §8.2。
- **继续保持跳过（机器契约/审计契约）**：`report/validation.py` 的 `literal replacement #N is missing non-empty new text` 等错误串——它们是 `report_review.json` 的审计契约并被测试按稳定 token 断言，仍以英文原文写入；本次只本地化其外层展示框架（`PROJECT_MANAGER[OUTPUT] review failed validation; ...`、`PM 审核失败：...` 的框架已 i18n）。其余 `providers/*`（reddit / alpha_vantage / akshare 等）本轮 run.log 未出现，仍按 §4「第三方适配器诊断日志」跳过；本次仅将用户点名的 `stocktwits` 提升为可本地化。

### 8.2 迁移清单（8 个源文件，双 catalog 各 +40 叶子 key，669 → 709）

| 文件 | 迁移内容 | 新增 key |
|------|----------|----------|
| `providers/canonical.py` | `envelope_warnings()` / `canonical_schema_errors()` 的全部英文串（run.log `tradingagents.data` 信封/_schema 告警的来源） | `providers.canonical.envelope_missing_field / envelope_missing_period_metadata / schema_*`（10 keys） |
| `providers/stocktwits/social.py` | `StockTwits fetch failed for {ticker}: {error}`（用户点名） | `providers.stocktwits.social.fetch_failed` |
| `roles/langchain_base.py` | `{role} tool output {tool} truncated from {tokens} tokens ...` | `roles.langchain_base.tool_output_truncated` |
| `roles/project_manager.py` | `[OUTPUT] review failed validation; attempting one bounded format repair` / `Starting report review attempt N ...` | `roles.project_manager.review_format_repair / review_attempt_started` |
| `report/langgraph_generator.py` | `[REPORTER][TOOL] {tool} output truncated ...` | `report.langgraph.tool_output_truncated` |
| `evidence/data_refs.py` | 全部 `rejected[].reason` / `suggestion` / `warnings` 的人类可读文案：`reported value/unit does not match ...`、`value was not found ...`、`looks like a 10x scale error ...`、`not unambiguous`、`unknown evidence IDs`、`does not match metric/basis`、各类上下文 warning 等（25 keys） | `validation.data_refs.reason_* / suggestion_* / warn_*` |

关键设计：`failure_kind` 机器标识（`value_scale_mismatch`、`value_not_found` 等）、JSON 字段结构与类型、`closest_matches` / `suggestion_adjustment` 结构、校验分支与默认阻断策略**全部不变**；只把 humans 可读的 `reason` / `suggestion` / warning 文本改为 `get_i18n().t()`。en-US 文案与原英文逐字一致（离线渲染核对），确保「只改文案来源、不改语义」。

### 8.3 验证

| 验证项 | 命令 | 结果 |
|--------|------|------|
| 语法 | `py_compile $(git diff --name-only -- '*.py')` | exit 0 |
| i18n parity | `i18n_check.py` | 双 catalog 各 **709** 叶子 key；零缺失、零非字符串叶子、占位符一致、源码引用 key 全部存在 |
| 定向测试 | `pytest -q tests/evidence tests/run tests/validation tests/cli tests/report/test_adjustment_log.py tests/report/test_literal_replacements.py tests/roles tests/llm` | **254 passed** |
| 离线双语日志抽查 | 临时 `log_spotcheck.py`（不联网、不跑 LLM）设置 zh-CN / en-US 后渲染信封告警、schema 告警、stocktwits 失败、工具输出截断、审核 attempt、10x 建议 | 两语言均无 raw key；en-US 与旧 run.log 英文逐字一致 |
| CLI 帮助/错误抽查 | `--lang zh-CN/en-US validation --help` 与 `validation --run-id missing --runs-dir <empty>` | 帮助 exit 0；错误 exit 1，文案双语正确 |
| en-US 文案等价 | `i18n_render_check.py` 直接渲染关键 reason/suggestion | en-US 与原硬编码英文逐字一致，zh-CN 正确 |

本地忽略测试中因文案 i18n 化调整的断言（均在 `tests/`，不入库）：

- `tests/evidence/test_data_refs.py`（8 处）：改用与语言无关的 `ref_id` / `evidence_id` / 数值 token（`dr-0001`、`ev-9999`、`14.76`、`18.75`、`source_path`）断言；
- `tests/run/test_adjustments.py`：`test_apply_adjustment_rejects_value_not_in_evidence` 内临时 `set_i18n("en-US")`（try/finally 还原），保留原英文 `match="value was not found"`。

### 8.4 行为语义确认

本补充任务**未改**任何异常类型、错误语义、退出码、校验逻辑、默认阻断策略或 JSON schema；`failure_kind` 与审计契约 token 保持英文稳定。改动仅为用户可见展示文案来源，并新增双语音节 key。工作区改动未 commit，待主 session 汇总。

## 9. 补充任务：R08-ISSUE-001 —— langchain_base 输出格式修复日志框架 i18n（followup3）

> 基线：`e9f0038 feat(i18n): localize remaining run-log warnings and validation messages`。
> 来源：Round 08（XOM 端到端）测试发现的轻量非阻塞 i18n 缺口。

### 9.1 问题与修复

`tradingagents/roles/langchain_base.py:229-233` 的输出格式修复 warning 框架仍为硬编码英文，run.log 出现 `MARKET_ANALYST[OUTPUT] final response failed validation; attempting one bounded format repair: ...`。同文件 `tool_output_truncated` 已迁移、`project_manager.review_format_repair` 已迁移，此处遗漏。

新增 key `roles.langchain_base.output_format_repair`（与 `roles.project_manager.review_format_repair` 风格对齐，保留 `[OUTPUT]` 结构 token 与 role_id 占位符）：

- en-US：`"{role_id}[OUTPUT] final response failed validation; attempting one bounded format repair: {error}"`（与旧英文逐字一致）
- zh-CN：`"{role_id}[OUTPUT] 最终响应校验失败；尝试一次有界格式修复：{error}"`

### 9.2 同类遗漏复查结论

对 `roles/langchain_base.py` 全部 21 处 logger 调用逐条 triage：

- **已 i18n（无需改动）**：`run.evidence_access_ignored`、`run.evidence_citation_out_of_scope`、`run.evidence_coverage_missing/complete`、`roles.langchain_base.tool_output_truncated`。
- **本次一并迁移的同类遗漏**（非 verbose、会出现在 run.log 的用户可见框架文案）：
  - 输出格式修复成功的 INFO `{role}[OUTPUT] format repair validated` → `roles.langchain_base.output_repair_validated`（与修复 warning 对称）；
  - 两处 provider 上下文窗口超限、缩减预算重试的 WARNING（含/不含工具轮次）→ `roles.langchain_base.context_window_pruned` / `context_window_pruned_no_tools`；
  - 两处 `log_exception` 的 `[LLM] request ... failed` ERROR 框架前缀 → `roles.langchain_base.llm_request_failed` / `llm_request_failed_no_tools`（耗时保留 `:.1f` 格式）。
- **确认保留不改**：其余 12 处 `if verbose:` 门控的 `[LLM]/[TOOLS]/[TOOL]/[DONE]/[WRAP_UP]` 详细执行诊断（INFO）按既有审计口径（§4「verbose 诊断日志」）属详细执行诊断、默认关闭，保持原文；`parse_output` / `ValidationError` 等内部契约异常消息不动。

共新增 **6** 个 key（`roles.langchain_base.*`），双 catalog 叶子数 **709 → 715**。

### 9.3 契约与验证

异常类型、错误语义、退出码、校验逻辑、默认阻断、JSON schema/字段**均未改变**；仅替换日志文案来源，en-US 文案与旧英文逐字一致。

| 验证项 | 命令 | 结果 |
|--------|------|------|
| 语法 | `py_compile`（diff 全部 `.py`） | exit 0 |
| i18n parity | `i18n_check.py` | 双 catalog 各 **715** 叶子 key；零缺失、零非字符串叶子、占位符一致、源码引用 key 全部存在 |
| 定向 pytest | `pytest -q tests/roles tests/run tests/report/test_adjustment_log.py tests/report/test_literal_replacements.py tests/evidence tests/validation tests/llm` | **244 passed** |
| 新增测试 | `tests/roles/test_langchain_log_i18n.py`（本地 tests/） | **8 passed**：双语均含 `[OUTPUT]` / `[LLM]`、无 raw key / 未解析占位符；en-US 格式修复文案与旧英文逐字一致 |
| 离线双语渲染抽查 | `f3_render_check.py`（不联网/不跑 LLM） | zh-CN / en-US 6 个新 key 均正确渲染，`[OUTPUT]` 与 role_id 占位符保留，`{elapsed:.1f}` 正常 |

改动文件：`i18n/zh-CN.yaml`、`i18n/en-US.yaml`、`tradingagents/roles/langchain_base.py`，文档本文件；本地测试 `tests/roles/test_langchain_log_i18n.py`（Git 忽略，不入库）。工作区改动未 commit，待主 session 汇总。

## 10. 补充任务：R08-FU3-OBS-001 + 提示词数值单位规则加固（followup4）

> 基线：`d905c91 fix(i18n): localize role output-format repair and LLM request failure logs`。

### 10.1 部分 A：R08-FU3-OBS-001（3 处 log_exception 框架遗漏）

followup3 复核后测试又发现 `roles/langchain_base.py` 3 处 `log_exception` 用户可见框架仍为硬编码英文，已迁移：

| 原硬编码 | 新 key | en-US（与旧英文逐字一致） |
|----------|--------|---------------------------|
| `{role}[OUTPUT] response remained invalid after the bounded format repair`（格式修复失败路径） | `roles.langchain_base.output_repair_still_invalid` | `{role_id}[OUTPUT] response remained invalid after the bounded format repair` |
| `{role}[TOOL] failed {tool} after {elapsed:.1f}s`（`level=WARNING`） | `roles.langchain_base.tool_execution_failed` | `{role_id}[TOOL] failed {tool} after {elapsed:.1f}s` |
| `{role}[LLM] output repair request failed after {elapsed:.1f}s` | `roles.langchain_base.output_repair_request_failed` | `{role_id}[LLM] output repair request failed after {elapsed:.1f}s` |

**再次全量复查**（26 个 `logger.` / `log_exception` 调用点）：其余均已 i18n 或属以下两类保留项——

- 12 处 `if verbose:` 门控的 `[LLM]/[TOOLS]/[TOOL]/[DONE]/[WRAP_UP]` 详细执行诊断 INFO（按 §4「verbose 诊断日志」口径保留）；
- `parse_output` / `ValidationError` / `RuntimeError` 等内部契约异常消息（非展示文案，保持不动）。

新增 **3** 个 key（每 catalog），双 catalog 叶子数 **715 → 718**。

### 10.2 部分 B：提示词数值单位规则加固（1亿 ≠ 1 billion）

按 `.planning/tasks/prerelease-prompt-numeric-rules.md` 执行，**只改提示词模板**，不改校验器 / schema / 数值逻辑 / 默认阻断。

- **5 个 analyst 模板**（fundamentals / news / sentiment / market / research_manager）：把原 `Currency and scale conversion` 行整合/替换为置顶英文规则块——条件触发写明 `When reading Chinese text... treat 1亿 as 100,000,000 = 0.1 billion; do NOT convert to 1 billion`、`1 billion = 1,000,000,000 = 10亿`、`1亿 ≠ 1 billion`、`When reading English evidence... $1 billion = 10 亿美元 (so $638 billion = 6380 亿美元, not 638 亿美元)`；并要求保留源数据原始数值/量级、不归一/四舍五入/移动小数点、data_refs 的 value+unit 与 quote 一致、同一事实 narrative/data_refs 不用两个不同量级；附 `$638 billion` 与 `营收1亿元` 正反例。research_manager 的 5 个 Data access rules 段：judge 段放完整块（产出 data_refs），4 个辩论段放简短量级提醒。
- **3 个 report 模板**（default / us-professional / us-simple）：在既有「数值原样一致」规则后补一行量级提醒（1亿=0.1 billion、1 billion=10亿；照抄上游 value/unit；6380 亿美元 ≠ 638 亿美元，1亿元 ≠ 1 billion）。
- **pm_review_spec.yaml**：新增第 8 条审核项——核查中英混合金额的 亿/billion 10x 换算，明确 10x 错误按 high + `impact=analysis` issue 处理并给 `literal_replacement`（沿用既有 schema/字段，不新增审核字段）。

**契约冲突点排查**：data_refs 校验器 `_value_in_text()` 按基础单位比较（`亿美元` ×1e8、`billion` ×1e9 均在 `config/validation/units.yaml` 白名单），`$638 billion` 与 `value=6380, unit=亿美元` 同为基础值 6.38e11，可正确匹配；写成 `638 亿美元`（6.38e10）会被判 10x 拒绝并给出建议。故规则与 data_refs 校验契约**无冲突**，规则本身也是让模型产出可被校验通过的数值。

### 10.3 验证

| 验证项 | 命令 | 结果 |
|--------|------|------|
| 语法 | `py_compile tradingagents/roles/langchain_base.py` | exit 0 |
| i18n parity | `i18n_check.py` | 双 catalog 各 **718** 叶子 key；零缺失、零非字符串叶子、占位符一致、源码引用 key 全部存在 |
| 离线双语渲染（Part A） | `f4_partA_render.py` | 3 个新 key 双语正确，`[OUTPUT]`/`[TOOL]`/`[LLM]` 与 `{elapsed:.1f}` 保留 |
| 模板渲染（Part B） | `f4_render_verify.py`：`PromptRenderer` 对 9 模板 × zh-CN/en-US 渲染 + `yaml.safe_load` + system 提示词规则 token 检查 | 全部成功，无 Jinja2/YAML 语法错误；5 analyst + 3 report + pm_review 的 system 提示词均含 `1亿`/`0.1 billion`/`10亿`/`6380 亿美元`/`638 亿美元` |
| 定向 pytest | `pytest -q tests/roles tests/prompt tests/report tests/run tests/validation tests/evidence tests/llm --ignore=tests/report/test_report_generation.py` | **303 passed** |
| 其中新增/更新 | `tests/roles/test_langchain_log_i18n.py`（+3 key 双语文案逐字断言）、`tests/prompt/test_numeric_scale_rules.py`（9 模板规则 token 断言） | 合计 23 passed |

> `tests/report/test_report_generation.py` 为本地 Git 忽略文件，存在**既有**缺陷：L149 引用未导入的 `ReportRole`（文件实导 `ReportGenerator`），与本次改动无关，已在该次定向运行中用 `--ignore` 排除；其余 303 项全过。

改动文件：`i18n/{zh-CN,en-US}.yaml`、`tradingagents/roles/langchain_base.py`、9 个 `templates/**/*.yaml`、本文档；本地测试 `tests/roles/test_langchain_log_i18n.py`、`tests/prompt/test_numeric_scale_rules.py`（Git 忽略，不入库）。异常类型、错误语义、退出码、校验逻辑、默认阻断、JSON schema、数值逻辑**均未改变**。工作区改动未 commit，待主 session 汇总。
