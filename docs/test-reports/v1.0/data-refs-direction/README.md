# data_refs 校验方向调整：验证计划与基线清单

> 角色：独立验证测试 session（`ses_d4ac34961ffegovX5RYkOvVC3E`，模型 `MagPie/workbuddy-ai/deepseek-v4.1-flash`）
> 对应任务书：`.planning/tasks/prerelease-20261226-round12-validation-direction.md`（§「用户补充确认（2026-12-27）」「讨论组结论与最终实施方案（2026-12-27）」「E. 2026-12-27 用户补充简化」）
> 代码调整 session：`ses_d4ac3494cffeVent7yOcnyBJZb`（2026-12-29 起新 BUG 改发新代码 session `ses_d43431730ffdv4BWbVO367ZDaW`；已修复的 007/008/009 按当前验收继续）
> 当前状态：**已验收通过（2026-12-29）**。BUG-DRD-001..012 全部 `fixed_verified`；44/44 反例矩阵、flow selftest 11/11、pytest 380 passed、i18n 754/754 对齐；C1/C2/C3/C4/C5 全部通过。四只全新真实 run 均完成报告审计且 `rejected=0`：300308 `20261228_113750_b33b0a`、600392 `20261228_151509_88f7b7`、AAPL 英文 `20261228_131648_8365a3`、002011 `20261229_015408_dc45f9`（详见 §8）。程序层只读回归报告见 `program-regression-20261229.md`；非阻断观察项（英文报告免责声明模板硬编码中文、`走低/走高` 及英文方向词、`计算方式` 派生标记、300308 表格行 `元/股` 裸数字路径）见文末观察项与 §9。旧 run 丢弃不迁移。

### 已回传程序问题（`docs/test-reports/v1.0/data-refs-direction/bugs/`）

| 编号 | 级别 | 摘要 |
|------|------|------|
| BUG-DRD-001 | blocker | `_label_matches_basis` 对 `basis=consolidated` 仅接受净利润类标签，非净利润字段（营业总收入/毛利率/ROE/资产负债率/经营现金流/商誉/EPS 等）全部误报 `basis_mismatch`（002011 27 条、300308 31 条） |
| BUG-DRD-002 | blocker | `RECORD_DATE_KEYS` 缺 `报告日`，akshare 财报宽表 CSV 落到 `公告日期`，`fields.csv_records[...]` 期间误判 `source_path_mismatch`（300308 20 条） |
| BUG-DRD-003 | fixable | 方向词相反符号检查误伤量级指标与非带符号计数/时长单位（回撤超73%、下降1.5%、下降3.11个百分点、连跌4天、11股净流出、净流出资金等）；且忽略 quote 中已带负号数字（累计-同比增长 -26.44%） |
| BUG-DRD-004 | fixable | 阈值声明（超百家等非货币计数单位）已被 `_threshold_claims` 解析但直接路径未消费，落到 `value_not_found` |
| BUG-DRD-005 | fixable | `--suggest-corrections` 对无唯一解的派生拒绝仍输出占位 `adjustments`（`formula=""`、`inputs=[]`、无变化的 `basis`、占位单位），`adjust --file` 失败；C2 期望无唯一解进入 `manual_review` |
| BUG-DRD-006 | blocker | 全新 300308 运行 `20261228_113750_b33b0a`：直接引用使用每股单位 `元/股` 被误拒 `value_not_found`（r_eps_26q3 19.78 元/股、r_bvps_26q3 80.110579 元/股 quote 逐字且值一致；r17 375.83 元对应原文 `375.83元/股`）；仅把 unit 改为 `元` 后 r_eps/r_bvps 即 verified |
| BUG-DRD-007 | blocker | 全新 600392 运行 `20261228_143906_3cbadf`：`basis=attributable` 被 `_label_matches_basis` 误拒（扣非净利润、基本每股收益×2、每股净资产×2 共 5 条 `basis_mismatch`，值/路径均与 ev-0004 一致；仅改 basis 为 consolidated/derived 即 verified） |
| BUG-DRD-008 | fixable | 同 run `r_top3_concentration`：`period_key` 未把 `2026Q3` 与 `2026-09-30` 归一导致 `period_mismatch`；修正 period 后又因 holder 来源 `major_holders` 与总股本来源 `share_capital` 不同触发 `input_basis_mismatch`，统一 basis 后才通过 |
| BUG-DRD-009 | fixable | 600392 新 run `20261228_151509_88f7b7`：`source_path` 记录日期检查只看主日期键 `公告日期`，忽略记录内 `变动期间`，r072/r073（增持数量，period 取交易日期 2022-03-18/2022-03-16，记录公告日期 2022-03-19/2022-03-17，值与字段完全一致）被误拒 `source_path_mismatch`；改 period 为公告日期或补 quote 即 verified。**已修复复测**（`[PROGRAM_FIXED]` `ho-20261229-091207`）：扫描记录内全部日期/区间字段并按可用精度匹配；151509 fundamentals 39 verified / 34 partial / 0 rejected，143906 72/72 verified，44/44 反例与 flow selftest 11/11 通过 |
| BUG-DRD-010 | question | 002011 新 run `20261229_015408_dc45f9`：跨期派生（3 条同比增速 inputs 2025Q3+2026Q3、1 条跨日期减持加总 inputs 3 个日期）因输出 period 写 2026Q3/2025年 被 `period_mismatch` 拒绝；公式/量纲/数值均通过，改区间文本 period 后全部 verified。**已修复复测**（`[PROGRAM_FIXED]` `ho-20261229-101354`，Option a）：输出 period 匹配至少一个输入 period 或年份覆盖输入日期即通过，真冲突仍拒绝；原始 2026Q3/2025年 period 复验 72 verified / 4 partial / 0 rejected，真冲突反例 period_mismatch，44/44 与 11/11 通过 |
| BUG-DRD-011 | fixable | 程序层只读回放 600519 `20261225_014202_18aa91`：`低开` 不在 `_NEGATIVE_DIRECTION_PATTERN`，signed 涨跌幅直接引用 r41/r42/r43（-0.16/-0.29/-0.54 %，quote「上证指数低开0.16%…」）被误拒 `value_not_found`。**已修复复测**（`[PROGRAM_FIXED]` `ho-20261229-1015`）：`低开/高开` 加入方向词表；600519 news 回放 28 verified / 15 partial / 0 rejected，r41/r42/r43 均 partial（sign_inferred），反向表述（正值对低开、负值对高开）仍 opposite 拒绝；仅补 `低开/高开`，`走低/走高` 与英文 `open lower/higher` 未覆盖（已有方向词仍拦截等价表述） |
| BUG-DRD-012 | fixable | 程序层只读回放 601138 `20261226_014104_5e033d`：quote 含普通中文词「计算」（“按Token计算的奶茶钱”）触发 `quote_derived_marker` → 直接引用 R32/R33 被误路由派生路径拒 `formula_invalid`。**已修复复测**（`[PROGRAM_FIXED]` `ho-20261229-1015`）：`_quote_has_derived_marker` 排除「按/根据/用…计算」自然短语并收紧派生标记；601138 news 回放 27 verified / 9 partial / 0 rejected，R32 verified、R33 partial（非逐字），`按Token计算`/`根据财报计算`/`用公式计算` 不再误判派生，`Derived:`/`公式：`/`计算结果` 仍识别派生；残留边缘：`计算方式` 仍被 marker 命中（未在本轮反例集，后续按需处理） |

