# v1.0 Round 10 测试矩阵（followup5 + followup6 合并测试）

> 状态图例：`pending` / `running` / `passed` / `failed` / `paused` / `blocked` / `abandoned`。

| ID | Type | Scope | Status | Bugs | Evidence |
|---|---|---|---|---|---|
| R10-1 | 基线 / diff 核对 | `130fa8c`（14 文件）+ `07f3f8b`（4 文件） | passed | - | 仅预期文件；测试时 HEAD `e2f845b`（仅 release notes/checklist）；工作区干净 |
| R10-2 | 语言注册表 | 别名归一 / 未知语言 / CLI exit 2 / 提示词 system+user / 文件名+HTML lang | passed | - | `phase_a_verify.txt`：注册表与提示词检查全 PASS；`cli_help_lang_check.txt` 双语帮助 |
| R10-3 | 报告草稿漂移告警 | `report_generator.fields.draft_report`；warning-only | passed | - | 中文草稿+en-US 告警；英文草稿+短中文 narrative 不误报；非 Reporter 仍查 narrative；不改输出 |
| R10-4 | 记录列表读取排序 | `get_evidence` 降序 / raw 不变 | passed | - | akshare `截至日期`、yfinance `Start Date`、通用 `date` 均最新在前；raw 字节一致 |
| R10-5 | 字段提取范围 | `get_evidence_fields` 单/多字段/批量 + `records_date_range` | passed | - | 最新在前、`by_field` 与合并顶层范围、批量每条范围均正确 |
| R10-6 | indexer 覆盖范围 | `_coverage` 记录列表日期键 + 显式优先 + list_evidence 展示 | passed | - | `2004-04-12..2026-09-30`、`2025-05-21..2026-12-01`；显式日期不被覆盖 |
| R10-7 | i18n / 语法 / pytest | parity 720/720；py_compile 14；定向 pytest | passed | - | `i18n_parity.txt` PASS；`py_compile.txt` 14/14；`pytest_targeted.txt` 307 passed；`pytest_followup56.txt` 39 passed |
| R10-8 | 真实 run（AMZN en-US） | 首次 run `20261219_120121_3daf43`；exit=1 / 819.1s | passed | - | 4 分析师完成；`sentiment_analyst` dr-06 rejected 阻断下游（默认阻断按设计生效）；stdout `AMZN_en-US.stdout.log` |
| R10-9 | dr-06 adjust + resume | 3 项证据无歧义 `adjust --file`；resume1 exit=0 | passed | - | dr-06 补 formula/inputs + unit→`%`（无 allow_unverified/无豁免，status=applied）；resume1 1695.8s exit=0；审计 `record_lists_real_run.txt`、`adjust_*` |
| R10-10 | 报告语言与 canonical 落盘 | 正文/章节/披露/文件名/HTML lang/effective_config | passed | - | `analyze_phase_b.txt` 78/78 PASS；正文 0 CJK、35 英文标题、1–7 章+附录；`AMZN_default_en-US_*.md/.html`，`<html lang="en-US">`；`fields.output.lang.value=en-US`；PM attempt 1 approved/passed、validations [] |
| R10-11 | 记录最新与范围（真实证据） | 真实 run 11 个记录列表、日期键、coverage、raw 不变；报告最新/覆盖断言对比 ev | passed | - | ev-0005/0006/0007–0013/0025/0027：工具最新在前、`records_date_range`、raw 字节一致；coverage 契约通过（显式请求窗口 vs 内容范围见观察）；报告断言与证据一致（Q3 2026 / 2026-12-18 / 2026-12-19） |
| R10-12 | 报告与索引 | README/matrix/v1.0 README；session-bridge | passed | - | 本文件与 `round-10/README.md`、`docs/test-reports/v1.0/README.md` 已更新；最终交接已发主 session；未 commit/push/tag |

## 进度

- R10-1 ~ R10-12 全部 passed。
- bug：0 open / 0 程序 bug；非阻断观察 2 项（resume 补齐 `ev-0029` 未被引用/报告仍写 Reddit unavailable；`report_generator.json.narrative` 硬编码中文短摘要）+ 2 项已知/测试数据说明（V-016 请求窗口 vs 内容范围；adjust reason 中文进入附录），交主 session 判断。

