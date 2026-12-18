# v1.0 发版检查清单

> 状态：准备中。产品功能冻结，按本清单完成质量、文档、示例和发版核验。

## 1. 代码与版本

- [ ] 确定正式版本号（建议 `v1.0.0`）
- [ ] `pyproject.toml` 版本号与 tag 一致
- [ ] 工作区干净，无未提交的临时文件
- [ ] `.env` 不含 `TRADINGAGENTS_VALIDATION_BLOCKING=0`
- [ ] 无真实 API Key、cookie、私有数据进入仓库
- [ ] `git ls-files` 中无本地工作稿：`git ls-files | Select-String -Pattern '(^|/)plan[^/]*\.md$|^\.planning/'` 输出为空

## 2. 质量验证

- [ ] `tradingagents selftest --suite flow` 全绿
- [ ] `tradingagents status` 在成功 run 和失败 run 上输出正确
- [ ] `examples/01_minimal_provider/smoke.py` 通过
- [ ] `examples/03_validation_rule/smoke.py` 通过
- [ ] `examples/02_custom_role` 离线 run 通过
- [ ] `examples/04_full_team_simple` 离线 run 通过
- [ ] 至少 2 个美股真实 run 完成，或有明确失败/修正路径
- [ ] 至少 2 个 A 股真实 run 完成，或有明确失败/修正路径
- [ ] 至少 1 个英文报告真实 run（`--lang en-US`）完成，数值、单位、引用和必需披露项通过校验
- [ ] 测试环境已记录：OpenCode client/server、测试/实现 session、模型、Python/OS、commit、配置、数据源、`TRADINGAGENTS_VALIDATION_BLOCKING`
- [ ] `docs/test-reports/v1.0/README.md` 已汇总三轮矩阵、bug 状态和结论，可被 release notes 引用
- [ ] 英文报告抽查金额量级、单位拼写、`ev-XXXX` 引用格式和章节完整性
- [ ] 英文报告章节标题使用英文、披露项使用可接受英文表述（如 `Analytical Stance` / `Analysis Tendency`），不出现中英混排标题
- [ ] 中文报告已覆盖的数值/引用规则，在英文报告上复核一次（英文输出不是免检项）
- [ ] `deep` 档位使用建议中的旗舰/次旗舰模型；已知数值稳定性较弱的模型未用于 Reporter
- [ ] 默认阻断模式下没有未处理的高影响校验/报告错误

### 2.1 T1 专项验证

- [ ] `config/validation/units.yaml` 缺失或格式错误时回退内置常量（临时改名验证后恢复）
- [ ] 单位维度提示、阈值边界、周期 quote 在 `zh-CN` / `en-US` 下文案正确
- [ ] 美股 USD 金额单位（`美元` / `亿美元` / `万亿美元` / `billion` / `trillion`）被识别；quote 与 report 10x 差异生成 `value_scale_mismatch` 建议
- [ ] 引用范围/斜杠简写正常展开；`ev-abc` 为硬错误；`ev-XXXX` 进入 `validation.manual_review`
- [ ] `report_numeric_scale` 的 details/fixes 与 `validation --suggest-corrections` 报告段可用
- [ ] `narrative_amount_scale` 对宏观裸数值和“非/修正为”纠错语境不误报
- [ ] 降序 CSV（AKShare 财报）`get_evidence_fields` 返回最新期间，`csv_row_selection=latest_by_period`
- [ ] `holders` / `transactions` 等 JSON 列表返回最新期间，`records_row_selection` 正确
- [ ] `derived-value-audit` skill 在示例 run 上生成审计和候选修正文件，`adjust --dry-run` 通过
- [ ] `report-finalize-triage` skill 在失败的 report attempt 上生成文本型 draft 修正文件，`adjust --dry-run` 通过
- [ ] run 执行期间 `adjust` 被进程锁拒绝；停止后可正常修正并失效下游缓存
- [ ] skills 在必需证据缺失/为空时拒绝 resume；检测到 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 时拒绝 resume
- [ ] HK/Yahoo 等数据不全标的不会循环 resume，报告缺失类型并给出 provider/unsupported 结论
- [ ] 最终报告追加修订记录表格，系统/人工分类正确；`include_adjustment_log=false` 时不追加
- [ ] 修订记录附录不触发引用/数字/禁用词校验；`report/adjustment_log.md` 与 `report_review.json.adjustment_log` 一致
- [ ] 至少一个包含阈值引用或引用占位符的真实 run 完成人工复核并定稿

### 2.2 多语言输出一致性（i18n）

