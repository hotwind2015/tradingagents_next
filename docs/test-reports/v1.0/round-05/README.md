# v1.0 Round 05 测试计划（V-005 逐项人工确认豁免专项）

> 状态：已完成（2026-12-18）。实现侧完成 V-005 代码、定向测试和 ORCL
> `adjust --file` 验收；测试侧完成真实 run 端到端验证与定向测试独立复核，
> 2/2 passed、0 open bug。本专项只验证“机器无法验证但人工确认正确”的逐项豁免
> 链路；既有校验规则、默认阻断策略和发版门禁保持不变。结论见文末。

## 1. 目标

- 验证逐项人工确认豁免在真实 ORCL run 中的状态、恢复门禁和最终报告披露。
- 验证豁免只解除目标 `data_refs` 阻断，不改变既有校验体系、不绕过其他规则、
  PM 审核和 finalize 校验。
- 独立复核 V-005 定向测试，确认双门槛、快照失效、旧记录不豁免和
  `unknown_evidence` 不可豁免等边界。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-18 |
| OpenCode client / server | 2.5.1 / 2.6.3 |
| 测试 session ID / agent / 模型 | `ses_d7e94a5c7ffeD3RDsnhTAOb4JJ` / `build` / `WorkBuddyBridge/hy4flash-free` |
| 实现 session ID / agent / 模型 | `ses_d81a1b762ffeNdb5lVCjGv44ws` / `build` / `WorkBuddyBridge/deepseek-v4.1-flash` |
| 分析运行模型（quick/deep） | `openai/nvidia/nemotron-3-ultra-550b-a55b`（以 effective_config / run.log 为准） |
| Python / OS | `3.12.9`（`.venv`）/ Windows |
| 配置 | `config/default.yaml`（ORCL 为美股） |
| report preset | `default` |
| 数据源 | yfinance + FRED（美股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1` |
| 运行参数 | resume 建议加 `--set models.deep.request_timeout=600`（仅运行时覆盖，不改默认配置） |
| 工作区状态 | 基于 `develop` @ `d41133f`；含 V-005 未提交改动（代码、i18n、文档、skills） |
| 目标 run | `runs/20261217_143746_6b34b4`（ORCL，zh-CN；实现侧已写入两条豁免） |

## 3. 测试矩阵

见 [`matrix.md`](matrix.md)。

| ID | 类型 | 输入 | 目的 |
|---|---|---|---|
| R05-EX-01 | 真实 run 端到端 | `runs/20261217_143746_6b34b4` | 核验豁免状态、恢复门禁、resume 全流程、最终报告附录披露 |
| R05-EX-02 | 独立测试复核 | 本地定向 pytest 套件 | 复核双门槛、快照失效、旧记录不豁免、`unknown_evidence` 拒绝、附录 `old == new` 披露 |

- 本轮不新增标的，不扩大发版矩阵；只验证 V-005 专项。
- ORCL run 已经过 `adjust --file` 写入两条豁免（`r10` → `adj-0001`、
  `r17` → `adj-0002`），测试侧不要重复 adjust。

## 4. 测试规则

- 严格串行：一次只跑一个标的/run。
- 不使用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；不修改 `.env`。
- run 内数据/引用问题用 `validation`、`adjust`、`resume`；不手改 `outputs/`、
  `report/`、`raw/`。
- 测试侧写入白名单：`docs/test-reports/v1.0/round-05/`、`tests/manual/round-05/`、
  `runs/<run_id>/test_scripts/`；不得修改源码、配置、模板、`AGENTS.md` 或其他文档。
- 下游若出现新的 `data_refs` rejected：仅在证据值明确且无歧义时按授权
  `adjust --file` 修正；若需要逐项人工豁免（`allow_unverified`），停止并通过
  `session-bridge` 发 `[TEST_PAUSED]` 等待用户明确确认，不得自动豁免。
- 发现程序/配置/模板问题：停止，写 bug YAML，通过 `session-bridge` 发
  `[TEST_ISSUE]`，等待 `[PROGRAM_FIXED]` 后再 resume/retest。
- 连续 3 次连接超时暂停本轮，等待用户明确指令后再继续。
- `impact=analysis` 或数据不可用时停止，不循环 resume。
- 不修改已生成的 Round 01–04 run 产物。

## 5. 核查重点（V-005 专项）

- `validation --role sentiment_analyst` 显示 `partial`、`exempted 2`，列出
  `r10`/`r17` 的 `value_not_found`、`adj-0001`/`adj-0002` 和人工理由。
- `outputs/sentiment_analyst.json` 的 `data_ref_validation` 计数和 `exempted`
  结构正确；`manual_adjustments` 保存 `confirmed`、`allow_unverified`、
  `ref_after`、`original_rejection`。
- `assess_resume.py` 返回 `resume_allowed=true`、`blocked_roles=[]`。
- resume 全流程在默认阻断模式下完成；最终报告通过校验。
- 报告末尾“附：报告修订记录”包含两条“人工确认豁免”，显示原拒绝类型和理由
  （即使 `old == new`）。
- 定向 pytest 独立复核通过（重点：文件双门槛、CLI 确认、快照失效、旧记录
  不豁免、`unknown_evidence` 不可豁免、仅目标 ref 生效、`dry_run` 预览、
  附录 `old == new` 披露、validation CLI 展示）。

## 6. 报告与验收

- 轮次目录：`docs/test-reports/v1.0/round-05/`
- 矩阵：`docs/test-reports/v1.0/round-05/matrix.md`
- bug 目录：`docs/test-reports/v1.0/round-05/bugs/`
- 修正输入留档：[`evidence/orcl_exemptions.json`](evidence/orcl_exemptions.json)
- 写入白名单：`docs/test-reports/v1.0/round-05/`、`tests/manual/round-05/`、
  `runs/<run_id>/test_scripts/`

验收标准：

- [x] ORCL run 豁免状态、`validation` 输出、`assess_resume` 结果与预期一致
- [x] ORCL run 在默认阻断模式下完成 resume（analysts → reporter → review → finalize）
- [x] 最终报告通过校验，附录披露“人工确认豁免”及原拒绝类型/理由（实际三条：
      r10/r17/dr51，dr51 为下游新出现、经用户确认后豁免）
- [x] 定向 pytest 独立复核全部通过（120 passed）
- [x] 0 open bug；如有 bug 记录 YAML 并闭环（无程序 bug，无需 bug YAML）
- [x] 结论记录到 `round-05/README.md`、`round-05/matrix.md` 与 `v1.0/README.md`

## 7. 结论

### R05-EX-01 — 通过（ORCL / `config/default.yaml` / `zh-CN`）

- run `20261217_143746_6b34b4`。实现侧预置两条豁免（r10→adj-0001、r17→adj-0002），
  测试侧未重复 adjust、未手改产物。3.1 只读核查：`validation` 显示
  `partial（verified 17，partial 2，rejected 0，exempted 2）`，exempted 两条含
  failure_kind/adj_id/confirmed/source=file/author=user/exemption_reason；
  `manual_adjustments` 含 `confirmed=true`/`allow_unverified=true`/`ref_after` 快照/
  `original_rejection`/`status=manual_override`；3 条 data_refs rule issue 均
  blocking=false；`assess_resume` resume_allowed=true / blocked_roles=[] / blocking=1。
- 3.2 resume 共 3 次：第 1 次瞬时 LLM 连接错误（research_manager request #2，
  340s，连接错误累计 1/3）；第 2 次下游新 rejected `dr51`（与 r17 同一事实，
  value_not_found，英文数词 five 无法机器解析）——按规则停止并发 `[TEST_PAUSED]`
  （handoff `ho-20261218-095100-dr51`），经用户明确确认后 `adjust --file`
  （confirmed + allow_unverified，value=5.0，ev-0028）写入豁免，research_manager 转
  partial/rejected=0/exempted=1/downstream=true；第 3 次 resume exit=0，全流程完成，
  PM review attempt 1 approved / validation=passed / validation.after=[]，9 角色
  全部 rejected=0。
- 3.3 最终报告 `report/ORCL_default_zh-CN_20261217_143746_6b34b4.md`（24428 bytes）
  通过校验；附录含 3 条「人工确认豁免」（r10/r17/dr51），old==new 仍保留、显示原拒绝
  value_not_found 与人工理由；`adjustment_log.md` 与 report_review 一致（count=3、
  full_sha256 匹配）；正文剥离附录后无误报。未自动豁免 dr51（先暂停等用户确认）、
  未用 validation bypass、未改 `.env`。

### R05-EX-02 — 通过（定向 pytest 独立复核）

- `.venv/Scripts/python.exe -m pytest -q` 运行 `test_adjustments.py` /
  `test_validation_command.py` / `test_adjust_command.py` / `test_adjustment_log.py` /
  `test_data_refs.py` / `tests/validation` → **120 passed**（5.87s），与实现侧基线一致。

### 本轮汇总

- V-005 逐项人工确认豁免专项：2/2 passed，0 open bug（连接错误 1/3 未达阈值，
  属瞬时网络问题非程序缺陷；dr51 新豁免经用户确认，非自动豁免）。
- 边界确认：豁免仅作用于单条 data_refs、不扩展到 rule_validation/PM/finalize；
  双门槛（confirmed + allow_unverified）、ref_after 快照、`unknown_evidence` 不可
  豁免、附录 old==new 披露均在真实 run 与定向测试中验证。

## 8. 启动

```bash
.venv/Scripts/python.exe skills/session-bridge/scripts/session_bridge.py send \
  --to ses_d7e94a5c7ffeD3RDsnhTAOb4JJ \
  --text-file docs/test-reports/v1.0/round-05/TEST_PLAN.md
```