## 执行日志

- R10-1（通过）：基线确认 `130fa8c` + `07f3f8b` 为最新代码提交，diff 18 文件均属 followup5/6 范围；测试前主 session `e2f845b` 仅更新 release notes/checklist；工作区干净，blocking=1。
- R10-2（通过）：`verify_phase_a.py` 中语言注册表/CLI/提示词/文件名检查全部 PASS；`--lang fr-FR` 全局与子命令位置均 exit 2；`en_US`/`zh_CN` 报告与分析师提示词 system/user 正确渲染 `English`/`简体中文`；报告文件名与 HTML lang 使用 canonical 码。
- R10-3（通过）：`draft_report` 中文草稿对 `en-US` 触发 `run.report_draft_language_drift` warning，短中文 narrative 不误报；warning-only 不改输出、不阻断；非 Reporter 角色仍检查 narrative。
- R10-4/5/6（通过）：临时 run 验证 `get_evidence` 最新在前且 raw 字节不变；`get_evidence_fields` 单/多字段/批量 `records_date_range` 正确；`_coverage`/indexer/list_evidence 推导并展示记录列表日期范围，显式日期优先。
- R10-7（通过）：i18n parity 720/720；py_compile 14/14；定向 pytest 307 passed（排除本地既有缺陷 `tests/report/test_report_generation.py`）；followup5/6 专项 39 passed。
- R10-8（通过/首次阻断预期）：AMZN `--lang en-US` 新 run `20261219_120121_3daf43`，首次 exit=1/819.1s；`sentiment_analyst` dr-06（`stocktwits_bullish_bearish_ratio=70`，unit `% bullish of tagged`，未填 formula/inputs）`unsupported_unit` rejected 阻断下游；其余 3 分析师与 4 分析师输出缓存，run.log 1 条 ERROR 为该门禁日志。
- R10-9（通过）：按证据 ev-0028（bullish=7、bearish=3）将 dr-06 3 项无歧义修订为 `formula='bullish / (bullish + bearish) * 100 = 7 / (7 + 3) * 100 = 70'`、`unit='%'`、`inputs=['bullish=7','bearish=3']`（先 dry-run，`adjust --file`，无 allow_unverified/无豁免）；resume1（1695.8s）复用缓存并从 research_manager 续跑至 finalize，exit=0。
- R10-10（通过）：最终报告 `report/AMZN_default_en-US_20261219_120121_3daf43.md`（sha256 `5e32a1cf…`，规范化 LF 文本）/`.html`（`<html lang="en-US">`）；正文 0 CJK、35 英文标题、1–7 章 + Revision Log 附录、披露齐全；`fields.output.lang={\"value\":\"en-US\",\"source\":\"cli\"}`；PM 4 个 `low/text_only` citation issues 经 3 条 literal replacement 应用 + 1 条 already_satisfied 处理（attempt 1 approved/passed，validation.before/after=[]，`validation_only=false`）；adjustment_log.count=6。
- R10-11（通过）：真实 run 中带记录列表证据（ev-0005、ev-0006、ev-0007–ev-0013、ev-0025、ev-0027）工具读取最新在前且 `records_date_range` 正确、raw 29 文件字节不变；indexer coverage 按契约（显式日期优先，缺失时记录列表推导）；报告 Data Coverage 最新/范围断言与实际证据一致（Q3 2026 / 2026-12-18 / 2026-12-18..19 / macro 2026-12-18）。观察：ev-0025/ev-0027 coverage 采用显式请求窗口而实际文章/交易日更窄（V-016 已记录延后项）；resume 时补齐的 `ev-0029`（2 条 Reddit）未被缓存的 4 分析师读取、报告仍写“Reddit sentiment not available”且未引用 ev-0029；`report_generator.json.narrative` 为硬编码中文短摘要（11 CJK），不进入报告正文/日志。
- R10-12（通过）：`tests/manual/round-10/analyze_phase_b.py` 78/78 PASS；`docs/test-reports/v1.0/round-10/{README.md,matrix.md}`、`docs/test-reports/v1.0/README.md`、任务计划已更新；最终交接已发主 session；0 程序 bug / 0 open bug，未 commit/push/tag。
