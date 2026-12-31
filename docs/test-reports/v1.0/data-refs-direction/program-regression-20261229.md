# 程序层回归验证报告（2026-12-29）

> 独立「程序层回归验证」session，**只读**：不修改生产代码/配置/模板/i18n/既有 runs/，
> 不 `git commit`，不设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`。
> 本文档仅新增本文件；所有临时输出写入 `tests/manual/data-refs-direction/out/program_regression_20261229_*`。

## 0. 结论速览

| 项目 | 结果 |
|------|------|
| 基线 `py_compile`（6 个改动文件） | ✅ 全部通过 |
| `pytest tests/evidence tests/validation tests/run tests/roles tests/cli` | ✅ **380 passed**（76.08s） |
| `selftest --suite flow` | ✅ **11/11** passed |
| 44 条反例 `inject_counterexamples.py` | ✅ **44/44** passed（0 failed） |
| BUG-DRD-001..009 程序层逐条验收 | ✅ 9/9 通过（含反例仍被拒绝） |
| 既有 run 只读回放（18 run 记录 + 002011 新 run 单独回放） | ✅ 完成；**发现 2 类新回归候选**（见 §5） |
| i18n 对齐（zh-CN / en-US） | ✅ 754/754 叶子 key，0 单边，0 占位符不一致，`validation.data_refs.*` 69/69 |
| `validation --suggest-corrections` | ✅ 无占位 `suggestion_adjustment`；manual_review 字段符合预期（2 条 `value_not_found` 无 `recommended_field` 属既有行为） |
| `adjust --dry-run` | ✅ 拒绝未验证值；`--allow-unverified` 下正确预览；未改动 runs/ |
| `skills/run-audit/scripts/assess_resume.py` | ✅ 只读正常（completed→False，analysts→True） |
| `skills/derived-value-audit/scripts/audit_derived.py` | ✅ 复用同一 `derived_refs` 求值器，结果与回放一致 |

**是否发现回归/新 bug：是，2 类（见 §5）。** 二者均属「verified → rejected」新回归，仅影响旧 run 输出（旧 run 按 README 政策不要求兼容），但其中一类（`计算` 子串误判派生）会在新 run 上误拒**直接引用**，建议修复。未改生产代码。

---

## 1. 基线与未提交状态

- HEAD：`1421cc4`（工作区未提交）
- `git status --short`：**33 项**（30 个已跟踪文件修改 + 3 个未跟踪：`docs/test-reports/v1.0/data-refs-direction/`、`tradingagents/evidence/derived_refs.py`、`tradingagents/providers/akshare/_em_client.py`）
- `git diff --stat`：`30 files changed, 3685 insertions(+), 984 deletions(-)`
- `git diff --name-only -- runs/`：**0**（runs/ 无 tracked 改动）
- 未提交状态说明：工作区含本专项改动 + 既有用户文档改动（`docs/*.md`、`AGENTS.md`）+ akshare provider 改动（`providers/akshare/*`）；本次验证未触碰任何生产文件。
- `py_compile` 通过：`tradingagents/evidence/data_refs.py`、`tradingagents/evidence/derived_refs.py`、`tradingagents/evidence/record_dates.py`、`tradingagents/validation/builtin/data_refs.py`、`tradingagents/cli/commands/validation.py`、`tradingagents/run/flow_selftest.py`

**只读约束说明**：`selftest --suite flow` 自身会在 `runs/_selftest/flow_20261229_020409/` 写入其自有用例产物（工具设计如此，且 `runs/_selftest/` 被 gitignore）；`git status --short -- runs/` 仍为 0，未改动任何既有 run。

---

## 2. 自动化回归

### 2.1 pytest

```
.venv/Scripts/python.exe -X utf8 -m pytest -q tests/evidence tests/validation tests/run tests/roles tests/cli
380 passed in 76.08s (0:01:16)
```

### 2.2 flow selftest

```
.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main selftest --suite flow --format json
11/11 scenario passed（data_refs_direct / data_refs_derived_strict 等断言全绿）
```

### 2.3 44 条反例矩阵

```
.venv/Scripts/python.exe -X utf8 tests/manual/data-refs-direction/inject_counterexamples.py \
  --out tests/manual/data-refs-direction/out/counterexamples_result_program_regression_20261229.json
total=44 passed=44 failed=0
```

（输出文件：`tests/manual/data-refs-direction/out/counterexamples_result_program_regression_20261229.json`）

---

## 3. 既有 run 只读回放

**方法**：`_program_regression_20261229_replay.py` 逐 run 逐角色，在内存 `RoleOutput` 副本上重新执行 `run_validation_rules(clone, view, role, stage="analyst_output", log=False)`，与 stored `data_ref_validation` 对比；`ref_id` 状态变化（verified/partial/rejected/exempted）与 warning 分类分别统计。
**只读**：只读 `runs/<id>/{evidence_manifest.json,raw/,outputs/}`；不写 runs/。
**锁判断**：`.run.lock` 为 OS 文件锁，进程退出后 0 字节文件仍残留；脚本改用 `RunLock(run_dir, create=False).acquire()` 探测（成功即释放，等价于 `adjust` 的只读判断，已确认不改变 `.run.lock` mtime 与 git 状态）。

### 3.1 回放总表

| run_id | ticker | 角色数 | 结论 |
|--------|--------|--------|------|
| `20261226_104932_431dfa` | 002645 | 5 | 旧规则回放：verified 17→102，partial 92→0，rejected 0→7 |
| `20261226_121526_669300` | 300308 | 4 | verified 4→86，partial 86→0，rejected 0→4（+news R12/sentiment ref_07） |
| `20261226_130426_9175ab` | 600392 | 4 | verified 12→59，partial 57→6，rejected 0→4 |
| `20261226_131233_8781b7` | 002011 | 4 | verified 9→77，partial 68→0，rejected 0→0 |
| `20261226_021308_ebf58c` | 300432 | 5 | verified 28→45，partial 55→38，rejected 0→0（+sentiment r42/r43/r44 formula_invalid 3） |
| `20261228_113750_b33b0a` | 300308 新 | 5 | **stored == replay**（0 transitions） |
| `20261228_143906_3cbadf` | 600392 新 | 4 | 旧 rejected 6 全部转 verified（BUG-DRD-007/008 修复生效） |
| `20261228_151509_88f7b7` | 600392 新 | 5 | **stored == replay**（0 transitions） |
| `20261228_131648_8365a3` | AAPL | 0 | 回放时被活动锁占用（pid=7608, started 10:39），**跳过** |
| `20261229_015408_dc45f9` | 002011 新 | 5 | 回放时被锁跳过；**随后锁释放后单独回放：stored == replay，0 transitions，0 rejected**（见 `program_regression_20261229_replay_002011_new.json`） |
| Round 12 九只（`18aa91/7070b6/9a6c5d/5e033d/ebf58c/bc818b/2f6c16/adf71b/067de0`） | 9 | 旧规则产物 | verified 816→904，partial 1695→1307，rejected **0→300**（全部为旧模型 `inputs` 写成 `name=value` 字面量 / 自然语言伪公式，严格派生校验按预期拒绝；旧 run 不计入门禁） |

**汇总**（`program_regression_20261229_replay.json`，共记录 18 个 run，其中 16 个有角色数据、1 个被锁跳过、1 个（AAPL）无角色数据）：

| 分组 | stored verified/partial/rejected/exempted | replay verified/partial/rejected/exempted | stored warnings → replay warnings |
|------|-------------------------------------------|-------------------------------------------|----------------------------------|
| 4 个触发 run（104932/121526/130426/131233） | 339 / 582 / 7 / 0 | 817 / 75 / 36 / 0 | 771 → 86 |
| 3 个新 run（113750/143906/151509） | 559 / 91 / 6 / 0 | 565 / 91 / 0 / 0 | 95 → 95 |
| Round 12 九只 | 816 / 1695 / 0 / 0 | 904 / 1307 / 300 / 0 | 2400 → 1839 |

> 注：`20261229_015408_dc45f9`（002011 新）在首次回放时被测试 session 锁定跳过；随后锁释放，单独回放结果 **stored == replay（72/4/0, 38/0/0, 20/1/0, 80/1/0, 12/0/0）**，无回归。
> 交叉校验：用仓库自带 `revalidate_old.py --run-id 20261226_121526_669300` 复跑，结果与我的回放完全一致（fund 86/0/4、market 46/0/0、news 26/11/1、sentiment 14/3/1），两种独立实现互相印证。

### 3.2 (a) 旧 rejected 现已通过/降级（13 条）

| run | role | ref_id | 旧 → 新 | 说明 |
|-----|------|--------|---------|------|
| 121526 300308 | news | R07 | rejected → **partial** | 方向词推断为负值（`跌6.38%`），warning `sign_inferred` |
| 130426 600392 | news | R08 | rejected → **partial** | `回撤超73%` 近似/阈值锚点，warning `approximate_claim` |
| 130426 600392 | sentiment | R1 | rejected → **partial** | 同上近似锚点 |
| 131233 002011 | news | R003 / R013 / R019 | rejected → **partial** | 近似/阈值锚点 |
| 131233 002011 | sentiment | `first_batch_order_scale_20261204` | rejected → **partial** | 近似锚点 |
| 143906 600392 新 | fundamentals | `r_bvps_2025fy`、`r_bvps_2026q3`、`r_ded_ni_2026q3`、`r_eps_2025fy`、`r_eps_2026q3`、`r_top3_concentration` | rejected → **verified** | BUG-DRD-007/008 修复生效（attributable 标签、period_key 季度归一） |

### 3.3 (b) verified → rejected / 新增 rejected（回归候选，逐条解释）

**verified → rejected 共 13 条**（其余新增 rejected 均为旧模型 `inputs` 写 `name=value` 字面量的严格派生拒绝，属预期，见 §3.1 与 §5）：

| run | role | ref_id | 新 failure_kind / reason_code | 解释 | 判定 |
|-----|------|--------|------------------------------|------|------|
| 121526 300308 | news | R12 | value_not_found | quote `300308 中际旭创 361.74 -4.20 3.74 1352.91` 为表格行，`361.74` 裸数字无单位词；unit=`元/股`（未注册字面单位）要求字面单位词，裸数字不匹配。**前序 after-fix 复验（`_revalidate_after_fix_summary.txt` L16/L19）已记录同结果**，非本次回放新引入 | ⚠️ 设计性收紧（既有 after-fix 行为） |
| 121526 300308 | sentiment | ref_07 | value_not_found | 同 R12 | ⚠️ 同上 |
| 014202 600519 | news | r41 / r42 / r43 | value_not_found | 值 `-0.16/-0.29/-0.54 %`，quote `上证指数低开0.16%…`；**`低开` 不在 `_NEGATIVE_DIRECTION_PATTERN`**，`涨跌幅` 属 signed 类，无 `跌/下降` 方向词 → 无符号推断、无 opposite → value_not_found | 🐞 **新回归候选 1**（方向词缺口） |
| 014104 601138 | news | R32 / R33 | derived_unverified / formula_invalid（missing_formula） | 直接引用（formula=""、inputs=[]），quote 含「按Token**计算**的奶茶钱」→ `quote_derived_marker` 命中「计算」→ `is_derived=True` → `parse_derived_spec` 无 formula → `formula_invalid`。R32 的 2500.0 在 quote 中**逐字精确匹配**（`_match_direct_in_text` matched=True, exact=True） | 🐞 **新回归候选 2**（派生判定误路由） |
| 025245 002959 | sentiment | r05/r07/r08/r14/r15/r18 | value_not_found / opposite_direction | 值为正（5.03 等），quote 含「下跌/跌」，metric 含「涨跌幅」（signed 类）→ 按 BUG-DRD-003 规则应拒绝 | ✅ 预期收紧（非回归） |

### 3.4 (c) warning 变化（摘要）

- 旧规则大量 `period_basis` / `quote_not_verbatim` / `derived_not_recomputed` warning（旧 run 未逐字 quote 时）；新规则下：
  - 旧 run 直接引用走 `source_path`/证据全文时降级为 `partial + source_path_recovered` / `approximate_claim` / `sign_inferred` / `negative_magnitude` / `count_array_length` 等更精确的 warning 类别；
  - 严格派生通过后 `derived_not_recomputed` warning 消失（改为 verified/partial 与 reason_code）；
  - 4 个触发 run 的 warnings 总数 771 → 86（`quote_not_verbatim`/`period_basis` 大幅减少）。
- 典型变化见 `tests/manual/data-refs-direction/out/program_regression_20261229_summary.txt`（逐角色 `warnings before/after`）。

### 3.5 无法读取/跳过的 run

- `runs/20261229_015408_dc45f9`：首次回放时被锁（pid=15248）跳过 → **后续单独回放成功**（0 transitions）。
- `runs/20261228_131648_8365a3`（AAPL）：回放时被锁（pid=7608，started 10:39）跳过；`outputs/` 仅有 `orchestration_plan.json`，无可回放角色。
- `runs/_selftest`、`runs/_test_bridge`：非业务 run，未回放。

---

## 4. BUG-DRD-001..009 程序层逐条验收

脚本：`tests/manual/data-refs-direction/out/_program_regression_20261229_bugs.py`
输出：`tests/manual/data-refs-direction/out/program_regression_20261229_bugs.json`

| bug | 验收点（来自 bug yaml expected/reproduction） | 结果 |
|-----|-----------------------------------------------|------|
| 001 | `_label_matches_basis`：营业总收入/毛利率/ROE/资产负债率/经营现金流量净额/商誉/基本每股收益/净利润 + consolidated → True；归母净利润/归属于母公司股东的净利润/attributable net income + consolidated → False；净利润 + attributable → False | ✅ `all_ok=true` |
| 002 | `record_date_key([{'报告日':'20260930','公告日期':'20261030'}]) == '报告日'`；300308 `R_ASSETS_2026Q3` / `R_ASSETS_2025Q4` 只读复验 → verified | ✅ |
| 003 | R08/ref_04 → partial + `approximate_claim`；R029/r11/r31 → verified；r22 → partial；R07 → partial + `sign_inferred`；R07 改 `value=+6.38`（显式反号）→ **rejected / opposite_direction**；`_match_direct_in_text(73.0,'%','较历史高点回撤超73%')` → matched=True, approximate=超73%, opposite=None；`_opposite_direction_mentions(...)` → `[]` | ✅ |
| 004 | 300308 sentiment `ref_10`（超百家）→ partial + `approximate_claim`；`_threshold_claims` 返回 `超百家`（bound=100 家）；R08 `_matching_threshold_claim` → `超73%` bound=73.0 | ✅ |
| 005 | 600392 `r_ocf_to_np`（basis_mismatch）/ `r_st_cover_gap`（dimension_mismatch）→ `suggestion_adjustment` 均为 **null**（无占位）；`r_current_ratio` / `R_OCF_NI_2025` → 通过 | ✅ |
| 006 | 300308 新 `r_eps_26q3`、`r_bvps_26q3`、sentiment `r17` → 全部 **verified** | ✅ |
| 007 | 600392 新 `r_ded_ni_2026q3`、`r_eps_2026q3`、`r_bvps_2026q3`、`r_eps_2025fy`、`r_bvps_2025fy` → **verified**；反例：净利润+attributable→False，归母净利润+consolidated→False，扣非净利润/扣除非经常性损益后的净利润/基本每股收益/每股净资产 + attributable→True | ✅ `negative_all_ok=true` |
| 008 | `derived_refs.period_key`：`2026Q3`/`2026-09-30`/`20260930`/`2026年9月30日`/`2026/09/30` → `2026Q3`，`2025-12-31`→`2025Q4`；`r_top3_concentration`/`r_holder1_shares`/`r_wang_shares_20260930`/`r_huang_shares_20260930`/`r_total_shares` → **verified** | ✅ |
| 009 | 600392 新 `r072` / `r073` → **verified**；反例：`period` 改为 `1999-01-01` → **rejected / source_path_mismatch**（仍被拒绝） | ✅ |

**互相回退检查**：001–009 的修复点分布在 `_label_matches_basis`、`record_date_key`、`_opposite_direction_mentions`/`_match_direct_in_text`、`_threshold_claims`/`_approximation_claims_in_text`、`_derived_suggestion_adjustment`、`derived_refs.period_key`、`source_path` 多日期字段匹配，全部通过上述 9 组验收 + 44 反例 + 380 pytest，未发现互相回退。

---

## 5. 新回归/新 bug 记录（未改生产代码）

### 5.1 回归候选 1：`低开`/`高开` 不在方向词表 → signed 涨跌幅类直接引用被误拒

- **位置**：`tradingagents/evidence/data_refs.py::_NEGATIVE_DIRECTION_PATTERN`（L1164-1168）
- **现象**：`_match_direct_in_text(-0.16, '%', '上证指数低开0.16%', metric='上证指数开盘涨跌幅')` → `matched=False`；把 quote 换成 `跌0.16%` 则 `matched=True, sign_inferred=True`。
- **最小复现**：

```python
from tradingagents.evidence import data_refs as d
d._match_direct_in_text(-0.16, "%", "上证指数低开0.16%", metric="上证指数开盘涨跌幅")
# -> {'matched': False, ...}；而 '跌0.16%' -> matched=True
```

- **影响**：旧 run `20261225_014202_18aa91` news r41/r42/r43 从 verified 变 rejected（value_not_found）；新 run 若模型写「低开/高开」也可能被误拒（旧规则下可过）。
- **建议**：在 `_NEGATIVE_DIRECTION_PATTERN` 增加 `低开|高开|走低|走高`（并考虑英文 `open lower/higher`）；或对 signed 类指标做更宽的方向词覆盖。
- **备注**：当前仅影响旧 run 输出（旧 run 不要求兼容），但属真实方向词缺口。

### 5.2 回归候选 2：`quote` 中出现「计算」等普通词 → 直接引用被误判为派生

- **位置**：`tradingagents/evidence/data_refs.py::_looks_derived`（L2261-2284，`quote` 含 `计算/公式/推算/推导/derived` 即 True）与 `is_derived = bool(formula or inputs or quote_derived_marker or _quote_has_calculation(ref))`（L4406-4412），且 `is_derived` 判定在 `_direct_evaluate` **之前**。
- **现象**：601138 news `R32`（DeepSeek 目标估值 2500.0 亿美元）quote 为「一家年化收入约10亿美元、正以2500亿美元目标估值冲刺科创板IPO的公司，开始向普通用户收取按Token计算的“奶茶钱”。」→ 含「计算」→ `is_derived=True` → `parse_derived_spec` 无 formula → `derived_unverified / formula_invalid (missing_formula)`；而 `_match_direct_in_text(2500.0, '亿美元', quote)` = matched=True, exact=True（直接可验证）。R33 同。
- **最小复现**：

```python
r = {"metric": "DeepSeek目标估值", "value": 2500.0, "unit": "亿美元", "period": "2026-12-26",
     "basis": "板块", "evidence_ids": ["ev-0005"],
     "quote": "一家年化收入约10亿美元、正以2500亿美元目标估值冲刺科创板IPO的公司，开始向普通用户收取按Token计算的“奶茶钱”。"}
d._looks_derived(r)   # -> True（因 quote 含「计算」）
# 若 quote 去掉「计算」二字 -> False，直接匹配为 verified
```

- **影响**：旧 run `20261226_014104_5e033d` news R32/R33 从 verified 变 rejected；新 run 中模型 quote 引用含「计算」的正常新闻文本也会误拒（**这是对直接引用的误伤**）。
- **建议**：`quote_derived_marker` 仅在 quote 同时具备公式特征（`=`、`/`、`*`、`+`、`-` 或 `Derived:`/`公式`/`推算`/`推导`）时才判派生；或把 `is_derived` 判定延后到直接匹配失败之后（与旧逻辑一致），并在 `_looks_derived` 中排除普通中文「计算」词（如「按Token计算」「计算方式」）。
- **备注**：`tests/evidence/test_data_refs.py::test_looks_derived_recognizes_ratio_metrics_and_derived_quotes` 只测了 `Derived:` 前缀，未覆盖「计算」子串误判。

### 5.3 其他观察（非回归）

- **300308 R12 / sentiment ref_07**（`元/股` 裸数字）：quote 表格行 `361.74 -4.20 3.74 1352.91` 无单位词；按「未注册单位只认字面单位」规则判 value_not_found。该结果在前序 after-fix 复验中已存在，属设计收紧，但**值得确认**：表格行场景是否应允许 `元/股` 裸数字（否则新 run 中新闻表格类报价会持续被拒）。建议产品/程序层确认口径。
- **`manual_review` 的 2 条 `value_not_found` 无 `recommended_field`**（300308 news R12、sentiment ref_07）：`required_fields=["field","new_value","reason"]` 但 `recommended_field=""`、`alternative_fields=[]`。这是既有行为（`value_not_found` 不属于派生拒绝），不影响「无占位 suggestion_adjustment」结论。
- **`20261228_131648_8365a3`（AAPL）**：`outputs/` 仅有 `orchestration_plan.json`，且回放时被另一 session 的活动锁占用（pid=7608），未回放；`runs/20261229_015408_dc45f9`（002011 新）回放时被锁跳过，后单独回放完成（0 transitions）。

---

## 6. 外围检查明细

### 6.1 i18n 对齐

- `zh-CN.yaml` / `en-US.yaml`：叶子 key **754 / 754**；单边 key **0**；非字符串叶子 **0**；占位符 `{name}` 不一致 **0**；`validation.data_refs.*` **69 / 69**。
- （由一次性只读脚本计算，未改 i18n 文件。）

### 6.2 `validation --suggest-corrections`

对 6 个 run 输出到 `tests/manual/data-refs-direction/out/program_regression_20261229_suggest_*.json`：

| run | adjustments | manual_review | report_fixes | 占位 suggestion_adjustment |
|-----|-------------|---------------|--------------|----------------------------|
| 130426_9175ab | 0 | 4 | 0 | 0 |
| 121526_669300 | 0 | 6 | 0 | 0 |
| 104932_431dfa | 0 | 26 | 0 | 0 |
| 131233_8781b7 | 0 | 0 | 0 | 0 |
| 113750_b33b0a / 143906_3cbadf / 151509_88f7b7 | 0 | 0 | 0 | 0 |

- **无占位 `suggestion_adjustment`**（formula="" / inputs=[] / no-op basis 均未出现）。
- `manual_review` 字段符合预期：`confirmed:false`、`allow_unverified:false`、`required_fields`、空 `field`/`new_value`/`reason`；派生类给出 `recommended_field`（`period`/`inputs`/`basis` 等）与 `alternative_fields`；2 条 `value_not_found` 无 `recommended_field`（既有行为）。

### 6.3 `adjust --dry-run`（仅预览，未改 runs/）

- `adjust --run-id 20261226_121526_669300 --role news_analyst --ref-id R12 --field value --new-value 361.74 --reason ... --dry-run` → 正确**拒绝**（未验证值需 `--allow-unverified`）。
- 加 `--allow-unverified` 后 → `预览修正 adj-0001：news_analyst/R12.value 361.74 -> 361.74`（V-005 豁免流程可预览）。
- 验证：`runs/20261226_121526_669300/outputs/news_analyst.json` mtime 保持 `12/26 20:48:08`，`git status --short -- runs/` = 0。

### 6.4 resume gate / `assess_resume.py`（只读）

| run | resume_allowed | phase | blocked_roles |
|-----|----------------|-------|---------------|
| 121526_669300（300308） | True | analysts | news_analyst（旧状态） |
| 113750_b33b0a（300308 新） | False | completed | — |
| 143906_3cbadf（600392 新） | True | analysts | fundamentals_analyst（旧状态） |
| 151509_88f7b7（600392 新） | False | completed | — |
| 014202_18aa91（600519） | False | completed | — |

脚本只读，未修改任何 run，`validation_blocking.value="1"`（未设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`）。

### 6.5 `skills/derived-value-audit/scripts/audit_derived.py` 抽查

- 对 `runs/20261226_121526_669300` 的 fundamentals 角色抽查：`evaluator: tradingagents.evidence.derived_refs`（**与运行时同一求值器**），`checked_derived_refs: 5`，`findings: 0`，`unevaluable: 3`（`R_TOTAL_SHARES_DERIVED_2026Q3` dimension_mismatch + `R_TOP5_CONC_2026Q3`/`R_TOP10_CONC_2026Q3` input_missing 链式），与回放结果一致。
- 输出：`tests/manual/data-refs-direction/out/program_regression_20261229_derived_audit_300308.json`。

---

## 7. 未覆盖项与限制

- 未跑全新 LLM 全流程（按约束不做）；新 run 的验证只基于测试 session 已完成的两个 run（`20261228_113750_b33b0a`、`20261228_143906_3cbadf`、`20261228_151509_88f7b7`、`20261229_015408_dc45f9`）的 stored 输出。
- 回放时 `20261228_131648_8365a3`（AAPL）与首次的 `20261229_015408_dc45f9` 被活动锁占用，未纳入首次回放（后者后续单独回放）。
- 旧 run 回放仅作诊断（README 政策：旧 run 可直接丢弃、不迁移、不 resume、不要求兼容），不计入验收门禁。
- `tests/` 被 gitignore，新增的输出/脚本仅本地留存，未加入版本控制（未改忽略策略）。

---

## 8. 建议

1. **修复回归候选 2（优先）**：`is_derived` 的「计算」子串判定应限定为公式上下文（含运算符/`Derived:` 前缀），否则新 run 的直接引用（quote 含普通中文「计算」）会被误拒。
2. **修复回归候选 1**：`_NEGATIVE_DIRECTION_PATTERN` 增加 `低开/高开` 等开盘方向词（或对 signed 类指标统一做更宽的方向词覆盖）。
3. **确认 `元/股` 裸数字口径**（300308 R12 / ref_07）：若希望新闻表格行报价可过，需要在「未知单位只认字面单位词」与「同值同单位即接受」之间给出明确规则。
4. 若采用上述修复，建议补两条最小单测（`低开0.16%` 的 signed 指标；quote 含「计算」的直接引用），并重跑 44 反例 + flow selftest + 定向 pytest 防回退。

---

## 附：本次验证产出文件（均在 `tests/manual/data-refs-direction/out/`）

- `program_regression_20261229_replay.json`（18 run 回放对比）
- `program_regression_20261229_replay_002011_new.json`（002011 新 run 单独回放）
- `program_regression_20261229_summary.txt`（逐角色 transitions/warnings 明细）
- `program_regression_20261229_bugs.json`（BUG-DRD-001..009 验收）
- `program_regression_20261229_suggest_*.json/.txt`（suggest-corrections 输出与检查）
- `program_regression_20261229_resume_*.json`（assess_resume 只读输出）
- `program_regression_20261229_derived_audit_300308.json`（derived-value-audit 抽查）
- `program_regression_20261229_revalidate_old_summary/details.txt`（revalidate_old 交叉校验）
- `counterexamples_result_program_regression_20261229.json`（44/44 反例）
- 只读脚本：`_program_regression_20261229_{replay,bugs,summary,suggest,scan}.py`
