# v1.0 发版检查清单

> 状态：正式版 `1.0.0` **已发布（2026-12-31）**：§6.8.9 校验方向调整已验收、Round 11/12/13 已通过——Round 13 十只 10/10 passed、`tests/` 已纳入 Git、用户/项目/发版文档已同步、全流程分析 skill `full-run` 已落地；`v1.0.0` tag 与正式 GitHub Release 已创建并核对。

## 1. 代码与版本

- [x] 确定正式版本号（`v1.0.0`）
- [x] `pyproject.toml` 版本号与 tag 一致（发版提交中更新为 `1.0.0`）
- [x] 工作区干净，无未提交的临时文件（2026-12-29 发版提交 `8bf5004` 后复核：`git status --short` 为空；4 个根目录临时脚本已删除）
- [x] `.env` 不含 `TRADINGAGENTS_VALIDATION_BLOCKING=0`（2026-12-29 复核：`.env` 为 `TRADINGAGENTS_VALIDATION_BLOCKING=1`，且 `.env` 未被跟踪）
- [x] 无真实 API Key、cookie、私有数据进入仓库（2026-12-29 复核：密钥模式 `git grep` 0 命中；`git ls-files` 无 `runs/`、`.env`）
- [x] `git ls-files` 中无本地工作稿：`git ls-files | Select-String -Pattern '(^|/)plan[^/]*\.md$|^\.planning/'` 输出为空（2026-12-29 复核：0 命中）

## 2. 质量验证

- [x] `pytest -q tests` 全绿（2026-12-29 主 session 复核：584 passed；纳入 Git 的规范化 `tests/`）
- [x] `tradingagents selftest --suite flow` 全绿（含 `data_refs_direct`、`data_refs_derived_strict` 等 11 个场景；2026-12-29 文档 session 复核：all 11 scenario(s) passed，本次复核 `runs/_selftest/flow_20261229_045545`）
- [x] `i18n/zh-CN.yaml` 与 `i18n/en-US.yaml` key/占位符对齐（754/754；相对已提交 HEAD 的 726 个新增 28 个，`validation.data_refs.*` 由 41 个扩展为 69 个，覆盖 §6.8.9 的 warning/`reason_code`/suggestion 文案；2026-12-29 复核仅一边 key 为空、占位符无不一致）
- [x] 新增依赖 `curl-cffi>=0.17.1` 已写入 `pyproject.toml`（2026-12-29 复核：venv 已安装 `curl-cffi` 0.17.1、`curl_cffi` 可导入、东财直连客户端 `tradingagents/providers/akshare/_em_client.py` 可用；仓库未生成 `uv.lock`）
- [x] `tradingagents status` 在成功 run 和失败 run 上输出正确（2026-12-31 复核：PFE `20261230_125001_744829` `status=completed`；XOM `20261224_085903_cacfc4` `status=failed` / `phase=finalize` / `next_action=inspect_finalize_error`）
- [x] `examples/01_minimal_provider/smoke.py` 通过（2026-12-29 复核：退出码 0）
- [x] `examples/03_validation_rule/smoke.py` 通过（2026-12-29 复核：退出码 0）
- [x] `examples/02_custom_role` 离线 run 通过（历史记录已通过；2026-12-29 复核 `tradingagents plan --config examples/02_custom_role/config.yaml --plugin-dir examples/02_custom_role` 退出码 0）
- [x] `examples/04_full_team_simple` 离线 run 通过（历史记录已通过；2026-12-29 复核 `tradingagents plan --config examples/04_full_team_simple/config.yaml --plugin-dir examples/04_full_team_simple` 退出码 0）
- [x] 至少 2 个美股真实 run 完成，或有明确失败/修正路径（Round 13：JPM、KO、XOM、CAT、PFE 5 只 `en-US`；Round 11 13 只）
- [x] 至少 2 个 A 股真实 run 完成，或有明确失败/修正路径（Round 13：300432、000333、600036、600276、000973 5 只 `zh-CN`；Round 12 9 只）
- [x] 至少 1 个英文报告真实 run（`--lang en-US`）完成，数值、单位、引用和必需披露项通过校验（Round 13 5 只 `en-US` 全部定稿；Round 11 13 只）
- [x] 测试环境已记录：OpenCode client/server、测试/实现 session、模型、Python/OS、commit、配置、数据源、`TRADINGAGENTS_VALIDATION_BLOCKING`（见 `docs/test-reports/v1.0/round-13/README.md` §1）
- [x] `docs/test-reports/v1.0/README.md` 已汇总各轮矩阵、bug 状态和结论，可被 release notes 引用（2026-12-31 已补 Round 13 与 Round 13 bug 汇总）
- [x] 英文报告抽查金额量级、单位拼写、`ev-XXXX` 引用格式和章节完整性（Round 13 独立报告审计：5 只 `en-US` 均通过；`ev-*` 全部存在，无未知引用）
- [x] 英文报告章节标题使用英文、披露项使用可接受英文表述（如 `Analytical Stance` / `Analysis Tendency`），不出现中英混排标题（Round 13：JPM/KO/XOM/CAT/PFE 报告标题与披露项为英文；CJK 仅英文模板中文免责声明既有观察）
- [x] 中文报告已覆盖的数值/引用规则，在英文报告上复核一次（英文输出不是免检项）（Round 13：5 只 `en-US` 数据引用、派生复算、引用与报告终检均通过；BUG-R13-005..021 英文样本回归）
- [x] `deep` 档位模型：产品不指定默认模型，由用户环境（`.env` / 配置）决定；测试时使用的模型已记录在测试报告（Round 11 NVIDIA、Round 12 Qwen/混元/deepseek、Round 13 按用户指示使用 `.env` `workbuddy-ai/hy4.1-flash`）；README/user-guide 中的旗舰/次旗舰模型仅为用户侧建议，不是发版门禁
- [x] 默认阻断模式下没有未处理的高影响校验/报告错误（Round 13 10/10 passed，最终 rejected 0 / exempted 0 / blocking 0）