> 状态：BUG-DRD-001..012 均为 `fixed_verified`；300308 `20261228_113750_b33b0a`、600392 `20261228_151509_88f7b7`、002011 `20261229_015408_dc45f9`、AAPL 英文 `20261228_131648_8365a3` 均已通过验收（四只新跑全部通过，最终验收完成）；后续新 BUG 发新代码 session `ses_d43431730ffdv4BWbVO367ZDaW`。

### C 类外围检查进度（`tests/manual/data-refs-direction/out/`）

| 项 | 结果 | 产物 |
|----|------|------|
| C1 i18n 对齐 | 通过：zh/en 各 754 叶子 key，0 单边 key，`validation.data_refs.*` 69/69（修复后复测） | `c_i18n_alignment_after_fix.txt` |
| C1 双语 CLI | 通过：`validation` zh/en 文本+JSON、`--suggest-corrections`、`adjust` en-US 错误文案均正常（修复后复测） | `c1_validation_*_final.txt`、`c1_validation_help_*_final.txt`、`c1_adjust_help_en_final.txt` |
| C2 `--suggest-corrections` | 通过：300308/600392/002011/002645 建议中占位 adjustments = 0；无唯一解派生拒绝全部进入 manual_review 且带 `recommended_field`/`alternative_fields`；合成 `value_mismatch` 用例生成具体 `value -> 重算值` 建议并 `adjust --file --dry-run` 预览成功 | `suggest_after_fix_*.json`、`_suggest_quality_after_fix.txt`、`c2_value_mismatch_*.txt` |
| C3 V-005 豁免（复制 run 测试） | 通过：`unknown_evidence` 豁免被拒（exit=1）；`confirmed+allow_unverified` 使 R12 进入 `exempted`/partial（`exempted=1`）；修改 ref 字段后豁免快照失效并重新被拒 | `c3_unknown_evidence_final.txt`、`c3_exempt_R12_final.txt`、`c3_exempt_snapshot_invalidation.txt` |
| C4 flow selftest | 通过 11/11（合成 fixture，含 `data_refs_direct`、`data_refs_derived_strict`） | `c_selftest_flow_final.txt` |
| C5 resume gate | 通过：002645 completed 不可续跑；300308/600392 `resume_allowed=true` + `recommended_action=adjust_then_resume`（修复后复测） | `c_assess_resume_final_*.json` |

---

## 0. 验证策略调整（2026-12-27 / 2026-12-28 用户确认）

