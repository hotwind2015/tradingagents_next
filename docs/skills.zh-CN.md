# Agent Skills 使用说明

> 适用于 OpenCode 等支持 skills 的 Agent 环境。没有 Agent 环境时，直接使用 CLI 即可。

## 1. skills 是什么

skills 是 Agent 的可复用操作说明，负责把常用 CLI 和产物读取流程固定下来：

- 不需要每次重新说明命令
- 输出格式统一
- 只读操作和修改操作有明确边界

skills 不替代业务逻辑；底层仍调用 `tradingagents status`、`selftest`、`validation` 等命令。

## 2. 注册

项目级 skills 位于：

```text
skills/
  flow-verify/SKILL.md
  run-audit/SKILL.md
  run-audit/scripts/assess_resume.py
  validation-triage/SKILL.md
  derived-value-audit/SKILL.md
  derived-value-audit/scripts/audit_derived.py
  report-finalize-triage/SKILL.md
  report-finalize-triage/scripts/audit_report_finalize.py
  session-bridge/SKILL.md
  session-bridge/scripts/session_bridge.py
  full-run/SKILL.md
  full-run/scripts/full_pipeline.py
```

在 `opencode.json` 中注册：

```json
{
  "skills": ["./skills"]
}
```

重新加载配置后，Agent 会看到这些 skill。

## 3. flow-verify

**用途**：流程、resume、审核、定稿或 `status` 相关改动后，跑离线回归。

```text
@flow-verify 检查这次流程改动
```

它会：

1. 运行 `tradingagents selftest --suite flow`
2. 检查 `summary.failed = 0`
3. 审阅 Markdown/JSON 报告和失败场景产物
4. 不通过降低断言标准来让测试变绿

报告默认在 `runs/_selftest/flow_<timestamp>/`。

## 4. run-audit

**用途**：只读审计一个 run，回答“卡在哪、为什么失败、能不能继续”。

```text
@run-audit 看一下 20261211_024844_4b35e3
```

它会：

1. 运行 `tradingagents status --run-id <id> --format json`
2. 运行 `skills/run-audit/scripts/assess_resume.py` 判断能否安全 resume
3. 必要时运行 `tradingagents validation --run-id <id>`
4. 汇报 phase、status、缺失角色、blocked、attempt、最近错误、`next_action` 和 `resume_allowed`

**resume 闸门**：`resume_allowed=false` 时不得执行 `run --resume`。`stop_data_unavailable` / `stop_empty_evidence` 表示关键证据无法获取，应报告缺失类型并建议切换 provider 或标记该标的暂不支持；`stop_validation_override` 表示本地仍处于 validation-only 模式，应先恢复默认阻断；`ask_user_reanalysis` 表示存在 `impact=analysis` 问题，由用户决定是否重跑。

关键证据类型为 `market_raw_kline`、`market_verified_snapshot`、`market_indicators`、`news_raw`、`fundamentals_raw`、`financials_raw`。`insider_raw`、社交情绪等次要缺口不阻断 resume，应在报告中披露。