### 2.1 T1 专项验证

- [x] `config/validation/units.yaml` 缺失或格式错误时回退内置常量（临时改名验证后恢复）（2026-12-31 复核：只读调用 `_load_units_config` 对缺失/非法 YAML 文件均不改变内置单位表）
- [x] 单位维度提示、阈值边界、周期 quote 在 `zh-CN` / `en-US` 下文案正确（i18n 755/755 key 对齐；`tests/evidence/test_data_refs.py` 等中英文引用校验回归通过）
- [x] 美股 USD 金额单位（`美元` / `亿美元` / `万亿美元` / `billion` / `trillion`）被识别；quote 与 report 10x 差异生成 `value_scale_mismatch` 建议（`tests/evidence/test_data_refs.py::test_usd_*` 通过）
- [x] 引用范围/斜杠简写正常展开；`ev-abc` 为硬错误；`ev-XXXX` 进入 `validation.manual_review`（2026-12-31 复核：`ev-abc` 报 `unrecognized citation format`，`ev-XXXX` 进入 `citation_review_notes` manual review；`tests/report/test_citation_unicode_hyphens.py` 覆盖）
- [x] `report_numeric_scale` 的 details/fixes 与 `validation --suggest-corrections` 报告段可用（`tests/cli/test_validation_command.py` 覆盖 report_fixes）
- [x] `narrative_amount_scale` 对宏观裸数值和“非/修正为”纠错语境不误报（2026-12-31 复核：“非1528亿元，应为152.8亿元”“已修正为1528亿元”无 issue，1674亿元正确告警；`tests/validation/test_narrative_amount_scale.py` 通过）
- [x] 降序 CSV（AKShare 财报）`get_evidence_fields` 返回最新期间，`csv_row_selection=latest_by_period`（`tests/evidence/test_local_evidence_tools.py::test_csv_preview_selects_latest_periods_for_descending_financial_csv` 通过）
- [x] `holders` / `transactions` 等 JSON 列表返回最新期间，`records_row_selection` 正确（`tests/evidence/test_local_evidence_tools.py::test_top_level_record_lists_select_latest_by_date` 通过）
- [x] `derived-value-audit` skill 在示例 run 上生成审计和候选修正文件，`adjust --dry-run` 通过（2026-12-31 复核：对 PFE run 生成 derived audit，检查 50 条派生 ref，0 findings / 0 unevaluable；本轮无候选修正文件）
- [x] `report-finalize-triage` skill 在失败的 report attempt 上生成文本型 draft 修正文件，`adjust --dry-run` 通过（2026-12-31 复核：对 PFE attempt 1 生成 6 条 draft 修正，`adjust --dry-run` 退出码 0）
- [x] run 执行期间 `adjust` 被进程锁拒绝；停止后可正常修正并失效下游缓存（`tests/run/test_run_lock.py` 通过；Round 13 全程 adjust 在 run 退出后执行成功）
- [x] skills 在必需证据缺失/为空时拒绝 resume；检测到 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 时拒绝 resume（`tests/skills/test_assess_resume.py` 覆盖；Round 13 每次 resume 前均先运行 `assess_resume.py`）
- [x] HK/Yahoo 等数据不全标的不会循环 resume，报告缺失类型并给出 provider/unsupported 结论（`tests/skills/test_assess_resume.py::test_hk_partial_evidence_stops_without_provider_failure` 通过）
- [x] 最终报告追加修订记录表格，系统/人工分类正确；`include_adjustment_log=false` 时不追加（`tests/report/test_adjustment_log.py` 通过；Round 13 10 只报告附录与调整记录一致）
- [x] 修订记录附录不触发引用/数字/禁用词校验；`report/adjustment_log.md` 与 `report_review.json.adjustment_log` 一致（`tests/report/test_adjustment_log.py::test_validate_report_ignores_adjustment_log_content` 通过；Round 13 定稿报告审计一致）
- [x] 至少一个包含阈值引用或引用占位符的真实 run 完成人工复核并定稿（Round 13：KO/XOM/CAT/PFE 多只含近似/阈值锚点 `partial`，均经审核定稿；历史 Round 05/06 含 `ev-XXXX` 占位符人工复核）