- 旧 run 可直接丢弃，不迁移、不 resume、不要求兼容。
- **不引入 `data_ref_contract_version=2`，不保留 legacy 宽松路径，不做旧 tail-100 双视图恢复，不设“已 verified 不翻转”门禁**；所有输出统一按新规则严格校验。
- **不逐个回放旧 run/旧问题**：取消历史 27 个含 rejected run 的逐个回放与逐问题复现；旧 run 仅保留少量代表性样例做 fixture 锚点（002645 通过样例、300308 R07、600392 万手/近52万手/字符串 source_path、002011 千万级/CPI/PPI 日期视图）。`replay.py --preset history27` 仅作可选抽查，不计入门禁。
- **主验收顺序**：
  1. 先跑分类验证矩阵（A 直接引用 / B 派生严格 / C 外围），fixture + 反例注入快速定向，确认真错误不漏（详见 `classification-matrix.md`）；
  2. 再跑全新分析重跑（300308、600392、002011 一次一只 + 一只美股英文样本）并做报告审计，作为最终验收；
  3. C 类外围检查：双语 CLI、`validation`/`adjust`/`--suggest-corrections`、`selftest --suite flow`、`assess_resume.py` resume gate。

---

## 1. 目标与范围

验证 v1.0 发版前 `data_refs` 校验方向调整：

- 直接引用：按证据内容与单位一致即接受，移除直接路径的全局单位注册表门禁；修复阈值劫持、方向推断、近似/量级锚点、未知单位字面匹配、`source_path` 当前视图内唯一恢复、日期/读取视图索引错位。
- 派生计算：新增 `derived_refs.py` AST 求值与量纲/期间/口径校验；直接匹配失败后自动进入派生路径；所有输出统一按新规则严格校验。
- 主验收以新 run 真实重跑与反例测试为准；历史 run 只读回放仅作诊断参考。

**不做的事（验证侧约束）**：

- 不修改源码、配置、模板、既有 `runs/`、`.env`；不设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；不自动 `git commit`。
- 只写 `docs/test-reports/`、`tests/manual/` 与只读回放输出；`tests/` 为本地忽略目录，不改忽略策略。

---

## 2. 环境与工具链确认

| 项 | 结果 |
|----|------|
| 工作目录 | `K:\stock\gitee\tradeagent-new\tradingagents-rebuild` |
| Git 基线 | 分支 `develop`，HEAD `1421cc4`（`docs: add agent collaboration instructions`） |
| 既有未提交改动（用户所有，验证侧不动） | `AGENTS.md`、`docs/README.md`、`docs/analysis-roadmap.zh-CN.md` |
| Python | `.venv/Scripts/python.exe` 3.12.9 |
| pytest | 9.2.0 |
| CLI | `tradingagents.cli.main` 可用，子命令含 `run / evidence / feedback / plan / adjust / validation / status / selftest` |
| OpenCode 服务 | `opencode v2.6.7`，`http://127.0.0.1:28894` healthy |
| 交接脚本 | `skills/session-bridge/scripts/session_bridge.py` 存在 |
| Resume 门禁 | `skills/run-audit/scripts/assess_resume.py` 存在 |

---

## 3. 基线清单（改动前，stored 校验结果，仅作诊断对照）

所有基线均为只读读取 `runs/<run_id>/outputs/*.json` 中已落盘的 `fields.data_ref_validation`，由 `tests/manual/data-refs-direction/replay.py --mode stored` 汇总，结果文件位于 `tests/manual/data-refs-direction/out/`。

> 说明：基线为旧规则（改动前）的历史落盘结果，仅用于改动后回放时逐条对比诊断；不作为新规则验收门禁。

### 3.1 总览

| 分组 | run 数 | verified | partial | rejected | exempted | warnings | 基线文件 |
|------|--------|----------|---------|----------|----------|----------|----------|
| 四只触发 run | 4 | 339 | 582 | 7 | 0 | 771 | `baseline_triggers_stored.json` |
| Round 12 九只 | 9 | 816 | 1695 | 0 | 0 | 2400 | `baseline_round12_stored.json` |
| 历史含 rejected run | 27（24 历史 + 3 触发） | 1360 | 1520 | 216 | 0 | 2653 | `baseline_history27_stored.json` |

### 3.2 四只触发 run 明细

| run_id | 标的 | 角色 | verified | partial | rejected | 关键 rejected（诊断目标） |
|--------|------|------|----------|---------|----------|---------------------------|
| `20261226_104932_431dfa` | 002645 | 全角色 | 91 | 275 | 0 | 基线通过 |
| `20261226_121526_669300` | 300308 | `news_analyst` | 37 | 0 | 1 | `R07` 涨跌幅 `-6.38%`：quote 同时含“跌6.38%”与“回撤超70%”，阈值劫持；`source_path` 指向 `articles[11].summary`（与 quote 来源不一致） |
| `20261226_130426_9175ab` | 600392 | `news_analyst` | 11 | 19 | 1 | `R08` 封单量 `52 万手`：`unsupported_unit`（`万手` 未注册），`source_path=articles[0].summary`（字符串字段） |
| `20261226_130426_9175ab` | 600392 | `sentiment_analyst` | 35 | 2 | 1 | `R1` 封单量 `52 万手`：quote “封单量接近52万手”，`unsupported_unit` |
| `20261226_131233_8781b7` | 002011 | `news_analyst` | 23 | 5 | 3 | `R003` 首批订单 `1000 万元`：quote “首批千万级订单”，`value_not_found`；`R013` CPI 同比 `0.6%`、`R019` PPI 同比 `5.3%`：`source_path=data[99]` 索引错位，`source_path_mismatch` |
| `20261226_131233_8781b7` | 002011 | `sentiment_analyst` | 11 | 1 | 1 | `first_batch_order_scale_20261204` `1000 万元`：quote “首批千万级订单”，`value_not_found` |

