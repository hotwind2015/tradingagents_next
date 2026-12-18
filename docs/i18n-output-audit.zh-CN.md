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
