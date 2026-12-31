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

按单一入口分两条流水线（见 §6.8.9 / §5.2）：

1. **绑定检查**：evidence ID 是否存在、证据是否可用、是否情景假设；
2. **直接引用**：引用带 `formula`/`inputs` 或计算标记时走派生，否则按“quote/映射 → source_path → 证据全文兜底 → 近似/阈值/方向 → 跨维度/10x/精度拒绝”核对 `value`/`unit`/`quote`/`source_path` 与证据内容一致（未注册单位只要字面一致即可，不查注册表）；
3. **派生计算**：`formula` 必须是普通四则算式，`inputs` 引用同角色 `ref_id`，严格检查公式、输入、量纲、期间/口径、近似输入精度与容差；
4. **`unit`、`period`、`basis`**：直接引用与证据原文/字段口径一致，派生要求输出与输入一致。

结果状态：`verified`（精确/等价直接引用或严格派生通过）、`partial`（近似/阈值/方向推断/全文兜底/路径唯一恢复/情景假设/近似输入派生/人工确认豁免，不阻断）、`rejected`（绑定失败、硬冲突、公式/量纲/期间/精度错误，阻断下游）。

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
| `failure_kind` | 失败类型（见 §6） |
| `reason_code` | 失败原因码（直接引用/派生均可能填写） |
| `report` | 模型声称的 metric / value / unit / period / basis |
| `quote` | 模型给出的原文片段 |
| `evidence_ids` | 引用了哪条证据 |
| `closest_matches` | 校验器在证据里找到的相近数字 |
| `suggestion` | 修正方向 |
| `suggestion_adjustment` | 可应用的字段修正（`field`/`new_value`/`reason`，派生失败通常带重算值） |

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

当时的 `run.log`（旧版校验器；当前直接引用不再因未注册单位拒绝，日期/周期单位按非数值单位处理）：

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

这是**旧版规则问题**（v1.0 发版前的 §6.8.9 调整已修复）：直接引用不再要求单位进注册表，`YYYYMMDD` / `YYYY-MM-DD` 等日期格式按非数值日期单位识别；数值与单位在 quote 中字面一致即 `verified`（无逐字 quote 时证据全文兜底 `partial`）。

当前结果：

```text
news_article_date: verified
```

> **直接引用不再以单位注册表为门槛（§6.8.9）**：直接引用按证据内容核对——同值同单位字面匹配即接受，即使单位未收录于 `config/validation/units.yaml`（例如 `万手`、`手`、`元/股`）；`units.yaml` 只用于**已注册同维度单位**的等价换算（元↔亿元、美元↔亿美元、`成↔%`、`ratio↔%`）和派生计算的量纲代数，v1.0 冻结不变、不提供用户/插件覆盖。金额单位同时支持人民币和美元量级：`美元`、`千美元`、`万美元`、`百万美元`、`十亿美元`、`万亿美元`，以及 `million` / `billion` / `trillion` / `mn` / `bn` / `m` / `b`。当 quote 中出现**同维度**金额时，`data_refs` 会按单位倍率比较；report 值与 quote 金额只在 10x / 0.1x 关系时会判为 `value_scale_mismatch`，并在 suggestion 中给出按 ref 单位换算后的正确值（例如 `8 亿美元` vs `$8 billion` → 建议 `80 亿美元`）。未知单位不做跨单位换算，只认字面相等。日期/周期写法（`YYYYMMDD`、`年`、`季度`、`年月`）按非数值单位处理：有逐字 `quote` 时 verified，否则 partial 并记录 warning。`年季`、`年份` 等自然写法由 `corrections` 纠偏为 `季度`、`年`。百分比与十进制比例视为同一数值：`27.6 %` 可与证据中的 `0.276` 匹配（证据数字乘以 100 后比较），`142.3 %` 也可匹配 `1.423`；报告不需要为了通过校验把百分比改写成 `0.276 ratio`。
>
> **匹配顺序（防阈值劫持）**：① 逐字/映射 `quote` → ② `source_path`（含字符串字段内检索数值+单位）→ ③ 证据全文兜底（只给 `partial + warning`）→ ④ 近似/量级/阈值锚点 → ⑤ 10x/跨维度/精度造假拒绝。quote 中与 ref 无关的阈值（如 `-6.38%` 旁边的“回撤超70%”）不会劫持整条 ref。

### 4.1 阈值/定性表述与近似锚点（“超千万元”“近千万”“近九成”“近52万手”“千万级”）