### 2.1.1 §6.8.9 校验方向调整专项验证（2026-12-29 已验收）

- [x] 直接引用按证据内容与单位一致接受（不再查全局单位注册表；未知单位仅字面匹配；已注册同维度单位可等价换算）；`units.yaml` 仅用于等价换算与派生量纲
- [x] 派生计算严格复算（`tradingagents/evidence/derived_refs.py`：AST 白名单、`inputs` 递归、量纲代数、期间/口径、近似输入精度、容差；失败 `derived_unverified` + `reason_code` + `suggestion_adjustment`）
- [x] 近似/阈值/量级锚点、方向词推断（含 `低开/高开`）、证据全文兜底、`source_path` 唯一恢复、情景假设、近似输入派生、V-005 豁免均为 `partial` 且不阻断，不冒充 `verified`
- [x] 跨维度、10x/0.1x、精度造假、路径/口径冲突、派生失败仍阻断
- [x] 44/44 反例矩阵、flow selftest 11/11、pytest 380 passed、i18n 754/754；BUG-DRD-001..012 全部 `fixed_verified`
- [x] 四只全新真实 run 报告审计通过且 `rejected=0`：300308（`20261228_113750_b33b0a`）、600392（`20261228_151509_88f7b7`）、002011（`20261229_015408_dc45f9`）、AAPL 英文（`20261228_131648_8365a3`）
- [x] 非阻断观察项已记录（英文报告模板免责声明硬编码中文、`走低/走高` 与英文方向词、`计算方式` 派生标记、300308 表格行 `元/股` 裸数字路径；见 `docs/test-reports/v1.0/data-refs-direction/README.md`）
- [x] 用户文档已同步校验方向说明与默认同语言报告组合（AKShare + A 股 → 中文报告；Yahoo + 美股 → 英文报告 `--lang en-US`；不推荐跨语言报告）
- [x] 旧 `tests/` 已归档至 `.planning/archive/tests-pre-normalization-20261229/`（独立仓库，不进主仓库）；主仓库 `tests/` 语义命名 pytest 测试集已纳入 Git；`tradingagents/run/flow_selftest.py` 保留原位
- [x] 东财直连客户端 `_em_client.py` 与 `kline.py` / `news.py` / `fundamentals.py` 适配、`curl-cffi>=0.17.1` 依赖随本次工作区提交

