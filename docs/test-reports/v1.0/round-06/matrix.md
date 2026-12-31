# v1.0 Round 06 测试矩阵（发版前代码检查 + 重新跑 ORCL）

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked`。

| ID | Type | Ticker | Lang | Run ID / Input | Status | Bugs | Evidence |
|---|---|---|---|---|---|---|---|
| R06-A1 | diff 审阅 | - | - | 31 文件 / +762 -221 | passed | - | 仅文案来源迁移，语义/门禁/格式不变 |
| R06-A2 | i18n 一致性 + CLI 抽查 | - | zh/en | i18n_audit.py + cli_spotcheck.py | passed | - | 669/669 key、8 例 CLI、退出码一致 |
| R06-A3 | py_compile + pytest | - | - | 27 py + 目标套件 | passed | - | py_compile 全过；254 passed |
| R06-A4 | 豁免行展示专项 | - | zh/en | test_adjustment_log.py | passed | - | 12 passed；原值仅一次 + 未修改文案 |
| R06-B1 | 新 ORCL run 端到端 | ORCL | zh-CN | `20261218_025451_bd7d07` | passed | - | 3 项 adjust + resume 2 成功，attempt 2 approved |
| R06-B2 | 最终报告 + 豁免行核查 | ORCL | zh-CN | `ORCL_default_zh-CN_20261218_025451_bd7d07.md` | passed | - | 豁免行/产物一致性/旧 run 未变全通过 |

## 进度

- A 部分：4 / 4 passed
- B 部分：2 / 2 passed
- bug：0 open / 0 fixed

## 执行日志

- R06-A1（通过）：31 文件 diff 审阅完成，全部文案本地化；豁免行展示修正符合用户追加要求。
- R06-A2（通过）：i18n 双 catalog 669 key 全一致、0 泄漏/类型/占位符问题、391 源码引用全解析；CLI 8 例双语言退出码语义一致。
- R06-A3（通过）：py_compile 27 文件全过；pytest 目标套件 254 passed。
- R06-A4（通过）：test_adjustment_log.py 12 passed；豁免行双语言断言通过，3 份 docs 一致。
- R06-B1：新 ORCL run `20261218_025451_bd7d07` 已启动
  （`--ticker ORCL --config config/default.yaml --lang zh-CN --set models.deep.request_timeout=600`），
  exit=1，在 analysts 阶段被 data_refs 阻断，未进入下游。证据采集正常（stocktwits 403 为
  可选缺口，跳过落盘，非阻断）。
- R06-B1 3 个新 rejected（均非 Round 05 已确认事实，按约束暂停交接，不自动修正/豁免）：
  1. `sentiment_analyst dr-09` `reddit_subreddits_covered`=3.0 subreddits，`value_not_found`，
     quote `subreddits: ["wallstreetbets", "stocks", "investing"]`，ev-0028 原文确有 3 项列表——
     新 metric + value_not_found（机器无法从列表解析数量）。
  2. `news_analyst dr-10` `Oracle 云回单总额`=638 亿美元，`value_scale_mismatch`，
     quote `$638 billion backlog`，原文 `$638 billion` = 6380 亿美元，report 少一个 0——
     新 metric + 新失败类型。
  3. `news_analyst dr-11` `OpenAI 相关订单金额`=300 亿美元，`value_scale_mismatch`，
     quote `$300 billion OpenAI deal`，原文 `$300 billion` = 3000 亿美元——新 metric + 新失败类型。
  同 run 无单独 suggestions.json（建议在 rejected 条目内联）。已发 `[TEST_PAUSED]`
  （handoff `ho-20261218-r06-dr09-dr10-dr11`）请求用户确认。
- R06-B1 用户确认（handoff `ho-20261218-r06-dr09-dr10-dr11`，"全部按建议处理"）：
  `adjust --file`（`round06_adjust.json`）dry-run + 应用成功 3 项：dr-10 value 638→6380、
  dr-11 value 300→3000（证据支持的常规修正，ev-0027）、dr-09 逐项人工确认豁免
  （confirmed+allow_unverified，value=3.0，ev-0028，理由 3 项 subreddits）。
  news_analyst core_signals 已含"6380 亿美元"（无需改 narrative），"300 亿美元 FCF"为
  另一事实（不在范围）。validation 全局：所有角色 rejected=0，sentiment_analyst
  exempted=1（dr-09）；assess_resume resume_allowed=true / blocked_roles=[] /
  blocking=1(unsafe=false) / analysis_impact_issues=[]。stocktwits 403 为可选缺口
  （非阻断，报告需披露）。已启动 resume（默认阻断，zh-CN，timeout=600）。
- R06-B1 resume 第 1 次：exit=1，analysts/research_manager/trader/risk_manager/report_generator
  草稿全部完成（缓存），PM review 阶段失败：`literal replacement #6 is missing non-empty
  new text`（模型生成的字面替换第 6 条 new 为空，一次格式修复后仍失败）。attempt 001
  review history status=failed / verdict=null，无有效审核缓存，resume 会重跑 PM review。
  这是模型侧输出格式问题，平台正确拒绝并显式失败（符合规范），非程序 bug、非 data_refs/
  豁免问题，分析师输出与豁免状态不受影响。重试 resume。
- R06-B1 resume 第 2 次：exit=0，PM review attempt 2（rr-0002）通过：verdict=approved /
  validation.after=[] / adjustment_log count=4。最终报告
  `report/ORCL_default_zh-CN_20261218_025451_bd7d07.md`（20498 bytes）。
- R06-B2 最终核查（`tests/manual/round-06/final_verification.txt`，全部通过）：
  - review_history attempt 1 failed / attempt 2 passed；final.sha256 与磁盘实际文件一致。
  - 产物一致性：`full_sha256=1bd1102b...` 三处一致（report_review.adjustment_log、
    review_history.final、磁盘实际文件）；`body_sha256=0e9cea7c...` =
    `strip_adjustment_log(final).rstrip()`，两处一致。
  - 豁免行展示：附录恰 1 行 `人工确认豁免`（dr-09），原内容=`3.0 subreddits`（原值仅一次），
    修订后内容=`未修改（保留原值）`，修订原因保留原拒绝 `value_not_found` 与人工理由；
    `adjustment_log.md` 同步一致。注：Round 05 的 24.4 billion USD / 5.0 个 为新 run 未复现的
    事实（本次模型未生成对应错误引用），新展示行为另由 A4 单测（12 passed）充分覆盖。
  - 全部角色 data_refs rejected=0（sentiment_analyst exempted=1，dr-09）；全局 validation
    exit=0，report attempt 2 passed，stocktwits 403 作为可选缺口已在报告披露。
  - 旧 run `20261217_143746_6b34b4` 6 个基线文件 SHA 全部匹配（大小写不敏感复核），mtime
    均早于新 run 启动时间，确认 Round 06 全程未触碰旧 run。