### 3.3 Round 12 九只

| run_id | 标的 | 备注 |
|--------|------|------|
| `20261225_014202_18aa91` | 600519 | stored 0 rejected |
| `20261225_070638_7070b6` | 300750 | stored 0 rejected |
| `20261226_010626_9a6c5d` | 600036 | 旧代码预演 replay 出现 1 条 `R29 verified→partial`（非 rejected，诊断参考） |
| `20261226_014104_5e033d` | 601138 | stored 0 rejected |
| `20261226_021308_ebf58c` | 300432 | 含近似锚点 `r06`/`r09` “接近九成”→`90%`（partial + warning） |
| `20261226_025245_bc818b` | 002959 | stored 0 rejected |
| `20261226_040610_2f6c16` | 301018 | stored 0 rejected |
| `20261226_044236_adf71b` | 000973 | stored 0 rejected |
| `20261226_051307_067de0` | 000908 | stored 0 rejected |

### 3.4 历史含 rejected 的 27 个 run

24 个历史 run：

```
20261208_061156_f25bab 20261208_133701_416966 20261209_012705_181528
20261209_032224_f73908 20261209_043836_c29ac6 20261209_062117_dd06fa
20261209_075425_f8ed90 20261209_093942_66101c 20261209_130118_5e9549
20261210_025957_d99141 20261210_053554_baacf7 20261210_065909_da641d
20261210_092922_cb3e7b 20261211_010137_efacf4 20261211_024844_4b35e3
20261213_031434_79456b 20261214_053913_41ee54 20261214_075003_506c9e
20261215_094527_569dc7 20261216_011625_4bb35b 20261216_032342_208508
20261218_084016_af7fa7 20261222_104408_dfc60f 20261224_060714_788f0f
```

加 3 个触发 run（`20261226_121526_669300`、`20261226_130426_9175ab`、`20261226_131233_8781b7`）共 27 个。历史 rejected 的 `failure_kind` 分布（任务书基线）：`value_not_found` 82、`derived_unverified` 29、`unsupported_unit` 33、`value_scale_mismatch` 16、`evidence_unavailable` 8、`value_scale_ambiguous` 3、`source_path_mismatch` 2、无 failure_kind 43。

### 3.5 Provider 失败边界（不作为校验目标）

`20261226_130313_cab967`（600392）为 provider 取数失败 run，保留边界样本，不纳入诊断/验收目标。

---

## 4. 只读回放与反例注入工具

### 4.1 回放脚本 `tests/manual/data-refs-direction/replay.py`

- 读取 `runs/<run_id>/evidence_manifest.json`、`raw/`、`outputs/`，在内存中深拷贝 `RoleOutput` 后调用 `run_validation_rules(..., stage="analyst_output", log=False)`，不写回 `runs/`。
- 支持预设：`triggers` / `round12` / `history27` / `provider-failure` / `all`，或 `--run-id` 指定；`--mode stored|replay`；`--lang zh-CN|en-US`；`--out` 输出 JSON。
- 输出 JSON 带 `"diagnostic_only": true`；每个角色输出 stored 与 replay 的 `verified/partial/rejected/exempted/warnings` 计数、`rejected_items`、逐 ref 状态迁移 `transitions`，并记录 `verified_to_rejected_diagnostic` 仅供诊断参考，**不作为失败门禁**。

改动前预演：`--preset triggers --mode replay` 与 stored 一致（339/582/7/0）；`--preset round12 --mode replay` 为 815/1696/0/0（仅 `20261226_010626_9a6c5d news_analyst R29 verified→partial`，0 rejected）。预演文件：`out/baseline_triggers_replay_prechange.json`、`out/baseline_round12_replay_prechange.json`。

### 4.2 反例/正例注入脚本 `tests/manual/data-refs-direction/inject_counterexamples.py`

- 读取 `counterexamples.json`（44 条用例），锚定真实 run 的 ref 与证据，在内存中替换/追加 `data_refs`，移除旧校验缓存后按新规则重算校验，比对目标 ref 的状态、`failure_kind`、`reason_code` 与 warning。
- 改动前预演：旧结果仅作参考（含已删除的 legacy 用例）；正式验收在 `[PROGRAM_FIXED]` 后重新生成 `out/counterexamples_result.json`。

### 4.3 反例 fixture 清单（`tests/manual/data-refs-direction/counterexamples.json`）