### 2.2 多语言输出一致性（i18n）

- [x] CLI 帮助、错误、状态和用户可见提示统一通过 `i18n.t()`；CLI 命令显式传入 `i18n`，不在命令内部调用 `get_i18n()`；库层按现有模块模式使用 `get_i18n().t()` / 注入的 `i18n.t()`（主 session 2026-12-19 确认，Round 06/07/08 复核）
- [x] CLI 捕获并展示的异常文案（`ValueError` / `RuntimeError` / `DataFetchError` 等）和运行日志（`logger.info/warning/error`）中的用户可见文案走 i18n key；内部调试异常、第三方库日志不强制
- [x] 重点审计 `tradingagents/run/adjustments.py`（含 `apply_adjustment_file` 的 `allow_unverified` / `confirmed` 校验异常）、`tradingagents/cli/commands/*`、`tradingagents/run/*`、`tradingagents/roles/*`、`tradingagents/evidence/*` 的异常与日志文案
- [x] `i18n/zh-CN.yaml` 与 `i18n/en-US.yaml` key 一致、叶子均为字符串、格式化占位符一致；无 raw key 泄漏；`Missing translation key` 不出现在正常运行日志中（718/718）
- [x] 只统一文案：不改变异常类型、错误语义、退出码、校验逻辑和默认阻断策略
- [x] 分别用 `--lang zh-CN` 与 `--lang en-US` 触发关键错误/警告路径，抽查终端输出和 `run.log` 文案一致
- [x] 如已有测试断言异常文案，同步更新；新增或修改 key 的测试通过

## 3. 文档

- [x] 用户文档：`user-guide` / `manual-review` / `configuration` / `user-faq`（2026-12-18 已核对并同步安装/uv、模型语言建议、日志截断说明；`validation-guide` / `flow-architecture` 已核对 V-005、run 锁、status/selftest）
- [x] `skills.zh-CN.md` 与 `skills/README.md` 一致（七个 skills 与脚本清单一致，含 `full-run`；`skills/full-run/scripts/full_pipeline.py` 的 `prepare`/`run` 行为与 `tests/skills/test_full_pipeline.py` 11 cases 通过）
- [x] 开发文档：`plugin-development` / `flow-architecture` / `validation-guide` / `analysis-roadmap`（英文 `plugin-development.md` 中过时的 `dev test`/`dev validate`/旧示例目录/`recipe.yaml` 已修正，章节与中文版对齐）
- [x] 开发文档中的命令、配置和插件 API 与 v1.0 一致（`status` / `selftest` / `validation` / `adjust` / V-005 / 报告修订记录已核对）
- [x] `examples/README.md` 的版本说明和运行命令可用（`01`/`03` smoke 通过，`02`/`04` 离线 run 通过；`02`/`04` `plan` 命令退出码 0）
- [x] `README` / `README.zh-CN` 的安装、运行、项目结构一致（补充 uv + pip 兼容、`pyproject.toml` 唯一依赖来源、无 `requirements.txt`、语言模型建议、日志截断说明；修正 resume 示例、CLI 分组、项目结构、重复 License 标题）
- [x] `AGENTS.md` 的阶段、命令和架构边界同步（v1.0 发版准备阶段、已知延后项、§6.1 uv 依赖管理规范、§7 依赖变更检查项；§6/§7 已改为 `tests/` 纳入 Git 的规范，§0 已同步 §6.8.9 验收与当前优先级）
- [x] 用户文档校验方向说明（`README.zh-CN.md`、`README.md`、`docs/user-guide.zh-CN.md`、`docs/configuration.zh-CN.md`、`docs/user-faq.zh-CN.md`、`docs/manual-review.zh-CN.md`、`docs/validation-guide.zh-CN.md`）已同步；默认同语言报告组合（AKShare + A 股 → 中文；Yahoo + 美股 → 英文 `--lang en-US`；不推荐跨语言）
- [x] 项目状态文档（`docs/README.md`、`docs/analysis-roadmap.zh-CN.md`、`docs/test-reports/README.md`、`docs/test-reports/v1.0/README.md`、`docs/test-reports/v1.0/data-refs-direction/README.md`）已同步至 2026-12-29 状态

