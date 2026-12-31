# 人工审核与修正指南（用户版）

> 面向使用者的操作指南。校验内部规则、`failure_kind` 和 raw 证据排查见 [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md)。

## 1. 什么时候需要人工审核

常见场景：

- `tradingagents validation` 显示某个角色存在 `rejected` 数据引用
- 报告在最终定稿阶段失败，例如字面替换未覆盖、引用无效、缺少章节
- 你发现报告中的数值、单位、期间或口径与证据不一致
- 你想在重新运行前修正某个角色的 `data_refs` 或文本结论

`partial`（近似/阈值引用、方向推断、路径唯一恢复、情景假设、派生输入近似、人工确认豁免等）默认只记录 warning，不一定需要人工修正；如果它影响关键结论，建议处理。直接引用不再因单位未注册而阻断；派生计算（`formula` / `inputs`）由程序严格复算，公式、量纲、期间或结果错误会 `rejected` 并带 `reason_code` 与重算建议。

## 2. 先定位问题

```bash
# 查看 run 当前阶段和下一步
tradingagents status --run-id <run_id>

# 查看校验汇总
tradingagents validation --run-id <run_id>

# 只查看某个角色
tradingagents validation --run-id <run_id> --role news_analyst
```

`status` 的 `next_action` 会提示：

| next_action | 含义 |
|---|---|
| `adjust` | 存在被拒绝的数据引用，需要修正 |
| `inspect_finalize_error` | 最终报告校验失败，需要检查审核记录 |
| `run_review` / `finalize` | 还停留在审核/定稿阶段 |
| `complete` | 已完成 |

## 3. 标准修正流程

```text
status / validation
  -> 生成 suggestions.json
  -> 检查 adjustments 和 manual_review
  -> 填写需要人工判断的字段
  -> adjust --dry-run 预览
  -> adjust --file 应用
  -> run --resume 从受影响角色之后继续
```

### 3.1 生成修正建议

```bash
tradingagents validation --run-id <run_id> \
  --suggest-corrections runs/<run_id>/suggestions.json
```

文件包含：

- `adjustments`：可以自动修正的项，例如 10x 数值错误；规则级文本错误（如 `narrative_amount_scale`）也会以 `field` + `old_text` + `new_value` 出现
- `manual_review`：需要人工判断的项，例如口径不清、派生值缺公式或输入、证据存在多个候选值、直接引用无法自动定位

### 3.2 检查并填写 `manual_review`

`manual_review` 默认 `confirmed: false`，不会被自动执行。确认后填写：

- `field`：要修正的字段，例如 `value`、`unit`、`period`、`basis`、`formula`
- `new_value`：新的值
- `reason`：修正原因
- `confirmed: true`

示例：

```json
{
  "role": "news_analyst",
  "ref_id": "DR006",
  "confirmed": true,
  "field": "value",
  "new_value": 17.3,
  "new_unit": "亿元",
  "reason": "证据为 17.30 亿元，原值为 10x 错误",
  "evidence_ids": ["ev-0028"]
}
```

同时修改数值和单位时，使用 `new_value` + `new_unit`，可以保留 `17.3 亿元` 这样的表达。

### 3.2.1 阈值/定性引用

中文新闻常用“超千万元”“近千万”“至少 3 家”这类阈值或近似表达。平台会解析 quote 中的常见阈值：

- 如果 `value` 使用该边界值（例如“超千万元”对应 `1000 万元`），校验会标记为 `partial` 并保留 warning，不会阻断下游；
- 不需要删除引用，也不需要增加 ignore 开关；
- 如果 `value` 与阈值不一致，仍会 `rejected`，按普通字段修正处理（通常是改 `value` / `unit`）。

规则级文本错误（例如 `narrative_amount_scale` 报出的 10x 金额）会在 `adjustments` 中以 `field` + `old_text` + `new_value` 的形式出现，可直接预览和应用，不需要手工改输出文件。

派生字段的 `formula` / `inputs` 正确、但 `value` 是旧值，或下游派生字段引用了错误结果时，校验会直接判 `rejected`（`derived_unverified` + `reason_code`）；按 `suggestion_adjustment` 先修基础派生字段，再修依赖字段和 narrative。完整示例见 [`user-faq.zh-CN.md`](user-faq.zh-CN.md) Q13.1。

### 3.2.2 人工确认豁免（机器无法验证、但人工确认正确）

如果证据原文确实支持分析师的数值，只是解析器识别不了（例如 `$24. 4 billion` 中间有空格、英文数词 `five`），或人工复核后确认该条 `data_refs` 有效、但机器无法验证，可以在修正文件中逐项开启豁免，不要手改 `raw/` 证据，也不要用全局 `TRADINGAGENTS_VALIDATION_BLOCKING=0`。

