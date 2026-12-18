# 校验排查指南

> 适用阶段：CLI / JSON 工作流，UI 尚未上线时的人工排查指南。  
> 目标：看到 `validation rejected` 后，能快速判断问题在**规则**、**模型输出**还是**原始数据**。

## 1. 校验在做什么

校验不是判断“分析结论对不对”，而是做确定性的引用核对：

```text
角色写出的 data_refs
        vs
raw/ev-XXXX.json 里的 raw_payload
```

核心问题只有三个：

1. 引用的 evidence ID 是否存在？
2. `value` / `quote` / `source_path` 能不能在证据里找到？
3. `unit`、`period`、`basis` 是否和证据口径一致？

校验结果写入 `outputs/<role>.json` 的：

```text
fields.data_ref_validation
fields.rule_validation
```

## 2. 校验结果在哪里

一个 run 主要看这些文件：

```text
runs/<run_id>/
├── outputs/<role>.json          # data_refs 与校验结果
├── raw/ev-XXXX.json             # 证据原始数据
├── evidence_manifest.json       # evidence ID -> provider/method/summary
├── run.log                      # 汇总 warning / error
└── suggestions.json             # validation --suggest-corrections 生成
```

### 2.1 `run.log`

通常只给摘要：

```text
sentiment_analyst validation rejected:
  - data_refs: news_article_date: unsupported_unit
  - data_refs: reddit_failed_subreddits: unsupported_unit
```

它告诉你：**哪个角色、哪个 ref_id、什么 failure_kind**。

### 2.2 `outputs/<role>.json`

里面有两块：

```json
{
  "fields": {
    "data_refs": [ ... ],
    "data_ref_validation": {
      "status": "rejected",
      "verified": [],
      "partial": [],
      "rejected": []
    }
  }
}
```

`data_refs` 是模型自己写的引用；`data_ref_validation.rejected` 是校验器认为有问题的项。

一个 rejected 项通常包含：

| 字段 | 含义 |
|---|---|
| `ref_id` | 引用 ID |
| `failure_kind` | 失败类型 |
| `report` | 模型声称的 metric / value / unit / period / basis |
| `quote` | 模型给出的原文片段 |
| `evidence_ids` | 引用了哪条证据 |
| `closest_matches` | 校验器在证据里找到的相近数字 |
| `suggestion` | 修正方向 |
| `suggestion_adjustment` | 可自动应用的修正（如果有） |

### 2.3 `raw/ev-XXXX.json`

真正的 provider 数据在：

```text
raw/ev-XXXX.json -> raw_payload
```

文件最外层是证据元数据，不要直接在最外层找业务字段。

### 2.4 `evidence_manifest.json`

用来确认 evidence ID 对应什么：

```json
{
  "evidence_id": "ev-0028",
  "evidence_type": "sentiment_social_reddit",
  "provider": "reddit_social",
  "method": "arctic_shift",
  "summary": "Reddit posts for FUTU across ..."
}
```

## 3. 五步定位法

1. 在 `run.log` 或 `outputs/<role>.json` 找到 rejected 的 `ref_id`
2. 打开该 ref 的 `report` / `quote` / `evidence_ids` / `failure_kind`
3. 在 `evidence_manifest.json` 找到 evidence ID 对应的 type / provider / method
4. 打开 `raw/<ev-id>.json`，只看 `raw_payload`
5. 对比：
   - quote 是否存在？
   - value 是否存在？
   - 单位/数量级是否一致？
   - 是不是列表长度、比例、加总等派生值？
   - evidence 本身是不是 error / 空 payload？

## 4. 示例 A：单位格式问题

示例 run：`runs/20261209_065812_a59d04`

模型写了：

```json
{
  "ref_id": "news_article_date",
  "metric": "news_article_published_date",
  "value": 20261207,
  "unit": "YYYYMMDD",
  "period": "2026-12-07",
  "quote": "2026-12-07T12:09:37+00:00",
  "evidence_ids": ["ev-0027"]
}
```

`run.log`：