## 4. 发版说明

- [x] 中英文 release notes 成对存在（`docs/release-notes/1.0.0.md` / `1.0.0.zh-CN.md` 正式版；索引 `docs/release-notes/README.md`）
- [x] 章节、统计口径、命令和数字一致（2026-12-29 已按发版提交 `8bf5004` 刷新并双语对齐：基线 `0.4.0` `e024875` → `8bf5004` 已提交范围 85 commits / 337 files / +59,044 −1,782；增删含 §6.8.9 代码/测试、东财客户端、发版文档、`tests/` 与仓库内测试报告；双语章节与数字已核对）
- [x] 已补齐 Round 11（13/13 美股 NVIDIA `en-US`）、Round 12（9/9 A 股 Qwen/混元/deepseek `zh-CN`）、Round 13（10/10：5 旧 + 5 新；A 股 `zh-CN` 5 + 美股 `en-US` 5；BUG-R13-001..021，20 fixed_verified / 1 open observation）、§6.8.9 校验方向调整、派生求值器 `derived_refs.py`、`_em_client.py` 东财直连、`curl-cffi>=0.17.1` 依赖、流式传输与 `request_timeout=600s` 默认值、`tests/` 规范化纳入 Git
- [x] 明确预览版/正式版状态（正式发布 `1.0.0`；tag 与 GitHub Release 待用户确认后创建）
- [x] 已知限制与 roadmap 延后项一致（HK unsupported、`narrative_amount_scale` 启发式、metric-aware、V-004 区间 schema、period 绑定缺口、§6.7 报告数值审核、§6.9 发版后校验机制重构、§6.8.9 非阻断观察项、AKShare 备用源、A 股数据覆盖、流式传输与超时默认值、`tests/` 纳入 Git 的边界等）
- [x] 迁移/配置变更说明完整（如 V-005 `confirmed` + `allow_unverified`、RM `max_rounds` 默认 1→2、修订记录默认开启、run 锁、日志本地化、uv/pip 安装）
- [x] release body 使用英文，附中文说明链接（英文版顶部中文导航与文内链接使用 GitHub 绝对 URL；GitHub Release body 使用 `docs/release-notes/1.0.0.md` 全文，已修正相对链接 404）

## 5. 发布流程

- [x] 文件落盘并人工预览（`docs/release-notes/1.0.0.md` / `.zh-CN.md` 全文审阅）
- [x] 打 tag（`v1.0.0`，正式版不加 `--prerelease`）
- [x] 创建 GitHub Release（正式版，不加 `--prerelease`）
- [x] 发布后核对 tag、Release body、文档链接和安装命令
- [x] 记录发布结果和后续修复计划（见下方“发布结果”）

## 发布结果（2026-12-31）

- `v1.0.0` tag 已打在发布提交上并推送到 `origin`；正式 GitHub Release 已发布（非 prerelease，Latest）
- Release body 使用 `docs/release-notes/1.0.0.md`（英文全文，顶部含中文导航链接）
- Release 链接：https://github.com/hotwind2015/tradingagents_next/releases/tag/v1.0.0
- 后续计划：按 `docs/analysis-roadmap.zh-CN.md` §6.9 启动校验机制重构与 validation rule 框架整合专项；v1.x 处理已知限制（HK 提前中止、§6.7 报告数值审核、§6.8.8 单位分域注册表、AKShare 备用源、A 股数据覆盖等）