不修改 run 目录，不设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`，不修改 `.env`。

## 5. validation-triage

**用途**：汇总 data_refs/规则失败，生成修正建议，预览 adjust。

```text
@validation-triage 汇总这个 run 的 rejected data_refs
```

它会：

1. `tradingagents validation --run-id <id>`
2. 生成 `suggestions.json`
3. 区分 `adjustments` 和 `manual_review`
4. 用 `adjust --dry-run` 预览
5. 应用前必须得到用户确认
6. resume 前运行 `run-audit` 的 `assess_resume.py`；`resume_allowed=false` 时停止

不编造修正值，不擅自把 `manual_review` 标记为已确认。

## 5.1 derived-value-audit

**用途**：检查派生值 `formula` / `inputs` / `value` 不一致、下游派生值继续引用错误结果、narrative 复述旧数字的情况。

```text
@derived-value-audit 检查这个 run 的派生值公式和 narrative 是否一致
```

它会：

1. 运行 `skills/derived-value-audit/scripts/audit_derived.py` 做确定性依赖图和算术复算；
2. 让 LLM 结合 ref、单位、period/basis、narrative 和报告审核结果解释差异；
3. 生成 `derived_audit_<timestamp>.json` 和 `fix_derived_<timestamp>.json`；
4. 用 `adjust --file ... --dry-run` 预览；
5. 由用户确认后再 apply，再 `validation` 和 resume 闸门；
6. `assess_resume.py` 返回 `resume_allowed=true` 后才 resume。

它不会自动应用修正，不会编造数值，也不会把 `impact=analysis` 的 PM issue 当普通文字修正。

## 5.2 report-finalize-triage

**用途**：诊断最终报告校验失败，生成文本型 `draft_report` 修正文件，处理引用范围、标签、ID/名称抄写和 literal replacement scope 错误。

```text
@report-finalize-triage 看一下这个 run 的最终报告校验错误
```

它会：

1. 读取最新 `report/attempts/<NNN>/review.json` 和 `outputs/report_generator.json` 的 draft；
2. 统计每个 `literal_replacements.old` 在 draft 中的实际出现次数；
3. 生成 `report_fix_audit_<timestamp>.json` 和 `fix_report_<timestamp>.json`；
4. 用 `adjust --field draft_report --dry-run` 预览；
5. 用户确认后 apply，再 `validation` 和 resume 闸门；
6. `assess_resume.py` 返回 `resume_allowed=true` 后才 resume。

它只处理 `text_only` 问题；缺章节、缺披露、禁用词或 `impact=analysis` 会标记为人工处理/重新分析。

## 5.3 session-bridge

**用途**：在测试 session 和实现 session 之间传递结构化问题与修复结果，不需要插件。

```text
@session-bridge 把这个测试问题转给实现 session
```

它会：

1. 用 `opencode api` 向目标 session 发送 `[TEST_ISSUE]` / `[PROGRAM_FIXED]` 消息；
2. 附带 `run_id`、`run.log`、报告路径、现象、期望和 `handoff_id`；
3. 支持 `send` / `wait` / `read` / `issue` / `fixed` 和 `watch-bugs`；`send` 可用 `--text-file` 直接发送测试计划文件；`watch-bugs` 可监控 bug 目录并自动转发新 YAML；
4. 默认排队后立即返回；需要同步等待时用 `--wait`，两侧不要同时 `--wait`，避免互相等待。
5. 测试轮次严格串行：一次只跑一个标的；发现 bug 暂停，等待修复反馈后再续跑，不同时跑多个标的。

边界：不发送密钥或完整报告；不直接修改 run 输出；程序修改仍走正常的测试、审核和提交流程。正式测试轮次按 [`test-reports/README.md`](test-reports/README.md) 的目录、环境记录和 bug 格式执行。

### 5.4 修正稳定性与人工介入

`validation-triage`、`derived-value-audit`、`report-finalize-triage` 都可能执行 `adjust`，共同遵守：

- 只有证据值明确且无歧义时才允许自动修正；
- 同一 ref/字段连续 2 次修正仍失败，或必须使用 `--allow-unverified` 时，停止并交由人工确认；
- 禁止用 `--allow-unverified` 保存与证据冲突的值；`unknown_evidence` 不可豁免；
- 人工确认“机器无法验证但原值正确”的个例时，仅对该条 `manual_review` 设置 `confirmed: true` + `allow_unverified: true`（CLI 单项 `--allow-unverified` 视为确认），保留原值/evidence_ids 并填写理由；豁免后角色状态为 `partial`、项进入 `exempted`，其他 ref 仍照常校验；
- 单位/量级不确定时保留证据原值和单位（例如 `-48888.61 万元`），不强行换算成亿元。

## 6. 输出约定

- flow-verify：Markdown + JSON 报告
- run-audit：终端摘要 + `assess_resume.py` JSON（可选 `--output`），必要时写 `run_report.md`
- validation-triage：终端汇总 + `suggestions.json`
- derived-value-audit：`derived_audit_<timestamp>.json` + `fix_derived_<timestamp>.json` + dry-run 摘要
- report-finalize-triage：`report_fix_audit_<timestamp>.json` + `fix_report_<timestamp>.json` + dry-run 摘要
- full-run：`full_run_summary_<timestamp>.json` + `.md`（含 run_id、status/reason、cycles、已应用修订、manual_review、report_path、data_refs 统计和 artifacts）

## 7. 边界

- skills 只封装现有 CLI/脚本，不复制分析、校验或报告业务逻辑
- 只读 skill 不得修改 run
- 修改类 skill 必须先预览，再由用户确认；证据不明确、同一对象连续 2 次修正失败或需要 `--allow-unverified` 时，必须停止并请求人工确认，不得强行应用修正
- `derived-value-audit` 的审计脚本只读 `outputs/`，不写角色输出；修正统一走 `adjust`
- `report-finalize-triage` 只生成文本型 `draft_report` 修正建议；不改 `draft.md`、不应用 section patch、不绕过 `impact=analysis`
- 所有 skill 在 `run --resume` 前必须运行 `assess_resume.py`；`resume_allowed=false` 时不得 resume
- skills 不得设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`、修改 `.env` 或用 validation-only 绕过校验门禁
- 必需证据无法获取时停止并报告，不循环 resume；HK/Yahoo 数据缺口按 provider 限制处理
- 不把真实 API Key、密钥或敏感数据写入 skill 输出

