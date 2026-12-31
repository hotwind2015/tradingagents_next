# v1.0 Round 05 测试计划（V-005 逐项人工确认豁免专项）

> 状态：待启动（2026-12-18）。实现侧已完成 V-005 代码、定向测试和 ORCL
> `adjust --file` 验收，现交测试 session 做真实 run 的端到端验证。
> 本专项只验证“机器无法验证但人工确认正确”的逐项豁免链路；既有校验规则、
> 默认阻断策略和发版门禁保持不变。

## 1. 背景与实现范围

- 实现 session：`ses_d81a1b762ffeNdb5lVCjGv44ws`（`WorkBuddyBridge/deepseek-v4.1-flash`）
- 测试 session：`ses_d7e94a5c7ffeD3RDsnhTAOb4JJ`（`WorkBuddyBridge/hy4flash-free`）
- 代码基线：`develop` @ `d41133f` + 未提交 V-005 改动（见下）
- 改动文件：
  - `tradingagents/run/adjustments.py`
  - `tradingagents/evidence/data_refs.py`
  - `tradingagents/cli/commands/adjust.py`
  - `tradingagents/cli/commands/validation.py`
  - `tradingagents/report/adjustment_log.py`
  - `i18n/zh-CN.yaml`、`i18n/en-US.yaml`
  - 文档与 skills：`AGENTS.md`、`docs/validation-guide.zh-CN.md`、
    `docs/manual-review.zh-CN.md`、`docs/flow-architecture.zh-CN.md`、
    `docs/skills.zh-CN.md`、`skills/validation-triage`、`skills/run-audit`、
    `skills/session-bridge`
- V-005 行为约定：
  - 豁免只作用于单条 `data_refs` 的 `rejected` 项，不扩展到 `rule_validation`、
    PM 审核或 finalize 校验。
  - 文件模式必须同时提供 `confirmed: true` 与 `allow_unverified: true`；
    只写 `allow_unverified` 显式报错。CLI 单项 `--allow-unverified` 视为该条确认。
  - 豁免记录保存 `allow_unverified`、规范化完整快照 `ref_after` 和
    `original_rejection`；之后 ref 任意字段变化都会使豁免失效。
  - 旧的无 `ref_after` 的 `manual_override` 记录不自动豁免。
  - `unknown_evidence` 不可豁免，必须修正 `evidence_ids`。
  - 豁免项从 `rejected` 移入 `exempted`；无剩余 rejected 时角色状态为
    `partial`（不标为 `verified`），`downstream_allowed=true`。
  - `validation` 文本/JSON 展示 `exempted`；报告修订附录对 `manual_override`
    即使 `old == new` 也列为“人工确认豁免”，并显示原拒绝类型与人工理由。
- 实现侧已完成的验证（供测试侧独立复核）：
  - `py_compile` 通过；
  - 定向测试 `tests/run/test_adjustments.py`、`tests/cli/test_validation_command.py`、
    `tests/cli/test_adjust_command.py`、`tests/report/test_adjustment_log.py`、
    `tests/evidence/test_data_refs.py`、`tests/validation` 共 120 passed；
  - ORCL run `20261217_143746_6b34b4` 已通过 `adjust --file` 写入两条豁免
    （r10 → `adj-0001`、r17 → `adj-0002`），当前为
    `status=partial`、`verified=17 partial=2 rejected=0 exempted=2`、
    `downstream_allowed=true`；`assess_resume.py` 返回 `resume_allowed=true`。
- **重要**：ORCL run 的豁免记录已由实现侧写入，测试侧不要重复 adjust，也不要
  手改 `outputs/`、`report/`、`raw/` 或 `.env`；从当前状态核查并 resume 即可。
  本次使用的修正输入保存在
  [`evidence/orcl_exemptions.json`](evidence/orcl_exemptions.json)。

## 2. 测试矩阵

| ID | 类型 | 输入 | 目的 |
|---|---|---|---|
| R05-EX-01 | 真实 run 端到端 | `runs/20261217_143746_6b34b4`（ORCL，zh-CN） | 核验豁免状态、恢复门禁、resume 全流程、最终报告附录披露 |
| R05-EX-02 | 独立测试复核 | 本地定向 pytest 套件 | 复核双门槛、`unknown_evidence` 拒绝、快照失效、旧记录不豁免、附录 `old == new` 披露 |

详细矩阵见 [`matrix.md`](matrix.md)。

## 3. 验收步骤

### 3.1 核查 ORCL 当前豁免状态（只读）

```bash
.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang zh-CN \
  validation --run-id 20261217_143746_6b34b4 --role sentiment_analyst

.venv/Scripts/python.exe -X utf8 skills/run-audit/scripts/assess_resume.py \
  runs/20261217_143746_6b34b4 --format json
```

预期：

- `validation` 显示 `data_refs：partial（verified 17，partial 2，rejected 0，exempted 2）`，
  并列出 `r10` / `r17` 两条 `exempted`（`value_not_found`、`adj-0001` / `adj-0002`、
  人工理由）。
- `outputs/sentiment_analyst.json` 的 `fields.data_ref_validation` 满足上述计数；
  `fields.manual_adjustments` 两条记录均含 `confirmed=true`、`allow_unverified=true`、
  `ref_after`（r10: `24.4 billion USD`，r17: `5.0 个`）、`original_rejection`
  （`value_not_found`）、`status=manual_override`。