中文新闻常用“超千万元”“近千万”“至少 3 家”“不足 5%”“千万级”“近九成”“近52万手”等阈值、量级或近似表达。这类内容没有逐字出现的精确数值，但锚点本身是可解析的：

- 解析 quote 中的常见阈值/近似得出锚点值（如“超千万元” → `1000 万元`，“近52万手” → `52 万手`，“近九成” → `90 %`，“千万级” → `1000 万元`）；
- 如果 `data_ref.value` 等于该锚点值，标记为 `partial`，写入 `threshold_claims` 和 warning（`warn_approximate_claim`），**不阻断下游**；报告应保留原文定性表述，不改写成更精确的数字；
- **概念转精确值拦截**：无 `formula`/`inputs` 与证据精确值支撑，把“近九成”改写成 `89.3 %`、`1050 万元` 或 `52.3 万手` 会判 `precision_unverified` 拒绝；
- 数值与锚点不一致且没有精确证据匹配时，`rejected`，`failure_kind=value_not_found`，按 `[reason_code]` 与 suggestion 改 `value` / `unit` 或补 `formula` / `inputs`；
- 方向词推断符号：quote 写“跌6.38%”而 ref 为 `-6.38 %`，接受并判 `partial + sign_inferred` warning；原文明确写“涨6.38%”而 ref 为负则按相反方向拒绝；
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

不是单纯单位问题，而是缺少可求值的派生声明。`formula` 必须是仅含数字、输入 ref_id、括号和 `+ - * /` 的普通算式，且 `inputs` 列出算式用到的同角色 ref_id（函数调用、自然语言、属性访问会被判 `formula_invalid`）。应改为引用证据中可验证的 base ref 再写明算式，例如：

```json
{
  "field": "formula",
  "new_value": "post_count - len_stalled",
  "reason": "post_count 3 减去 stalled 列表长度 1 = 2（需在 data_refs 中提供对应 base ref）"
}
```

同时补齐 `inputs`（例如 `["post_count_ref", "len_stalled_ref"]`）。严格求值通过后状态为 `verified`；若任一输入是近似/阈值 partial，输出只能保持近似表述并降级 `partial + warning`，不能产出精确 `verified`。公式/输入/量纲/期间错误按 `[reason_code]` 修正 `formula`/`inputs`/`value`/`unit`，不要用 `--allow-unverified` 豁免绕过。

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

### 5.2 派生值严格校验（`value` 与 `formula` / `inputs` 不一致）

带 `formula`/`inputs`、quote 以 `Derived:`/`计算` 等开头、或含计算式的 ref 走**严格派生校验**（`tradingagents/evidence/derived_refs.py`，与 `skills/derived-value-audit` 共用同一实现），不再只标 `partial`：

- `formula` 必须是普通四则算式（数字、输入 ref_id、括号、`+ - * /`、一元负号；`×`/`÷` 与全角符号归一化），函数调用/自然语言/属性访问判 `formula_invalid`；
- `inputs` 必须非空，列出算式用到的**同角色** `ref_id`（可加显式数字常量）；缺失或引用不存在的 ref 判 `input_missing`（`unbound_names` / `missing_refs`）；
- 输入递归求值并检测循环依赖；输入单位必须可在 `units.yaml` 做量纲代数（未知单位仅允许同单位相除约掉），输出单位必须与结果维度兼容；
- `%` 输出允许两种确定性写法：公式结果等于 `value`（已乘 100），或 `ratio = value / 100`；
- 期间/口径：双方可归一且明确不一致才拒绝（`period_mismatch` / `basis_mismatch`），不可解析文本 period 只记 warning。期间归一识别语义等价写法（季度标签与对应季度末日期等价，如 `2026Q3` ↔ `2026-09-30`/`20260930`/`2026年9月30日`；真实期间不同仍拒绝）；口径比较区分会计口径（`consolidated`/`attributable`）与来源类别标签（`major_holders`/`share_capital`/`holder_record` 等）：同一期间、同一股本口径的持股数/总股本比率不因来源类别标签不同而误拒，但会计口径混用（归母 vs 合并）或输出会计口径与输入不一致仍拒绝；
- 容差为相对 1% 与比例绝对 0.01，10x 错误不会通过；
- 近似/阈值 partial 输入不得产出精确 `verified`：保留近似表述可 `partial + warning`，否则 `precision_unverified` 拒绝。