在 `manual_review` 条目中填写：

- `confirmed: true`
- `allow_unverified: true`
- `field` / `new_value`：按原值填写即可（`old == new` 允许）
- `reason`：人工确认依据（必填）
- 保留原始 `evidence_ids`

示例：

```json
{
  "role": "sentiment_analyst",
  "ref_id": "r10",
  "confirmed": true,
  "allow_unverified": true,
  "field": "value",
  "new_value": 24.4,
  "reason": "证据原文为 $24. 4 billion，空格是排版格式；人工确认原值正确",
  "evidence_ids": ["ev-0027"]
}
```

注意：

- 文件模式下 `confirmed: true` 和 `allow_unverified: true` 必须同时提供，只写 `allow_unverified` 会报错；`adjustments` 条目同理。
- 单项 CLI `--allow-unverified` 视为对该条 ref 的显式确认，同样必须填写 `--reason`。
- 豁免只针对这一条 ref；同角色其他错误仍照常 `rejected` 并阻断。
- 之后如果再次修改该 ref 的任意字段（值、单位、quote、evidence_ids 等），旧豁免自动失效，需要重新确认。
- `unknown_evidence`（引用不存在的证据 ID）不可豁免，必须修正 `evidence_ids`。
- 豁免项不会标成 `verified`：角色校验状态为 `partial`，并列入 `data_ref_validation.exempted`；`tradingagents validation` 会显示 `exempted` 明细。
- 豁免只解除 `data_refs` 阻断，不绕过其他规则、PM 审核或 finalize 校验。
- 最终报告修订附录会把该条列为“人工确认豁免”（即使值没有变化），并显示原拒绝类型和人工理由；表格“原内容”列显示原值，“修订后内容”列显示“未修改（保留原值）”（英文报告为 `Unchanged (original kept)`），不重复原值。

### 3.3 预览，不写文件

```bash
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/suggestions.json \
  --dry-run
```

预览会显示每条修正的旧值、新值和校验结果。

### 3.4 应用修正

```bash
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/suggestions.json
```

修正不会覆盖原始角色输出，而是追加 `manual_adjustments` 审计记录，并删除受影响的下游缓存。

> `adjust` 会在应用前获取 run 目录进程锁。如果该 run 正在执行（`run` / `run --resume` 尚未退出），`adjust` 会拒绝并显示持有者 PID/启动时间；请先停止运行时进程，再执行修正。锁由操作系统在进程退出时自动释放，正常结束后可以直接重试。

### 3.5 继续运行

续跑前先运行 resume 闸门：

```bash
.venv/Scripts/python.exe skills/run-audit/scripts/assess_resume.py \
  runs/<run_id> --format text
```

`resume_allowed=false` 时不要执行下面的命令。尤其是 `stop_data_unavailable` / `stop_empty_evidence`：关键证据无法从 provider 获得，`resume` 不会补出数据，应报告缺失类型并考虑切换 provider、重新起 run 或标记标的暂不支持。检测到 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 时闸门返回 `stop_validation_override`，应先恢复正常阻断模式。

```bash
tradingagents run --resume <run_id> --config <原配置>
```

`--resume` 会自动使用原 run 的标的；不要再传 `--ticker`。

## 4. 示例：修正一个 10x 数值

`validation` 显示：

```text
news_analyst: rejected
DR006: value was not found in the cited evidence
report 173 亿元, closest evidence 17.3 亿元
```

操作：

```bash
tradingagents validation --run-id <run_id> \
  --suggest-corrections runs/<run_id>/suggestions.json
```

在 `suggestions.json` 中确认或填写：

```json
{
  "role": "news_analyst",
  "ref_id": "DR006",
  "confirmed": true,
  "field": "value",
  "new_value": 17.3,
  "new_unit": "亿元",
  "reason": "证据为 17.30 亿元，原值 173 亿元为 10x 错误",
  "evidence_ids": ["ev-0028"]
}
```

然后：

```bash
tradingagents adjust --run-id <run_id> --file runs/<run_id>/suggestions.json --dry-run
tradingagents adjust --run-id <run_id> --file runs/<run_id>/suggestions.json
tradingagents run --resume <run_id> --config <原配置>
```

## 5. 示例：报告定稿失败

`status` 显示 `next_action=inspect_finalize_error` 时，检查：

```text
runs/<run_id>/outputs/report_review.json
runs/<run_id>/report/review_history.json
runs/<run_id>/report/attempts/<NNN>/review.json
```

常见原因：