```text
news_article_date: unsupported_unit
```

### 定位

1. `evidence_ids = ["ev-0027"]`
2. manifest 显示 `ev-0027` 是 `news_raw / yfinance_news / yf_news`
3. 打开 `raw/ev-0027.json`：

```json
{
  "raw_payload": {
    "articles": [
      {
        "title": "Futu Stock And Two Brokerages Gaining From Longer US Trading Hours",
        "published_at": "2026-12-07T12:09:37+00:00",
        "url": "...",
        "source": "Simply Wall St."
      }
    ]
  }
}
```

### 对比

- quote 存在
- 日期正确
- 问题是 `unit: YYYYMMDD` 不在单位白名单

### 结论

这是**规则问题**：校验器应把 `YYYYMMDD` / `YYYY-MM-DD` 等日期格式识别为非数值日期单位。

修复后：

```text
news_article_date: verified
```

> 单位白名单与维度来自 `config/validation/units.yaml`；配置缺失或格式错误时回退内置常量。金额单位同时支持人民币和美元量级：`美元`、`千美元`、`万美元`、`百万美元`、`亿美元`、`十亿美元`、`万亿美元`，以及 `million` / `billion` / `trillion` / `mn` / `bn` / `m` / `b`。当 quote 中出现**同维度**金额时，`data_refs` 会按单位倍率比较；report 值与 quote 金额只在 10x / 0.1x 关系时会判为 `value_scale_mismatch`，并在 suggestion 中给出按 ref 单位换算后的正确值（例如 `8 亿美元` vs `$8 billion` → 建议 `80 亿美元`）。日期/周期写法（`YYYYMMDD`、`年`、`季度`、`年月`）按非数值单位处理：有逐字 `quote` 时 verified，否则 partial 并记录 warning。`年季`、`年份` 等自然写法由 `corrections` 纠偏为 `季度`、`年`；新增单位只需改配置，不需要改 Python。v1.0 中 `units.yaml` 是内置校验配置，不提供用户/插件覆盖；自定义单位扩展放到 v1.x。百分比与十进制比例视为同一数值：`27.6 %` 可与证据中的 `0.276` 匹配（证据数字乘以 100 后比较），`142.3 %` 也可匹配 `1.423`；报告不需要为了通过校验把百分比改写成 `0.276 ratio`。

### 4.1 阈值/定性表述（“超千万元”“近千万”）

中文新闻常用“超千万元”“近千万”“至少 3 家”“不足 5%”等阈值或近似表达。这类内容没有逐字出现的精确数值，但边界本身是可解析的：

- 解析 quote 中的常见阈值得出边界值（如“超千万元” → `1000 万元`，“超亿元” + `unit=万元` → `10000 万元`）；
- 如果 `data_ref.value` 等于该边界值，标记为 `partial`，写入 `threshold_claims` 和 warning，**不阻断下游**；
- 如果 `value` 与边界不一致，才 `rejected`，`failure_kind=value_not_found`，并带上 `threshold_bound` / `threshold_expression`，按普通字段修正（通常改 `value` / `unit`）；
- 当前不做 remove / ignore 开关；修订方式仍保持现有 `adjust` 字段修正和文本修正。

## 5. 示例 B：派生计数缺少 formula

模型写了：

```json
{
  "ref_id": "reddit_failed_subreddits",
  "metric": "reddit_failed_subreddit_count",
  "value": 2,
  "unit": "subreddits",
  "quote": "wallstreetbets, investing",
  "evidence_ids": ["ev-0028"]
}
```

### 定位

打开 `raw/ev-0028.json`：

```json
{
  "raw_payload": {
    "subreddits": ["wallstreetbets", "stocks", "investing"],
    "failed_subreddits": ["wallstreetbets", "investing"],
    "post_count": 3
  }
}
```

### 对比

证据里没有直接的 `2`。  
`2` 来自：

```text
len(failed_subreddits) = 2
```

这是派生值。

### 结论

不是单纯单位问题，而是缺少派生声明。修正：