失败统一为 `failure_kind=derived_unverified` + `reason_code`（`formula_invalid`、`input_missing`、`dimension_mismatch`、`period_mismatch`、`basis_mismatch`、`value_mismatch`、`unit_mismatch`、`unknown_unit`、`precision_unverified`、`cycle`），rejection 带 `suggestion_adjustment`（推荐改 `formula`/`inputs`/`value`/`unit` 及重算值）。`tradingagents validation` 的文本/JSON 会显示 `[reason_code]`，`--suggest-corrections` 按 `_DERIVED_REASON_RECOMMENDED_FIELDS` 生成修正方向。按 `suggestion_adjustment` 修正或按依赖顺序重算后重新 `validation` 即可；完整示例见 [`user-faq.zh-CN.md`](user-faq.zh-CN.md) Q13.1。公式/量纲/期间/精度错误应修改 `formula`/`inputs`/`value`/`unit`，不要用 V-005 `--allow-unverified` 豁免绕过（豁免仅保留为人工兜底，`unknown_evidence` 除外任何 failure_kind 技术上仍可人工确认）。

## 6. failure_kind 速查

> 直接引用与派生计算的失败均带 `reason_code`；`validation` 文本/JSON 展示 `<ref_id>: <failure_kind> [<reason_code>]`。旧 key `unsupported_unit` 仅为展示兼容保留。

| failure_kind | 含义 | 常见处理 |
|---|---|---|
| `value_not_found` | 值不在 quote/source_path/证据中，或方向/量级冲突 | 检查 quote、scale、unit、是否派生。用 `adjust` 修正 `value` / `unit` / `quote`；`closest_matches` 给出证据中相近数字。未注册单位字面不等时也落在这里（不再用 `unsupported_unit`） |
| `value_scale_mismatch` | 同维度已知单位下存在 10x / 0.1x 候选 | 对比 quote 与 report；按 suggestion 给出换算后的正确值，属于硬错误不可用近似绕过 |
| `value_scale_ambiguous` | 多个可能数量级 | 人工确认正确值后 `adjust` |
| `unit_dimension_mismatch` | 报告单位与证据同位置单位维度冲突（如 `%` vs 元、股数 vs 金额） | 恢复证据原文单位或修正 `unit` / `value`；跨维度不能靠字面兜底 |
| `precision_unverified` | 近似/阈值原文被无依据改写成更精确的数字（如“近九成”→89.3%） | 恢复原文锚点值（90%）并保留定性表述，或补 `formula`/`inputs` 与证据精确值 |
| `derived_unverified` | 派生 ref 未通过严格校验；看 `reason_code` 与 `[reason_code]` 展示 | 按 `reason_code` 改 `formula` / `inputs` / `value` / `unit`，或补 `formula`+`inputs`；`suggestion_adjustment` 给出字段与重算值 |
| `evidence_unavailable` | 引用的证据是 error / 不可用 payload | 换成有效证据，或写成数据缺口 |
| `source_path_mismatch` | source_path 指向的字段值/期间不一致且无法在当前视图内唯一恢复（记录含 公告日期/变动期间 等多个日期/日期区间字段时，period 匹配任一日期字段或落在区间内即视为与记录一致） | 检查 raw 路径、字段与 period；若同证据内能唯一恢复到正确路径，降级 `partial + source_path_recovered` |
| `basis_mismatch` | 字段口径与 metric/basis 不一致（同比 vs 环比、归母 vs 合并、当月 vs 累计等） | 换字段或改 basis；语义冲突字段不因数值碰巧相等而放行 |
| `unknown_evidence` | evidence ID 不存在 | 检查 manifest；不可人工豁免 |

> 下表列出**当前仍可出现的 failure_kind**；旧 key `unsupported_unit` 仅为展示兼容保留（直接引用不再因未注册单位拒绝），新输出不会再以它作为主拒绝类型。`value_scale_mismatch` / `value_scale_ambiguous` / `unit_dimension_mismatch` / `precision_unverified` 的原因码与 `closest_matches` 见 rejection 的 `reason_code` 字段和 `validation` 输出 `<ref_id>: <failure_kind> [<reason_code>]`。
>
> **直接引用 partial（不阻断）原因**：近似/阈值锚点（`approximate_claim`）、方向词推断符号（`sign_inferred`）、等价单位换算、证据全文兜底扫描、`source_path` 当前视图唯一恢复（`source_path_recovered`）、情景假设（`scenario_claim`）。`partial` 不阻断下游，但报告应保留近似/定性措辞，不能据此推出精确数字。
>
> **派生 `reason_code` 速查**：`formula_invalid`（语法错/自然语言/函数调用）、`input_missing`（inputs 缺失或引用不存在的 ref）、`dimension_mismatch`（加法跨维度或输出单位维度不兼容）、`unit_mismatch`（输出单位与结果量纲不符/未知单位参与派生）、`period_mismatch`、`basis_mismatch`、`value_mismatch`（计算结果与 value 不一致，带 `computed` 与容差）、`precision_unverified`（近似输入产出精确值）、`cycle`（循环依赖）。
>
> `ratio`、`times`、`multiple`、`dimensionless` 按无量纲单位处理。quote 以 `Derived:`（或 `计算`/`公式`/`推算`/`推导`）开头但没有合法 `formula` 时，判 `derived_unverified`（`formula_invalid`/`input_missing`），应补 `formula` 和 `inputs`，而不是只改 `unit`。
>
> **人工修正优先级**：`data_ref_validation.rejected` 的 `suggestion_adjustment` 给出推荐字段（`formula`/`inputs`/`value`/`unit`）与重算值，可由 `adjust --file` 应用；`--suggest-corrections` 会按 `_DERIVED_REASON_RECOMMENDED_FIELDS` 映射到 `manual_review` 的 `recommended_field` / `alternative_fields`。`validation` 的 `--lang zh-CN` / `--lang en-US` 均输出 `[reason_code]`。

