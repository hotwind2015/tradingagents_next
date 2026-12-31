# v1.0 Round 05 测试矩阵（V-005 逐项人工确认豁免专项）

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。本轮只验证 V-005 豁免链路，不扩新标的。

| ID | Type | Ticker | Lang | Config | Run ID / Input | Status | Bugs | Evidence |
|---|---|---|---|---|---|---|---|---|
| R05-EX-01 | 真实 run 端到端 | ORCL | zh-CN | `config/default.yaml` | `20261217_143746_6b34b4` | passed | - | 豁免状态 → resume → 最终报告附录 |
| R05-EX-02 | 独立测试复核 | - | - | - | 定向 pytest 套件 | passed | - | 120 passed（测试侧独立复核） |

## 进度

- 真实 run 验证：1 / 1
- 定向测试复核：1 / 1
- bug：0 open / 0 fixed

## 备注

- 目标 run `runs/20261217_143746_6b34b4` 已由实现侧写入两条逐项豁免
  （`r10` → `adj-0001`，`r17` → `adj-0002`）；测试侧从当前状态核查并 resume，
  不要重复 adjust。
- 严格串行、默认阻断、resume 加 `--set models.deep.request_timeout=600`。
- 下游如需新的逐项人工豁免，必须发 `[TEST_PAUSED]` 等待用户确认。

## 执行日志

- R05-EX-01 3.1 只读核查（通过）：`validation --role sentiment_analyst` 显示
  `partial（verified 17，partial 2，rejected 0，exempted 2）`，r10/r17 两条
  `value_not_found` 人工确认豁免（adj-0001/adj-0002 + 人工理由）；
  `outputs/sentiment_analyst.json` 的 exempted 两条含 failure_kind/adj_id/
  confirmed/source=file/author=user/exemption_reason，`manual_adjustments` 两条含
  `confirmed=true`/`allow_unverified=true`/`ref_after` 完整快照/`original_rejection`/
  `status=manual_override`，3 条 data_refs rule issue 均 blocking=false。
  `assess_resume.py`：`resume_allowed=true`、`blocked_roles=[]`、
  `next_action=run_analysts`、blocking=1(unsafe=false)、29 条证据必需类型齐全。
  `.env` 保持 `TRADINGAGENTS_VALIDATION_BLOCKING=1`。
- R05-EX-01 3.2 resume（第 1 次，瞬时连接错误）：4 个基础分析师缓存命中
  （sentiment 含 V-005 豁免），research_manager 首次真实运行，在辩论阶段
  `RESEARCH_MANAGER[LLM] request #2 failed after 340.1s: Connection error`，
  exit=1，research_manager 输出未落盘。这是瞬时 LLM 连接错误，非数据/V-005/
  校验问题；run.log 连接错误计数=1（未达连续 3 次暂停阈值）。豁免状态不受影响，
  重试安全。已记录并重试。
- R05-EX-01 3.2 resume（第 2 次，新的 data_refs rejected）：research_manager 跑通
  辩论后 validation rejected：`dr51`「为 OpenAI 承诺建设的数据中心站点数」
  `value_not_found`（英文数词 "five" 无法被机器解析为数字 5），下游阻断。
  该 dr51 与 sentiment_analyst 已豁免的 r17 是同一事实（同 metric/value=5.0/
  quote "five data-center sites"/证据 ev-0028/失败类型），属 V-005 人工确认
  豁免范畴。`--suggest-corrections` 将其归入 manual_review（allow_unverified=false），
  无法自动修正。另有 3 条 narrative_amount_scale（505亿→50.5亿）为 requires_confirmation
  的 warning（blocking=false），不阻断。
  依规则：需 allow_unverified 的新 rejected 必须停止并发 `[TEST_PAUSED]` 等用户确认，
  不得自动豁免。已发 `[TEST_PAUSED]`（handoff ho-2026...-dr51），等待用户确认。
- R05-EX-01 3.2 resume（第 3 次）：用户确认豁免 dr51 后，`adjust --file`
  （`exempt_dr51.json`，confirmed=true + allow_unverified=true, value=5.0,
  ev-0028, 理由 five=5 与 r17 同事实）dry-run + 应用成功。research_manager
  status=partial / verified=26 / partial=24 / rejected=0 / exempted=1 /
  downstream_allowed=true，dr51 由 adj-0001 人工确认豁免。assess_resume
  resume_allowed=true / blocked_roles=[]。已启动 resume（默认阻断，zh-CN）。
- R05-EX-01 3.2 resume（第 3 次）结果：exit=0，全流程完成（4 基础分析师缓存
  命中 → research_manager 缓存 → trader → risk_manager → report_generator →
  finalize，`执行成功`）。PM review attempt 1 `approved` / validation=passed /
  validation.after=[]；9 角色全部 rejected=0、downstream_allowed=true。
- R05-EX-01 3.3 最终报告与附录核查（通过）：
  最终报告 `report/ORCL_default_zh-CN_20261217_143746_6b34b4.md`（24428 bytes，
  sha256 5de19661…）存在且正文校验通过（CJK 4542、7 个中文章节标题、63 bracketed
  引用、含披露项）。附录 `<!-- adjustment-log:start/end -->` 各 1，含 3 条
  「人工确认豁免」（sentiment_analyst r10/r17、research_manager dr51），即使
  old==new 仍保留，显示原拒绝 value_not_found 与人工理由。`adjustment_log.md`
  与 report_review.adjustment_log.count=3 一致、full_sha256 与报告匹配。正文剥离
  附录后无旧值/证据 ID 误报。全局 validation：三角色豁免状态正确
  （sentiment exempted=2、research exempted=1），所有角色 rejected=0。
- R05-EX-01 判为通过。连接错误累计 1/3（仅第 1 次 resume 的瞬时连接错误），
  未达暂停阈值；dr51 新 rejected 按规则经用户确认后豁免，未自动豁免、未用 bypass。
- R05-EX-02 独立复核（通过）：`.venv/Scripts/python.exe -m pytest -q` 运行
  `test_adjustments.py`/`test_validation_command.py`/`test_adjust_command.py`/
  `test_adjustment_log.py`/`test_data_refs.py`/`tests/validation` → **120 passed**
  （5.87s），测试侧独立复核与实现侧基线一致。