| 类别 | 数量 | 覆盖用例 |
|------|------|----------|
| 直接引用正例 | 11 | 300308 `R07` 方向词推断负号（partial）；600392 `R08` 未知单位+字符串路径（partial/verified）；600392 sentiment `R1`、002011 news `R003`、002011 sentiment、300432 `r06` 近似锚点（partial）；002011 `R013`/`R019` `source_path` 当前视图内唯一恢复（partial）；600392 `R10` 亿元↔元、300308 `R_H1_RATIO_2026Q3` %↔ratio 等价（verified）；300308 `R06` 精确直引（verified） |
| 直接引用负例 | 15 | 10x/0.1x（`-63.8%`、`-0.638%`、`520 万手`、`10000 万元`）；相反方向（300308 `+6.38` vs “跌6.38%”、600392 sentiment `-7%` vs “涨超7%”）；跨维度（%→元、%→股、万元→股）；概念→精确造假（`89.3%`、`52.3 万手`、`1050 万元` → `precision_unverified`）；`unknown_evidence`；期间不一致；同比/环比字段语义冲突 |
| 派生正例 | 5 | 显式 `×100` 公式；ratio 公式输出 `%`；净利率=净利润/营业收入×100（同“持股比例=持股数/总股本×100”结构）；容差内（相对误差 <1%） |
| 派生负例 | 13 | 结果 0.1x/10x/超容差（`value_mismatch`）；公式语法错/自然语言公式（`formula_invalid`）；输入缺失 ref / inputs 为空（`input_missing`）；派生循环引用；金额+比率量纲错、金额相加输出 %（`dimension_mismatch`）；期间不一致（`period_mismatch`）；归母 vs 合并口径不一致（`basis_mismatch`）；近似输入派生精确值（`precision_unverified`）；派生使用未注册单位（`unknown_unit`） |

说明：按 2026-12-27/28 简化方案，已删除 legacy 兼容用例；所有输出统一按新规则严格校验。分类矩阵与 fixture 映射见 `classification-matrix.md`。

---

## 5. 验收门禁（主验收）

1. **分类验证矩阵 A/B（先跑）**：`inject_counterexamples.py` 44/44 通过；A 直接引用误报消除且跨维度/10x/0.1x/相反方向/精度造假仍 rejected；B 派生正例 verified、公式错/输入缺失/循环/量纲错/期间口径错/近似产精确/未知单位仍 rejected。
2. **新 run 真实重跑（最终验收）**：300308、600392、002011 使用既有真实配置串行重跑（一只完成再下一只），无历史误报类拦截（未注册单位、阈值劫持、近似量级、日期视图错位）；派生错误可按提示通过 `adjust` 修正。
3. **美股英文样本**：新增一只美股英文报告真实重跑（或复用既有可运行配置的新 run），完成报告审计，确认英文路径与双语提示一致。
4. **报告审计**：逐只检查 `data_ref_validation`、`validation` CLI、报告引用/数值一致性、partial 项逐条可解释（方向推断 `sign_inferred`、近似/量级锚点 `approximate_claim`、路径恢复 `source_path_recovered` 等）。
5. **C 类外围检查**：`tradingagents selftest --suite flow` 通过；`zh-CN`/`en-US` 的 `validation`、`adjust`、`--suggest-corrections` 输出与 i18n key 对齐；`assess_resume.py` resume gate 行为符合预期。
6. **只读约束**：旧 run 仅作代表性 fixture 锚点或可选抽查回放，不逐个回放、不判整 run 失败、不改 `runs/`；旧 run 结果不计入验收门禁。

---

## 6. `[PROGRAM_FIXED]` 后执行步骤

1. 记录代码 session 的 changed files 与 `git status`（确认未触碰既有 `runs/` 与用户文档改动）。
2. 先跑分类验证矩阵 A/B：`inject_counterexamples.py`（44 条），逐条输出状态/failure_kind/reason_code，要求 44/44 通过；真错误不漏。
3. 可选抽查代表性旧 run：`replay.py --preset triggers --mode replay`（仅诊断，不计门禁）；不逐个回放旧 run、不跑 history27 全量。
4. 全新分析重跑（串行、一只完成再下一只，使用既有真实配置）：`300308`、`600392`、`002011` + 一只美股英文样本；每只完成后做报告审计（含 `data_ref_validation`、`validation` CLI、引用/数值一致性、partial 项解释、派生错误 adjust 流程验证）。
5. 外围 C 类检查：`tradingagents selftest --suite flow`；`--lang zh-CN` 与 `--lang en-US` 的 `validation`、`adjust`、`--suggest-corrections`；`skills/run-audit/scripts/assess_resume.py` resume gate。
6. 发现程序问题：写 bug YAML，通过 `session-bridge issue` 回传 `[TEST_ISSUE]`，等待修复后对同一标的重测；全部通过后回传 `[TEST_PASSED]` 并汇总到主会话。

---

## 7. 产物位置

- 验证文档：`docs/test-reports/v1.0/data-refs-direction/`（本文件、`classification-matrix.md`、分类验证结果、真实重跑与报告审计、最终验收结论）。
- 本地脚本与原始输出：`tests/manual/data-refs-direction/`（`replay.py`、`inject_counterexamples.py`、`inspect_run.py`、`inspect_evidence.py`、`counterexamples.json`、`out/`）。

---

## 8. 全新重跑与报告审计结果（最终验收）

### 8.1 300308（中文，`zh-CN`）