## 当前已知状态（2026-12-31）

- §6.8.9 校验方向调整（直接引用绑定证据、派生计算严格校验）已验收通过：BUG-DRD-001..012 全部 `fixed_verified`，四只全新真实 run 报告审计通过；用户文档已同步
- Round 13（2026-12-29~30）10 只（5 旧 + 5 新；A 股 `zh-CN` 5 + 美股 `en-US` 5）默认阻断下 10/10 passed；BUG-R13-001..021 中 20 个 `fixed_verified`、BUG-R13-009 `open` observation（归 §6.9）；0 豁免、未用 `--allow-unverified`；修复覆盖 `data_refs.py`/`derived_refs.py`/`record_dates.py`/`adjustments.py`/`report/validation.py`、i18n 与 `tests/`（全量 pytest 654 passed、flow selftest 11/11、i18n 755/755）
- Round 11（NVIDIA 美股 `en-US`）13/13 通过；Round 12（Qwen/混元/deepseek A 股 `zh-CN`）9/9 通过；BUG-R11-001..003、BUG-R12-001..004、BUG-R13-001..021（除 009）均已修复
- `tests/` 已规范化并纳入 Git：原 `tests/` 归档到 `.planning/archive/tests-pre-normalization-20261229/`；主仓库 `tests/` 为语义命名 pytest 测试集；`.gitignore` 取消 `tests/` 整目录忽略；`pyproject.toml` 新增 `[tool.pytest.ini_options]`
- 东财直连客户端 `tradingagents/providers/akshare/_em_client.py`（`curl_cffi`）及 `kline.py` / `news.py` / `fundamentals.py` 适配、`curl-cffi>=0.17.1` 依赖已随发版提交 `8bf5004` 提交
- i18n parity 755/755；`docs/README.md`、`docs/analysis-roadmap.zh-CN.md`、`AGENTS.md`、`docs/test-reports/v1.0/README.md`、`docs/release-notes/*` 已同步到 2026-12-31 状态
- 发版后重点攻坚专项已写入路线图 §6.9（校验机制重新抽象 + validation rule 框架整合）；BUG-R13-009（`units.yaml` ratio 维度 / 派生无量纲）并入 §6.9 单位子系统
- 全流程分析 skill `full-run` 已落地（`skills/full-run/`，2026-12-31；默认确认门禁 + `--auto-apply` 仅应用无歧义修订）；`v1.0.0` tag 与 GitHub Release 待用户确认
- 待办（观察，非阻断）：英文报告模板免责声明硬编码中文、`走低/走高` 及英文方向词、`计算方式` 派生标记、300308 表格行 `元/股` 裸数字路径（见 `docs/test-reports/v1.0/data-refs-direction/README.md`）；Round 13 遗留观察（单位字面归一缺口、派生区间期间月份粒度、`fields.` 路径前缀容错、提示词可加强项等，见 `docs/test-reports/v1.0/round-13/README.md` §6.4）

## 历史状态（2026-12-19）