- `fields.rule_validation.issues` 中 `data_refs` 规则无 blocking issue。
- `assess_resume.py` 返回 `resume_allowed=true`、`blocked_roles=[]`、
  `next_action=run_analysts`。
- `.env` 仍为 `TRADINGAGENTS_VALIDATION_BLOCKING=1`。

### 3.2 resume ORCL（真实 run）

```bash
.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang zh-CN \
  run --resume 20261217_143746_6b34b4 --config config/default.yaml \
  --set models.deep.request_timeout=600
```

- 严格单标的、默认阻断模式；如遇连接超时，按轮次规则连续 3 次暂停。
- 若下游出现新的 `data_refs` rejected：仅当证据值明确且无歧义时按授权
  `adjust --file` 修正；若需要逐项人工豁免（`allow_unverified`），必须停止并
  通过 `session-bridge` 发 `[TEST_PAUSED]`，等待用户明确确认，不得自动豁免。
- 不使用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`，不修改 `.env`，不手改 run 产物。

### 3.3 核查最终报告与附录

- 确认分析师阶段其余角色、Reporter、PM review、finalize 全部完成；
- 确认最终报告路径（预期 `runs/20261217_143746_6b34b4/report/ORCL_default_zh-CN_20261217_143746_6b34b4.md`）
  存在且正文校验通过；
- 确认文末“附：报告修订记录”包含两条“人工确认豁免”记录（r10 / r17），
  显示原拒绝类型 `value_not_found` 和人工理由，即使 `old == new` 也保留；
- 确认 `report/adjustment_log.md` 与 `report_review.json` 中附录/校验记录一致；
- 确认最终报告正文不因附录中的旧值、证据 ID 或说明文字触发误报。

### 3.4 独立复核定向测试（只读执行，不修改 tests/）

```bash
.venv/Scripts/python.exe -m pytest -q \
  tests/run/test_adjustments.py \
  tests/cli/test_validation_command.py \
  tests/cli/test_adjust_command.py \
  tests/report/test_adjustment_log.py \
  tests/evidence/test_data_refs.py \
  tests/validation
```

预期：全部通过（实现侧结果 120 passed）。重点覆盖：

- 文件模式 `allow_unverified` 缺 `confirmed` 被拒绝；
- CLI 单项 `--allow-unverified` 视为确认；
- 豁免后修改 ref 任意字段 → 豁免失效、重新 `rejected`；
- 旧的无 `ref_after` 的 `manual_override` 不自动豁免；
- `unknown_evidence` 不可豁免；
- 仅目标 ref 豁免，同角色其他 rejected 仍阻断；
- `dry_run` 预览 `exempted` / `partial` / `downstream_allowed`；
- 附录 `manual_override` 在 `old == new` 时仍披露；
- `validation` 文本/JSON 展示 `exempted`，`--suggest-corrections` 预填
  `allow_unverified: false`。

## 4. 测试规则与边界

- 严格串行：一次只跑一个标的/run。
- 测试侧写入白名单：`docs/test-reports/v1.0/round-05/`、`tests/manual/round-05/`、
  `runs/<run_id>/test_scripts/`；不得修改 `tradingagents/`、`config/`、`templates/`、
  `plugins/`、`AGENTS.md` 或其他文档。
- 发现程序/配置/模板问题：暂停，写 bug YAML 到
  `docs/test-reports/v1.0/round-05/bugs/`，并通过 `session-bridge` 向实现 session
  发 `[TEST_ISSUE]`，等待 `[PROGRAM_FIXED]` 后再 resume/retest。
- 模型侧数据错误不是程序 bug；按规则使用 `validation` / `adjust` / `resume`。
- 不修改已生成的 Round 01–04 run 产物；不修改 raw 证据。
- 本轮目标不是扩大标的覆盖，只验证 V-005 豁免链路和既有校验体系未被破坏。

## 5. 报告与验收

- 轮次目录：`docs/test-reports/v1.0/round-05/`
- 矩阵：`docs/test-reports/v1.0/round-05/matrix.md`
- bug 目录：`docs/test-reports/v1.0/round-05/bugs/`
- 写入白名单：`docs/test-reports/v1.0/round-05/`、`tests/manual/round-05/`、
  `runs/<run_id>/test_scripts/`

验收标准：

- [ ] ORCL run 豁免状态、`validation` 输出、`assess_resume` 结果与预期一致
- [ ] ORCL run 在默认阻断模式下完成 resume（analysts → reporter → review → finalize）
- [ ] 最终报告通过校验，附录披露两条“人工确认豁免”及原拒绝类型/理由
- [ ] 定向 pytest 独立复核全部通过
- [ ] 0 open bug；如有 bug 记录 YAML 并闭环
- [ ] 结论记录到 `round-05/README.md`、`round-05/matrix.md` 与 `v1.0/README.md`

## 6. 启动

```bash
.venv/Scripts/python.exe skills/session-bridge/scripts/session_bridge.py send \
  --to ses_d7e94a5c7ffeD3RDsnhTAOb4JJ \
  --text-file docs/test-reports/v1.0/round-05/TEST_PLAN.md
```