| 项 | 结果 |
|----|------|
| run_id | `20261228_113750_b33b0a`（2026-12-28 19:38 起；此前 `20261228_113143_04c7ac`、`20261228_113526_c946e7` 两次因 AKShare 快照源 sina `DataParsingError` + 东财 push2 限流中止，属 provider/网络失败） |
| 证据 / 引用 | 28 条证据，manifest citations=56 |
| 分析师 data_refs | market `49 verified / 0 partial / 0 rejected`；fundamentals `68 / 4 / 0`（应用 12 项 basis 对齐人工修正后）；news `32 / 4 / 0`；sentiment `22 / 6 / 0`；research_manager `75 / 3 / 0`；trader/risk_manager/report_generator 无 data_refs |
| 合计 | verified=246，partial=17，rejected=0，exempted=0 |
| partial 解释 | fundamentals：4 条 `period_basis` + 4 条 `quote_not_verbatim`（`r_sale_wangweixiu_2023` 等历史销售/买入金额，回退 value/source_path 校验）；news：4 条 `approximate_claim`（R018/R020/R025/R026，阈值锚点 70%/73%/20亿元/40亿元）；research_manager：3 条 `approximate_claim`（J70/J75/J76）；sentiment：6 条 `approximate_claim`（r11/r18/r19/r26/r27/r28，超百家/70%/73%/20亿元/40亿元/600元） |
| 报告审核 | attempt 1（`rr-0001`）`approved` / `passed`，before=0 after=0 suppressed=0，issue_count=0，high=0，analysis_impact=0；修订记录附录含 12 项人工 basis 修正；`validation` CLI exit=0 |
| run.log | 146 行，error 行 0 |
| 人工报告抽检 | 正文 15252 字符，28 条证据全部被引用且无未知 `ev-*`；章节 1–7 完整；含免责声明与“附：报告修订记录”；未命中保证收益/稳赚不赔/必涨必跌/零风险/内幕消息等禁用词 |
| 审计产物 | `tests/manual/data-refs-direction/out/audit_300308_new.json`、`audit_300308_new.txt`、`validation_300308_new.txt` |
| 发现与处理 | 首轮校验暴露 BUG-DRD-006（`元/股` 直接引用误拒），代码修复后 r17/r_eps_26q3/r_bvps_26q3 均 verified；同 run 的 `r_top10_concentration` 因模型把 holder 持股标为 `major_holders`、总股本标为 `consolidated` 触发派生 `input_basis_mismatch`，归为模型输出口径标注问题（非程序 bug），按模板要求统一为 `consolidated` 后经 `adjust --file` + `--resume` 完成下游与报告。后续可评估对持股类派生比率放宽/归一 basis 标签的规则优化，不阻塞 v1.0 |

### 8.2 600392（中文，`zh-CN`）— 通过

| 项 | 结果 |
|----|------|
| 尝试 1 | `20261228_131332_5467bb`：证据采集阶段 `market_verified_snapshot` 失败（sina `DataParsingError` + 东财 push2 限流），非程序 bug |
| 尝试 2 | `20261228_131519_32df5a`：同一 provider/网络失败；两次均未进入分析师阶段 |
| 尝试 3（22:39） | `20261228_143906_3cbadf`：证据采集成功（ev-0001..ev-0028，含 `market_verified_snapshot` ev-0027），四位分析师完成；market 29 verified；sentiment 11 verified / 5 partial / 0 rejected；news 22 verified / 6 partial / 0 rejected；fundamentals 66 verified / 0 partial / 6 rejected，下游被阻断。6 条 rejected 中 5 条为 BUG-DRD-007（`basis=attributable` 误拒扣非净利润/EPS/BVPS），1 条为 BUG-DRD-008（`r_top3_concentration` 季度/日期与来源 basis 标签未归一）；已回传 `[TEST_ISSUE]` |
| 尝试 4（23:15） | `20261228_151509_88f7b7`：证据采集成功（ev-0001..ev-0028），四位分析师完成。BUG-DRD-007/008 修复后只读复验：market 60 verified / 1 rejected（`rf_turnover_pct` 输入 `rf_turnover_raw` unit=`比例` 未注册，属模型单位标签问题；`adjust --file` 将 unit 改为已注册 `ratio` 后 market 61 verified / 0 rejected，已追加 1 项人工修正）；fundamentals 37 verified / 34 partial / 2 rejected（r072/r073 为 BUG-DRD-009）；sentiment 15 verified / 4 partial / 0 rejected；news 23 verified / 4 partial / 0 rejected；原 5 条派生 `output_basis_mismatch` 已随 BUG-DRD-008 修复消除 |
| 复测确认 | BUG-DRD-007/008 修复后：`20261228_143906_3cbadf` fundamentals 72/72 verified、0 rejected（r_top3_concentration 及 5 条 attributable 均通过）；44/44 反例矩阵、selftest flow 11/11 通过；两个 bug YAML 已更新为 `fixed_verified` |
| 处理 | AKShare 新浪快照端点当前探测 HTTP 200，但分页接口仍间歇解析失败且东财 push2 处于限流冷却；按 AKShare 提示避免连续重试，待冷却后重新全新运行 |
| 复测确认 | BUG-DRD-009 修复后只读复验：market 61 verified / 0 rejected；fundamentals 39 verified / 34 partial / 0 rejected（r072/r073 及全部 source_path 记录通过）；sentiment 15/4/0；news 23/4/0；44/44 反例与 flow selftest 11/11 通过。旧代码 session 补充加固（`_period_matches_record_date` 复用全日期字段匹配、未知输入单位文案显示实际输入单位）后复测：151509/143906 四角色仍 0 rejected，未知单位文案显示 `比例`，44/44 与 11/11 通过 |
| 报告审核 | attempt 1（`rr-0001`）`approved` / `passed`，before=0 after=0 suppressed=0，issues=3 均为 low/text_only 且已给出确定性替换；修订记录附录 4 项（2 项 ev-0026 起始日元数据修正、1 项引用范围拆分、1 项 `rf_turnover_raw` unit `比例`→`ratio` 人工修正）；`validation` CLI exit=0 |
| run.log | 151 行，error 行 0；续跑 09:22:39–09:51:09 完成 research_manager/trader/risk_manager/report_generator/finalize，无 provider 调用 |
| 人工报告抽检 | 正文 13395 字符，28 条证据全部被引用且无未知 `ev-*`；章节 1–7 完整；含免责声明、“情景参考”与“附：报告修订记录”；未命中保证收益/稳赚不赔/必涨必跌/零风险/内幕消息等禁用词 |
| 审计产物 | `tests/manual/data-refs-direction/out/audit_600392_151509.json`、`validation_600392_151509.txt`、`_600392_151509_revalidate_after_hardening.txt`、`_600392_151509_reject_probe.txt` |
| 状态 | 通过：`--resume 20261228_151509_88f7b7` 完成全部下游并生成最终报告 |