## 8. 扩展

新增 skill 时：

1. 在 `skills/<id>/SKILL.md` 写清触发条件、步骤、验收和边界
2. 需要脚本时放在 `skills/<id>/scripts/`
3. 需要参考文档时放在 `skills/<id>/references/`
4. 先确保对应 CLI/脚本稳定，再封装 skill

详见 [`../skills/README.md`](../skills/README.md)。

## 9. full-run

**用途**：在 agent 环境下一只标的一键跑完“标的/配置/语言确认 → `run` → 审计校验 → 确认后修订 → `run --resume` → 最终报告交付”，复用已有 CLI 与 `run-audit` / `validation-triage` / `derived-value-audit` / `report-finalize-triage`，不复制业务逻辑。

```text
@full-run 分析 600519
@full-run 跑一下 AAPL，可自动应用无歧义修订
```

```bash
.venv/Scripts/python.exe skills/full-run/scripts/full_pipeline.py prepare --ticker 600519 --json
.venv/Scripts/python.exe skills/full-run/scripts/full_pipeline.py run --ticker 600519
.venv/Scripts/python.exe skills/full-run/scripts/full_pipeline.py run --ticker AAPL --auto-apply
```

- `prepare` 只读输出市场判定（6 位 A 股 / 字母美股 / `BRK.B`；4–5 位或 `.HK` 为 HK，v1.0 不支持）、推荐配置与语言、精确 `run` 命令、跨语言警告、`TRADINGAGENTS_VALIDATION_BLOCKING` 预检和是否支持。
- `run` 默认在需要 `adjust` 或报告文本修正时停下，写 `suggestions_*.json` / `fix_report_*.json` 与 `full_run_summary_*.json/.md`，请用户确认后带 `--auto-apply` 再来；`--auto-apply` 只应用无歧义调整（须有 role/reason/明确字段，绝不包含 `allow_unverified`、`confirmed: false` 或 `manual_review`），逐项先 `--dry-run` 再应用，随后重新评估。
- 每次 resume 前都经过 `assess_resume.py`；`stop_data_unavailable` / `stop_empty_evidence` / `stop_validation_override` / `ask_user_reanalysis` 直接停止并给出原因；`resume_fetch_evidence` 最多一次；`--max-cycles` 默认 3。
- 停止在人工审核项时，按 `AGENTS.md` §6.0.1 逐项分类（模型错误 → `adjust --file`；校验器误拒 → 登记 bug 等程序修复或人工绕开；启发式候选不自动应用；V-005 豁免仅用于证据无法确认且用户明确确认的项）。
- 边界：不直接调用 provider/LLM，不改 `.env` 与历史 run 产物，不设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`，不使用 `--allow-unverified`，不自动 commit/push/tag，不循环 resume。设计记录见 [`../docs/analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.5。