- 真实 run 测试矩阵 Round 01–08 已完成并通过（Round 01–04 核心/交叉语言，Round 05 V-005，Round 06 代码检查 + ORCL，Round 07 i18n 日志复查，Round 08 XOM 新标的），0 open bug；详见 [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md)
- Round 09（ORCL 提示词数值规则加固效果验证）因网络中断（Connection error）停止，非程序 bug；用户 2026-12-19 决定放弃本次 run（不续跑、不标记通过），run `20261218_084016_af7fa7` 保留在 `runs/` 供复盘；Round 01–08 发版门禁不受影响
- 已提交 flow status、selftest、skills、AKShare 快照增强和 v1.0 用户文档
- T1 校验/报告专项代码完成：`config/validation/units.yaml`、引用解析（范围/斜杠/占位符人工复核）、`report_numeric_scale` details/fixes、`validation --suggest-corrections` 规则文本建议、阈值引用 `partial`、报告/叙事 10x 规则误报修复
- `selftest --suite flow`：全部场景通过（2026-12-18 文档 session 复核：all 9 scenario(s) passed）
- examples 01-04 已提供；01/03 smoke 通过，02/04 离线 run 通过
- 定向测试（evidence/validation/cli/run/report/providers）：190 passed；Round 05 120 passed；Round 06/07 254 passed；Round 08 followup4 303 passed + parity 718/718 + 9 模板 × zh/en 渲染成功
- 新增 `derived-value-audit` skill：确定性派生值审计 + LLM 解释 + 候选修正文件 + dry-run，必须用户确认
- 新增 `report-finalize-triage` skill：最终报告文本型校验修正 + 候选 draft 修正文件 + dry-run，必须用户确认
- 新增 `skills/run-audit/scripts/assess_resume.py`：resume 闸门，数据不可用/blocking override 时拒绝 resume
- 最终报告新增“附：报告修订记录”表格，由代码生成；`roles.report_generator.args.include_adjustment_log` 默认 true，可关闭
- V-005 逐项人工确认豁免已实现（`confirmed: true` + `allow_unverified: true`，`ref_after` 快照、`exempted`、角色状态 `partial`）
- i18n 输出一致性专项（§2.2）代码与审计文档 `docs/i18n-output-audit.zh-CN.md` 已由代码 session 提交并在 Round 06/07/08 验证；§2.2 已由主 session 于 2026-12-19 确认勾选
- 文档与发版说明（2026-12-18 文档 session 起草，2026-12-19 主 session 正式化）：README 双语、user-guide/FAQ/configuration、plugin-development 双语、examples/README、docs/README、AGENTS.md、flow-architecture、analysis-roadmap 已同步；补充 uv 依赖管理文档与规则、中英文模型语言建议、README LLM 配置核对、运行日志截断说明；`docs/release-notes/1.0.0.md` / `1.0.0.zh-CN.md` 正式版发版说明与 `docs/release-notes/README.md` 索引已落盘
- 本轮 T1 校验/报告代码与 `derived-value-audit` skill 已按批次提交
- v1.0 范围冻结：`units.yaml` 保持内置配置，不暴露用户/插件覆盖；不做规则 options/新规则族；发版前只修测试发现的现有规则逻辑问题
- 尚未完成：创建 `v1.0` 分支、打 `v1.0.0` tag、创建正式 GitHub Release（英文 release body + 中文导航，不加 `--prerelease`）
- 2026-12-19 修复提交：`130fa8c`（followup5 V-011/V-012 全局语言注册表 + 报告草稿漂移检查）、`07f3f8b`（followup6 V-006/V-014 记录列表读取降序/日期覆盖/`records_date_range`）；离线复核 50 + 191 passed，i18n parity 720/720
- Round 10 合并测试通过（`2c648a3` 测试报告）：阶段 A 离线 65/65 + 定向 pytest 307 passed（专项 39）；阶段 B AMZN `en-US` run `20261219_120121_3daf43` 经 3 项无歧义 `adjust --file` 修订（无豁免）后 resume 完成，报告英文、PM attempt 1 approved、`validate_report` 0 errors、审计 78/78；0 程序 bug
- 待办（2026-12-19 观察，留 v1.x）：resume 补齐证据时序（ev-0029 已补但缓存角色未读，报告仍称 Reddit 不可用）、`report_generator` 内部短摘要 `narrative` 硬编码中文（不进最终报告/日志）
- 待办（2026-12-18 用户补充）：多语言输出一致性专项（i18n）——见 §2.2；不改变程序逻辑，只统一 CLI/异常/日志中的用户可见文案，安排在 Round 05 测试完成后、正式发版准备阶段实施
- 本地 `.env` 已为 `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认拦截开启），发版前复核未被改成 `0`