```json
{
  "field": "formula",
  "new_value": "len(failed_subreddits)",
  "reason": "failed_subreddits 列表包含 wallstreetbets 和 investing，共 2 个"
}
```

补完后状态为 `partial`，带 warning，但不再阻断下游。

## 5.1 示例 C：前 N 大股东集中度不能直接加百分比

`ref-027` 这类派生值要特别注意：前 5 大股东集中度不能用 `hold_ratio` 百分比直接相加，尤其不能因为某个股东的 `hold_shares` 缺失就跳过它、再补进第 6/7 名股东。

正确方法：

1. 所有股东必须来自同一个 `截止日期`，不要混用不同报告期；
2. 汇总所选股东的 `hold_shares`；
3. 除以总股本，再乘 100。

如果证据里没有直接的总股本，可以从同时有 `hold_shares` 和 `hold_ratio` 的股东行反推：

```text
total_shares = hold_shares / (hold_ratio / 100)
```

例如 `ev-0006` 的 2026-09-30 数据中，某股东持股 374,456,779、比例 19.52%，可反推总股本约 1,918,323,663。再用前 5 名股东的持股数合计除以总股本，得到约 44.40%。

如果某个股东的 `hold_shares` 缺失，应：

- 用 `hold_ratio × total_shares` 推算其持股数，并在 `formula`/`inputs` 中说明；或
- 明确标记集中度不可计算，不要把第 6 名股东补进前 5 名。

错误写法：

```json
{
  "formula": "19.52 + 8.01 + 6.57 + 3.35 + 2.76"
}
```

正确写法示例：

```json
{
  "formula": "(hold_shares_1 + hold_shares_2 + hold_shares_3 + hold_shares_4 + hold_shares_5) / total_shares * 100",
  "inputs": ["ref-holder-1", "ref-holder-2", "ref-holder-3", "ref-holder-4", "ref-holder-5", "ref-total-shares"]
}
```

预置规则 `holder_concentration_method` 会拦截“只加 `hold_ratio` 百分比”的公式；`data_refs` 仍然负责检查数值、quote 和 `source_path`。

### 5.2 派生值 `value` 与 `formula` / `inputs` 不一致

带 `formula` 的派生 ref 当前只标记为 `partial`，并写 warning：

```text
<ref_id>: derived fact was not independently recomputed
```

校验器不会自动代入 `inputs` 复算 `value`。因此可能出现“公式和 inputs 是对的，但 value 是旧值”，后面的派生 ref 又继续引用这个错误结果。此时需要人工按依赖顺序修：

1. 基础派生 ref 的 `formula` / `inputs` 或 `value`；
2. 依赖它的派生 ref；
3. narrative 中复述的数字。

完整示例见 [`user-faq.zh-CN.md`](user-faq.zh-CN.md) Q13.1。公式自动求值属于 v1.x 能力，v1.0 仍以人工修正 + PM 审核兜底。

## 6. failure_kind 速查

| failure_kind | 含义 | 常见处理 |
|---|---|---|
| `unsupported_unit` | 单位不认识（维度与白名单见 `config/validation/units.yaml`） | 按 suggestion 给出的维度示例补单位，或修正模型写法；美元金额可使用 `美元` / `亿美元` / `万亿美元` / `billion` / `trillion` 等已支持单位。quote 只能辅助核对，不能替代数值定位 |
| `value_not_found` | 证据里找不到这个值 | 检查 quote、scale、unit、是否派生；阈值/近似表述把边界值作为 value，或改用精确值 |
| `value_scale_mismatch` | 数量级不一致，例如 10x | 对比 quote 与 report |
| `value_scale_ambiguous` | 多个可能数量级 | 人工确认正确值 |
| `derived_unverified` | 派生值缺少 formula/inputs | 补 `formula`，必要时补 `inputs` |
| `evidence_unavailable` | 引用的证据是 error / 不可用 payload | 换成有效证据，或写成数据缺口 |
| `source_path_mismatch` | source_path 指向的值不一致 | 检查 raw 路径与字段 |
| `basis_mismatch` | 字段口径与 metric/basis 不一致 | 换字段或改 basis |
| `unknown_evidence` | evidence ID 不存在 | 检查 manifest |