> **文本量级提示是 warning**：`narrative_amount_scale` 只做提示，`severity=warning`、`blocking=false`，并且给出的 `new` 只是候选值（`details.requires_confirmation=true`）。它把下游文本里的亿元金额与“引用证据的全部数字”做扁平比较；大型财报数字池已收紧 plain 容差以避免巧合命中静音，但仍不能用来自动除以 10。看到该提示时先回到 `raw/ev-*.json` 找到对应科目或 data_ref，再决定是否修正；`--suggest-corrections` 只会把这类候选放进 `manual_review`，必须 `confirmed: true` 才会执行。

> **语言覆盖**：引用解析和 `data_refs` 不依赖报告语言；`data_refs` 支持美元量级单位（`美元` / `亿美元` / `万亿美元` / `billion` / `trillion` 等）和英文 `billion/million` quote。报告阶段的 `report_numeric_scale` 已做单位归一，可处理 `元/万元/亿元/亿` 与英文 `billion/million CNY` 的 10x 检查；`narrative_amount_scale` 仍只识别中文 `亿元/亿`，英文 narrative 的数量级目前依赖 PM review 与人工抽查。发版前仍需用 `--lang en-US` 真实 run 抽查金额量级和单位。

> **章节标题与语言**：默认 report preset 的 `required_sections` 使用纯数字（`1`–`7`），`validate_report()` 按标题编号校验，不依赖标题文本语言；提示词要求章节标题使用 `{{ output_language }}` 并保留编号。这样中文报告使用中文标题、英文报告使用英文标题，其他输出语言同样适用。需要按标题文本校验时仍可使用 `中文|English` alternatives。报告披露项按 `disclosure_groups` 的等价文本匹配，英文报告可以使用 `Analytical Bias` / `Analytical Stance` / `Analysis Tendency` 等，不要求出现中文短语。

> **引用占位符**：报告“撰写说明”里可能写 `ev-XXXX`、`ev-NNNN`、`ev-000X` 来说明引用格式。这些不是损坏的引用，不会触发 `unrecognized citation format` 硬错误，但会作为 **人工复核项** 写入 `report_review.json` 的 `validation.manual_review`，并由 `tradingagents validation` 的报告段展示；需要人工确认它们只是撰写说明，不是漏写的证据 ID。`ev-abc` 这类既不是数字、也不是模板占位的 token 仍然报 `unrecognized citation format`。

## 7. 是规则、模型还是数据问题

按下面顺序判断：

```text
quote 在 raw 里吗？
├── 在：继续看数值/单位/量级；值等于锚点时 partial（近似/阈值），明确 10x/跨维度/方向相反/精度造假则 rejected
└── 不在：
    ├── ref 有 formula/inputs 或计算标记 -> 严格派生：公式/输入/量纲/期间/容差/近似输入；失败看 [reason_code] 修正 formula/inputs/value/unit
    ├── value 是列表长度/比例/加总/年化等派生值但没写 formula -> 模型应补 formula + inputs
    ├── value 在 raw 里但单位/格式不同 -> 已注册同维度单位等价换算 verified；未知单位仅字面匹配，不再因未注册拒绝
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
- 派生公式/量纲/期间/精度错误（`derived_unverified` 的各 `reason_code`）和直接引用的 `precision_unverified` **应优先修正 `formula`/`inputs`/`value`/`unit` 或恢复原文锚点值，不应使用豁免绕过**；豁免只是人工兜底，技术上除 `unknown_evidence` 外仍可对任何 `failure_kind` 逐项确认。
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