### 8.3 AAPL（英文，`en-US`）— 通过

| 项 | 结果 |
|----|------|
| run_id | `20261228_131648_8365a3`（`config/default.yaml`，`--lang en-US`） |
| 证据 | 27 条（ev-0001..ev-0027）：yfinance 财务/新闻/指标/快照、FRED 宏观均成功；Reddit（Arctic Shift HTTP 500/续跑 HTTP 301）与 StockTwits（HTTP 403）无可用证据并按规范跳过落盘；`financials_raw` envelope 元数据缺失仅 warning |
| 首轮进度 | 2026-12-28 21:20 按用户“今天就先到这里”要求停止进程（EXIT=-1）；2026-12-29 10:39:23–11:14:10 `--resume` 从证据清单加载并完成全部角色（续跑阶段 Reddit 301/StockTwits 403 重试跳过，yfinance/FRED 正常，无东财 provider） |
| 最终校验 | fundamentals 88/12/0（12 条 partial 均为 period_basis warning）；market 57/0/0；news 18/2/0；sentiment 4/2/0；research_manager 67/3/0（含 period_label TTM warning 1 条）；trader/risk_manager 无 data_refs、规则 passed；合计 verified=234 partial=19 rejected=0 exempted=0 |
| 报告审核 | attempt 1 `verdict=needs_revision` / `status=passed`，before=1（缺少可接受的分析倾向披露标签，草稿用 `Analytical tilt`）→ after=0；PM 审核给出 2 条 `text_only` issues（high：披露标签；medium：第 6 节 missing_capability 摘要不全），finalize 应用 1 条 section patch + 1 条 literal replacement（`Analytical tilt` → `Analytical Bias`），adjustment log 2 条，citations 54，manual_review 0 |
| 人工报告抽检 | 报告 `report/AAPL_default_en-US_20261228_131648_8365a3.md`：200 行 / 33183 字符（正文 31658），27 条证据全部被引用且无未知 `ev-*`；章节 1–7 与附录完整；含 `Analytical Bias`、`Confidence`、`Disclaimer`、情景参考（非预测/非交易指令）与修订记录；未命中保证收益类禁用词（“risk-free”仅出现在“不推断为 neutral or risk-free”的方法学说明） |
| 观察（非阻断） | 英文报告开头免责声明仍为中文原文（`本报告仅基于当前可用数据进行分析，仅供研究参考，不构成投资建议，据此操作风险自担。`），因 `templates/report/{default,us/*}/report_spec.yaml` 硬编码中文免责声明句；`pm_review_spec.yaml` 已允许英文等价表述。属既有报告模板语言一致性问题，与本次 data_refs 校验方向调整无关，记录待后续处理 |
| 审计产物 | `tests/manual/data-refs-direction/out/audit_aapl_new.json`、`validation_aapl_new.txt` |
| 状态 | 通过：`--resume 20261228_131648_8365a3` 完成全部下游并生成最终报告 |

### 8.4 002011（中文，`zh-CN`）— 通过