> `ratio`、`times`、`multiple`、`dimensionless` 现在按无量纲单位处理。quote 以 `Derived:` 开头但没有 `formula` 时，会判为 `derived_unverified`，应补 `formula` 和 `inputs`，而不是只改 `unit`。

> **文本量级提示是 warning**：`narrative_amount_scale` 只做提示，`severity=warning`、`blocking=false`，并且给出的 `new` 只是候选值（`details.requires_confirmation=true`）。它把下游文本里的亿元金额与“引用证据的全部数字”做扁平比较；大型财报数字池已收紧 plain 容差以避免巧合命中静音，但仍不能用来自动除以 10。看到该提示时先回到 `raw/ev-*.json` 找到对应科目或 data_ref，再决定是否修正；`--suggest-corrections` 只会把这类候选放进 `manual_review`，必须 `confirmed: true` 才会执行。

> **语言覆盖**：引用解析和 `data_refs` 不依赖报告语言；`data_refs` 支持美元量级单位（`美元` / `亿美元` / `万亿美元` / `billion` / `trillion` 等）和英文 `billion/million` quote。报告阶段的 `report_numeric_scale` 已做单位归一，可处理 `元/万元/亿元/亿` 与英文 `billion/million CNY` 的 10x 检查；`narrative_amount_scale` 仍只识别中文 `亿元/亿`，英文 narrative 的数量级目前依赖 PM review 与人工抽查。发版前仍需用 `--lang en-US` 真实 run 抽查金额量级和单位。

> **章节标题与语言**：默认 report preset 的 `required_sections` 使用纯数字（`1`–`7`），`validate_report()` 按标题编号校验，不依赖标题文本语言；提示词要求章节标题使用 `{{ output_language }}` 并保留编号。这样中文报告使用中文标题、英文报告使用英文标题，其他输出语言同样适用。需要按标题文本校验时仍可使用 `中文|English` alternatives。报告披露项按 `disclosure_groups` 的等价文本匹配，英文报告可以使用 `Analytical Bias` / `Analytical Stance` / `Analysis Tendency` 等，不要求出现中文短语。

> **引用占位符**：报告“撰写说明”里可能写 `ev-XXXX`、`ev-NNNN`、`ev-000X` 来说明引用格式。这些不是损坏的引用，不会触发 `unrecognized citation format` 硬错误，但会作为 **人工复核项** 写入 `report_review.json` 的 `validation.manual_review`，并由 `tradingagents validation` 的报告段展示；需要人工确认它们只是撰写说明，不是漏写的证据 ID。`ev-abc` 这类既不是数字、也不是模板占位的 token 仍然报 `unrecognized citation format`。

## 7. 是规则、模型还是数据问题

按下面顺序判断：

```text
quote 在 raw 里吗？
├── 在：继续看单位、格式、数量级
└── 不在：
    ├── value 是列表长度/比例/加总/年化等派生值 -> 模型应补 formula
    ├── value 在 raw 里但单位/格式不同 -> 规则或模型单位问题
    └── value 不在 raw 里，也不是派生值 -> 模型写错或数据缺失

raw 本身是 error / 空列表吗？
├── 是：数据缺口或 provider 问题，不应硬造 data_ref
└── 否：继续按上面的 value/quote 分支判断
```

简化记忆：

```text
raw 里有这个值 -> 规则 / 单位 / 格式问题
raw 里没有，但是算出来的 -> 派生值，补 formula
raw 里没有，也不是算出来的 -> 模型写错或数据缺失
```

## 8. 常用命令

查看某条证据完整内容：

```bash
tradingagents evidence show \
  --task-id <run_id> \
  --evidence-id ev-0028 \
  --format pretty
```

列出证据：

```bash
tradingagents evidence list --task-id <run_id>
```

汇总校验结果：

```bash
tradingagents validation --run-id <run_id>
```