- [ ] CLI 帮助、错误、状态和用户可见提示统一通过 `i18n.t()`；CLI 命令显式传入 `i18n`，不在命令内部调用 `get_i18n()`；库层按现有模块模式使用 `get_i18n().t()` / 注入的 `i18n.t()`
- [ ] CLI 捕获并展示的异常文案（`ValueError` / `RuntimeError` / `DataFetchError` 等）和运行日志（`logger.info/warning/error`）中的用户可见文案走 i18n key；内部调试异常、第三方库日志不强制
- [ ] 重点审计 `tradingagents/run/adjustments.py`（含 `apply_adjustment_file` 的 `allow_unverified` / `confirmed` 校验异常）、`tradingagents/cli/commands/*`、`tradingagents/run/*`、`tradingagents/roles/*`、`tradingagents/evidence/*` 的异常与日志文案
- [ ] `i18n/zh-CN.yaml` 与 `i18n/en-US.yaml` key 一致、叶子均为字符串、格式化占位符一致；无 raw key 泄漏；`Missing translation key` 不出现在正常运行日志中
- [ ] 只统一文案：不改变异常类型、错误语义、退出码、校验逻辑和默认阻断策略
- [ ] 分别用 `--lang zh-CN` 与 `--lang en-US` 触发关键错误/警告路径，抽查终端输出和 `run.log` 文案一致
- [ ] 如已有测试断言异常文案，同步更新；新增或修改 key 的测试通过

## 3. 文档

- [ ] 用户文档：`user-guide` / `manual-review` / `configuration` / `user-faq`
- [ ] `skills.zh-CN.md` 与 `skills/README.md` 一致
- [ ] 开发文档：`plugin-development` / `flow-architecture` / `validation-guide` / `analysis-roadmap`
- [ ] 开发文档中的命令、配置和插件 API 与 v1.0 一致
- [ ] `examples/README.md` 的版本说明和运行命令可用
- [ ] `README` / `README.zh-CN` 的安装、运行、项目结构一致
- [ ] `AGENTS.md` 的阶段、命令和架构边界同步

## 4. 发版说明

- [ ] 中英文 release notes 成对存在
- [ ] 章节、统计口径、命令和数字一致
- [ ] 明确预览版/正式版状态
- [ ] 已知限制与 roadmap 延后项一致
- [ ] 迁移/配置变更说明完整（如 `.j2` 移除、配置键变化）
- [ ] release body 使用英文，附中文说明链接

## 5. 发布流程

- [ ] 文件落盘并人工预览
- [ ] 打 tag
- [ ] 创建 GitHub Release（预览版加 `--prerelease`）
- [ ] 发布后核对 tag、Release body、文档链接和安装命令
- [ ] 记录发布结果和后续修复计划

## 当前已知状态（2026-12-12）

- 已提交 flow status、selftest、skills、AKShare 快照增强和 v1.0 用户文档
- T1 校验/报告专项代码完成：`config/validation/units.yaml`、引用解析（范围/斜杠/占位符人工复核）、`report_numeric_scale` details/fixes、`validation --suggest-corrections` 规则文本建议、阈值引用 `partial`、报告/叙事 10x 规则误报修复
- `selftest --suite flow`：全部场景通过
- examples 01-04 已提供；01/03 smoke 通过，02/04 离线 run 通过
- 定向测试（evidence/validation/cli/run/report/providers）：190 passed
- 新增 `derived-value-audit` skill：确定性派生值审计 + LLM 解释 + 候选修正文件 + dry-run，必须用户确认
- 新增 `report-finalize-triage` skill：最终报告文本型校验修正 + 候选 draft 修正文件 + dry-run，必须用户确认
- 新增 `skills/run-audit/scripts/assess_resume.py`：resume 闸门，数据不可用/blocking override 时拒绝 resume
- 最终报告新增“附：报告修订记录”表格，由代码生成；`roles.report_generator.args.include_adjustment_log` 默认 true，可关闭
- 本轮 T1 校验/报告代码与 `derived-value-audit` skill 已按批次提交
- v1.0 范围冻结：`units.yaml` 保持内置配置，不暴露用户/插件覆盖；不做规则 options/新规则族；发版前只修测试发现的现有规则逻辑问题
- 尚未完成：正式版本号、默认阻断真实 run 矩阵（含 `--lang en-US`）、T2 是否进入 v1.0 的评估、双语 v1.0 release notes、tag
- 待办（2026-12-18 用户补充）：多语言输出一致性专项（i18n）——见 §2.2；不改变程序逻辑，只统一 CLI/异常/日志中的用户可见文案，安排在 Round 05 测试完成后、正式发版准备阶段实施
- 本地 `.env` 已为 `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认拦截开启），发版前复核未被改成 `0`