| 项 | 结果 |
|----|------|
| run_id | `20261229_015408_dc45f9`（2026-12-29 09:54 起，`config/default_cn.yaml`，`--lang zh-CN`） |
| 证据 / 耗时 | 28 条（ev-0001..ev-0028），证据采集 09:54:14–09:55:30（约 76s）；无东财超时/重试/空返回/停滞（详见 §9） |
| 首轮分析师 | market 38 verified / 0 rejected；sentiment 12 verified / 0 rejected；news 20 verified / 1 partial / 0 rejected；fundamentals 68 verified / 4 partial / 4 rejected（4 条均为跨期派生 period_mismatch：r_revenue_yoy/r_attr_np_yoy/r_ocf_yoy、r_zijin_cut_total_2025），下游被阻断（run.log 10:05:40 唯一 ERROR 即该校验门禁） |
| 处理 | 4 条公式/量纲/数值均通过，按文档合同将 period 改为区间文本（`2025Q3~2026Q3`、`2025-01-21~2025-12-13`）后 `adjust --file`，fundamentals 变为 72 verified / 4 partial / 0 rejected；已登记 BUG-DRD-010（question）发新代码 session `ses_d43431730ffdv4BWbVO367ZDaW`（`ho-20261229-1015`），代码侧以 Option a 修复（`[PROGRAM_FIXED]` `ho-20261229-101354`），原始 period 复验 72/4/0 且真冲突仍拒绝，BUG-DRD-010 更新 `fixed_verified` |
| 续跑与报告 | 10:12:09–10:37:56 续跑完成 research_manager/trader/risk_manager/report_generator/finalize（命中四分析师缓存；续跑后 run.log 0 error）；报告 attempt 1 `approved`/`passed`，before=0 after=0，issues 0，adjustment log 4 条（4 条 period 人工修订），citations 39 |
| 最终校验 | fundamentals 72/4/0；market 38/0/0；news 20/1/0；sentiment 12/0/0；research_manager 80/1/0；trader/risk_manager 无 data_refs、规则 passed；合计 verified=222 partial=6 rejected=0 exempted=0；validation `passed`，manual_review 0 |
| 人工报告抽检 | 报告 `report/002011_default_zh-CN_20261229_015408_dc45f9.md`：220 行 / 13623 字符（正文 12877），28 条证据全部被引用且无未知 `ev-*`；章节 1–7 及子节完整；含免责声明、“情景参考”与“附：报告修订记录”；未命中保证收益/稳赚不赔/必涨必跌/零风险/内幕消息等禁用词；非估值结论处明确披露估值边界不可得与社交情绪缺口 |
| 审计产物 | `tests/manual/data-refs-direction/out/audit_002011_new.json`、`validation_002011_new.txt`、`_002011_new_reject_probe.txt`、`_002011_drd010_revalidation.txt`、`new002011_period_range_adjust.json` |
| 状态 | 通过：`--resume 20261229_015408_dc45f9` 完成全部下游并生成最终报告 |

---

## 9. 东财数据源修复观察项（2026-12-29 用户补充）

> 背景：2026-12-28 已修复东方财富数据源（`tradingagents/providers/akshare/*` + 新增 `_em_client.py`，未提交）。今天新标的（002011、AAPL 及 600392/300308 后续新 run）需留意是否仍出现数据停滞/卡顿（东财接口超时、重试、空返回或长时间无进展），记录 run_id、provider/evidence 类型和日志现象。

| run_id / 阶段 | 观察 | 现象 |
|---------------|------|------|
| `20261228_151509_88f7b7`（600392，12-28 23:15） | 证据采集 23:15:13–23:16:02（约 49s）完成 28 条证据 | 无东财超时/重试/空返回/停滞；`market_verified_snapshot` ev-0027 正常落盘；run.log 无 provider warning |
| `20261228_143906_3cbadf`（600392，12-28 22:39） | 证据采集约 48s 完成 28 条证据 | 22:39:52 `sina` 源 `DataParsingError` 冷却 60s 后自动切换，ev-0027 快照成功（东财/备用源路径正常）；无长时间无进展 |
| `20261229_015408_dc45f9`（002011，12-29 09:54） | 证据采集 09:54:14–09:55:30（约 76s）完成 28 条证据（ev-0001..ev-0028） | 无东财超时/重试/空返回/停滞；`akshare_kline` 追加当日 sina 快照 bar 并正常落盘 ev-0026/ev-0027；run.log 无 provider warning；证据阶段后四位分析师完成，校验阶段 4 条跨期派生 period 问题见 §8.4 |
| `20261228_131648_8365a3`（AAPL 英文，12-28 证据 / 12-29 续跑） | 证据采集 12-28 21:16:58–21:18:39（约 100s）；12-29 续跑 10:39:23–10:40:30 重新加载清单并跳过不可用社交源 | 无东财 provider；yfinance/FRED 正常；Reddit Arctic Shift 3 个子版 12-28 HTTP 500、12-29 HTTP 301 重定向循环重试后跳过，StockTwits HTTP 403 跳过；无长时间无进展，无空返回落盘占位 |
| 600392/300308 后续新 run | 待执行 | 待记录 |

观察口径：记录 run_id、开始/结束时间、证据采集总耗时、每类 provider/evidence 的耗时与日志中的超时/重试/冷却/空返回/失败行；如出现停滞或异常，连同 `run.log` 片段写入本表并回传。