生成修正建议：

```bash
tradingagents validation --run-id <run_id> \
  --suggest-corrections suggestions.json
```

预览修正：

```bash
tradingagents adjust --run-id <run_id> \
  --file suggestions.json --dry-run
```

应用修正：

```bash
tradingagents adjust --run-id <run_id> \
  --file suggestions.json
```

继续运行：

```bash
tradingagents run --resume <run_id> --config <原 run 配置>
```

## 9. 用 Python 快速查看

```python
import json
from pathlib import Path

run = Path("runs/20261209_065812_a59d04")

role = json.loads(
    (run / "outputs/sentiment_analyst.json").read_text(encoding="utf-8")
)
for item in role["fields"]["data_ref_validation"]["rejected"]:
    print(item["ref_id"])
    print("  failure_kind:", item["failure_kind"])
    print("  report:", item["report"])
    print("  quote:", item["quote"])
    print("  evidence_ids:", item["evidence_ids"])

raw = json.loads((run / "raw/ev-0028.json").read_text(encoding="utf-8"))
print(json.dumps(raw["raw_payload"], ensure_ascii=False, indent=2))
```

## 10. 修正与恢复流程

```text
run
  -> validation rejected
  -> validation --suggest-corrections suggestions.json
  -> 检查 adjustments / manual_review
  -> 填写 field / new_value / reason，设置 confirmed: true
  -> adjust --file ... --dry-run
  -> adjust --file ...
  -> run --resume <run_id> --config <原配置>
```

`suggestions.json` 里：

- `adjustments`：可自动应用的修正
- `manual_review`：需要人工确认的修正
- `recommended_field` / `alternative_fields`：修正方向提示
- `required_fields`：必须补齐的字段
- `confirmed`：人工确认标记
- `allow_unverified`：逐项人工豁免开关，默认 `false`；仅对单条 `data_refs` 生效

`manual_review` 默认是 `confirmed: false`，不会被 `adjust --file` 自动执行。如果机器无法验证、但人工已确认该条 `data_refs` 原值正确，按 §10.2 开启逐项豁免；不要用 §10.1 的全局开关绕过。

## 10.1 临时"仅校验不拦截"模式

调试验证新分析能力时，可以让规则继续运行并记录问题，但临时不阻断下游：

```dotenv
# .env 或进程环境变量
TRADINGAGENTS_VALIDATION_BLOCKING=0
```

行为：

- 所有规则照常执行，`fields.rule_validation` 仍记录 issues
- 所有 `issue.blocking` 强制为 `false`，`status` 降级为 `warning`
- `data_ref_validation.downstream_allowed` 强制为 `true`
- PM 审核的 `unresolved high-severity` 和 `impact=analysis` 问题不再阻止定稿，改为写入 `report_review.json` 的 `validation.suppressed` 和 `run.log` warning
- `finalize_report()` 的确定性校验错误（引用、章节、禁用词、披露项、字面替换未生效）不再阻止定稿：原始错误保留在 `validation.after`，抑制项写入 `validation.suppressed_errors` 和 `warnings`，`report_review.json` 状态记为 `passed`
- 首次生效时在 `run.log` 输出一次 `Validation-only mode is active` 警告

注意：

- 被抑制的审核问题仍完整保留在 attempt 历史和 `run.log`，便于事后复盘
- 恢复拦截：删除该环境变量或设为 `1`
- 该开关用于本地临时验证，不要写入默认配置或提交
- 项目级 skills 不会自动设置或建议该模式；`skills/run-audit/scripts/assess_resume.py` 检测到 `0` 时返回 `stop_validation_override` 并拒绝 resume。不要用它跑发版真实 run 验证，也不要用它绕过 `adjust` 或报告修正。
- 最终报告默认追加“附：报告修订记录”表格；`validate_report()` 和 `citation_review_notes()` 会先剥离该附录，`report_numeric_scale` 只对正文运行，因此附录中的旧值、证据 ID 和说明文字不会触发报告校验误报。