- 字面替换只改了部分出现位置，全文仍有旧值
- 字面替换的 `new` 包含了 `old`，替换后旧文本仍存在；应替换原行或使用 `section_patches`
- 引用 ID 无效或不存在
- 缺少必需章节
- 报告数字与证据不一致
- PM 审核提出了尚未被已应用修复覆盖的 `impact=analysis` 问题

> 报告“撰写说明”中的 `ev-XXXX`、`ev-NNNN` 等模板占位符不会触发硬失败，但会写入 `validation.manual_review`，并在 `validation` 的报告段显示为“报告人工复核”。确认它只是说明引用格式、不是漏写的证据 ID 即可继续定稿。

文本型 finalize 错误（引用范围、标签、ID/名称、literal replacement scope）可以用 `@report-finalize-triage` 生成候选 `draft_report` 修正文件，先 `adjust --dry-run` 再人工确认；未被修复覆盖的 `impact=analysis` 或结构性问题仍需人工决定是否重跑。

处理原则：

- `text_only` 问题：优先用 `adjust` 修正上游文本或 Reporter 草稿
- `analysis` 问题：说明错误已经影响分析结论，通常需要你决定是否重新分析；若用户接受 PM 的 `literal_replacements` / `section_patches` 修复，重跑 finalize 时已覆盖的问题不再阻断
- 当前没有自动重写全文的 revision loop；不要直接手改最终报告来绕过校验

如果问题来自上游数据引用，按第 3 节修正后 resume；如果问题在报告结构或分析结论本身，建议重新运行或明确接受限制后再定稿。

## 5.1 报告修订记录

最终报告末尾默认追加“附：报告修订记录”表格，由代码生成，不调用 LLM。内容包括：

- **系统**：PM 审核的章节补丁、字面替换，以及 `source=file` 且未确认的自动建议；
- **人工**：`confirmed: true`、`source=cli` 或 `status=manual_override` 的修正；
- **人工确认豁免**：`status=manual_override` 的记录即使 `old == new` 也会列出，显示原拒绝类型（如 `value_not_found`）和人工理由，便于读者区分“机器验证通过”和“人工确认放行”。豁免行的“原内容”列显示原值，“修订后内容”列显示“未修改（保留原值）”（英文报告为 `Unchanged (original kept)`），不再重复原值。

表格列为：修订方式、角色、对象、原内容、修订后内容、修订原因。文本修正会截断显示，完整内容仍在 `outputs/<role>.json` 的 `manual_adjustments` 和 `report/attempts/<NNN>/review.json` 中。

附录用 `<!-- adjustment-log:start/end -->` 隔离，正文校验会先剥离它，旧值或证据 ID 不会触发引用/禁用词/数字规则误报。同时生成 `report/adjustment_log.md`。

关闭方式：

```bash
tradingagents run --ticker AAPL \
  --set roles.report_generator.args.include_adjustment_log=false
```

## 6. 可以修正什么

`data_refs` 字段：

`value`、`unit`、`period`、`basis`、`metric`、`evidence_ids`、`quote`、`source_path`、`formula`、`inputs`

文本字段：

`narrative`、`research_conclusion`、`bull_case`、`bear_case`、`draft_report`

命令行单条修正示例：

```bash
tradingagents adjust --run-id <run_id> --role fundamentals_analyst \
  --ref-id fund-001 --field value --new-value 6.45 \
  --reason "归母净利润应为 6.45 亿" --evidence-id ev-0004
```

## 7. 安全规则

- 不要编造修正值；以证据和 `source_path`/`quote` 为准
- 保留原始 `evidence_ids`，不要用 `df-*` 反馈 ID 代替证据 ID
- `--allow-unverified` 是逐项人工确认豁免：只在你核对证据原文、明确接受该条未验证值并填写原因时使用；文件模式需同时设置 `confirmed: true` + `allow_unverified: true`；不要用它保存与证据冲突的值，`unknown_evidence` 也不可豁免
- 修正后会清理下游缓存，`--resume` 会重新运行受影响角色
- 修改模型、提示词或数据源后，不建议直接 resume；建议新开 run
- 原始角色输出和审核 attempt 都会保留，便于复盘

## 8. 常见问题

- 不知道该改 `value` 还是 `unit`：看 `validation` 的 `report` 快照和证据单位
- `manual_review` 太多：优先处理高影响、阻断项；低频单位/口径问题可以逐案确认
- 修正后仍失败：重新运行 `validation`，确认是否还有 `rejected`
- 报告审核反复失败：检查 `report/attempts/` 是否使用了同一份草稿和同样的替换

更多排查细节见 [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md)；使用问题见 [`user-faq.zh-CN.md`](user-faq.zh-CN.md)。