## 10.2 逐项人工确认豁免（机器无法验证、人工确认正确）

适用于解析器无法识别但证据原文正确的情况（例如 `$24. 4 billion` 中间有空格、`five data-center sites` 使用英文数词），或人工复核后确认该条引用有效、但机器仍无法验证的值。**不要手改 `raw/` 证据，也不要用 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 全局跳过校验。**

### 修正文件方式（推荐）

在 `suggestions.json` 的 `manual_review` 条目中填写：

- `confirmed: true`
- `allow_unverified: true`
- `field` / `new_value`：按原值填写即可（`old == new` 允许）
- `reason`：人工确认依据（必填）
- 保留原始 `evidence_ids`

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

`adjustments` 条目也可以逐项豁免，但同样必须同时满足 `confirmed: true` + `allow_unverified: true`；只写 `allow_unverified` 会显式报错。`adjust --file` 逐项处理，未确认的条目不会执行。

### CLI 单条方式

```bash
tradingagents adjust --run-id <run_id> \
  --role sentiment_analyst --ref-id r10 --field value --new-value 24.4 \
  --reason "证据原文为 $24. 4 billion，人工确认原值正确" \
  --evidence-id ev-0027 --allow-unverified
```

CLI 的 `--allow-unverified` 本身就是对该条 ref 的显式确认，记录为 `confirmed: true`。无论 CLI 还是文件模式，`reason` 都必须填写。

### 生效范围与失效规则

- 仅作用于 `data_refs` 的 `rejected` 项；不影响其他 `rule_validation` 规则（如 `report_numeric_scale`、`narrative_amount_scale`）、PM 审核或 finalize 确定性校验。
- 豁免记录保存 `allow_unverified`、调整后规范化完整快照 `ref_after` 和原始拒绝 `original_rejection`。
- 校验时仅对 `status=manual_override`、`allow_unverified=true`、`confirmed=true` 且当前 ref 与 `ref_after` 完全一致的记录生效；之后该 ref 任何字段（value/unit/quote/evidence_ids/period/basis 等）再变化，豁免立即失效，必须重新确认。
- 旧 run 中没有 `ref_after` 的历史 `manual_override` 记录不会自动豁免。
- `unknown_evidence`（引用不存在的证据 ID）不可豁免，必须修正 `evidence_ids`；其余 `data_refs` 失败类型可人工确认豁免。
- 豁免项从 `rejected` 移入 `exempted`；若没有其他未豁免的 rejected 项，角色状态为 `partial`（不会标记为 `verified`），`downstream_allowed=true`，可继续下游。
- 同角色其他真实错误仍照常 `rejected` 并阻断；豁免不改变默认阻断策略。
- `tradingagents validation` 的文本和 JSON 输出会显示 `exempted` 数量与明细（ref、原 failure_kind、adjustment_id、人工理由）；日志也会记录豁免摘要。
- 最终报告“附：报告修订记录”会把 `manual_override` 即使 `old == new` 也列为“人工确认豁免”，并显示原拒绝类型和人工理由；表格“原内容”列显示原值，“修订后内容”列显示“未修改（保留原值）”（英文报告为 `Unchanged (original kept)`），不重复原值。
- 豁免是人工判断替代机器判断，存在人工误判/手误风险；确认前应核对证据原文和引用。若某类 `failure_kind` 频繁被豁免，应回流为解析器或规则改进项，而不是长期依赖豁免。

## 11. 未来 UI 的对应关系

当前 CLI/JSON 已经为未来 UI 提供了稳定的数据契约：

- `failure_kind`：机器可读的失败分类
- `report` / `quote` / `evidence_ids`：问题上下文
- `recommended_field` / `alternative_fields`：修正方向
- `field` / `new_value` / `reason`：可编辑表单
- `confirmed`：人工确认状态
- `manual_adjustments` / `report/attempts`：审计记录
- `exempted` / `allow_unverified` / `ref_after`：逐项人工确认豁免及其失效快照

UI 只负责展示和触发，不应重新实现校验、修正或恢复逻辑。
