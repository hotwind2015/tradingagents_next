# data_refs 方向调整：分类验证矩阵

> 2026-12-28 验证策略：不逐个回放旧 run/旧问题；先做快速分类验证（fixture + 反例注入），再跑全新分析重跑作为最终验收。
> 旧 run 仅保留少量代表性样例做 fixture 锚点：`20261226_104932_431dfa`（002645 通过样例）、`20261226_121526_669300`（300308 R07）、`20261226_130426_9175ab`（600392 万手/近52万手/字符串 source_path）、`20261226_131233_8781b7`（002011 千万级/CPI/PPI 日期视图）。`20261226_130313_cab967` 为 provider 失败边界，不作为验证目标。
> 历史 27 个含 rejected run 不再逐个回放；`replay.py --preset history27` 仅作可选抽查，不计入门禁。

---

## A. 直接引用类（fixture 注入，`tests/manual/data-refs-direction/counterexamples.json`）

| 编号 | 验证点 | 代表 fixture / 锚点 | 预期 | 对应验收 |
|------|--------|---------------------|------|----------|
| A1 | 未注册单位字面匹配 | `PC-DIR-600392-R08-UNKNOWN-UNIT`（`52 万手`，字符串 source_path）、`PC-DIR-600392-R1-APPROX`（quote “接近52万手”） | partial/verified，不阻断 | 历史误报消除 |
| A2 | 阈值不劫持 | `PC-DIR-300308-R07-SIGN`（`-6.38%` 与“超70%”共存） | partial（`sign_inferred`），不得按“超70%”拒绝 | 300308 R07 误报消除 |
| A3 | 近似/量级锚点 | `PC-DIR-002011-R003-APPROX` / `PC-DIR-002011-SENT-APPROX`（千万级→1000 万元）；`PC-DIR-300432-R06-APPROX`（近九成→90%）；`PC-DIR-600392-R1-APPROX`（近52万手→52 万手） | partial + `approximate_claim`/阈值 warning | 近似值不阻断且不冒充精确 |
| A4 | 方向词负号推断 | `PC-DIR-300308-R07-SIGN`（跌6.38% → -6.38%） | partial + `sign_inferred` | 方向推断正确 |
| A5 | 相反方向拒绝 | `CX-DIR-OPPOSITE-SIGN-300308`（跌6.38% 写成 +6.38%）、`CX-DIR-OPPOSITE-SIGN-600392`（涨超7% 写成 -7%） | rejected | 真错误不漏 |
| A6 | 等价单位换算 | `PC-DIR-EQUIV-AMOUNT`（17.71 亿元 ↔ 1771000000 元）、`PC-DIR-EQUIV-RATIO`（10.31% ↔ 0.1031 ratio） | verified | 等价写法接受 |
| A7 | source_path 字符串字段 / 日期视图唯一恢复 | `PC-DIR-600392-R08-UNKNOWN-UNIT`（`articles[0].summary`）；`PC-DIR-002011-R013-PATH` / `PC-DIR-002011-R019-PATH`（`data[99]` 错位后按期间+字段+值唯一恢复） | partial（`source_path_recovered`） | 字符串路径与日期视图修复 |
| A8 | 跨维度拒绝 | `CX-DIR-CROSS-DIM-PCT-TO-AMOUNT`（%→元）、`CX-DIR-CROSS-DIM-PCT-TO-SHARES`（%→股）、`CX-DIR-CROSS-DIM-AMOUNT-TO-SHARES`（万元→股） | rejected（`unit_dimension_mismatch`/`value_not_found`） | 真错误不漏 |
| A9 | 10x / 0.1x 拒绝 | `CX-DIR-10X-PCT`、`CX-DIR-01X-PCT`、`CX-DIR-10X-600392`、`CX-DIR-10X-002011` | rejected | 真错误不漏 |
| A10 | 概念转精确值拒绝 | `CX-DIR-PRECISION-300432-89PT3`（89.3%）、`CX-DIR-PRECISION-600392-52PT3`（52.3 万手）、`CX-DIR-PRECISION-002011-1050`（1050 万元） | rejected（`precision_unverified`） | 精度造假不漏 |
| A11 | 精确直引 / 绑定校验 | `PC-DIR-EXACT`（375.83 元/股）；`CX-DIR-UNKNOWN-EVIDENCE`（ev-9999）；`CX-DIR-SOURCE-PATH-PERIOD`（期间错）；`CX-DIR-SOURCE-PATH-BASIS-CONFLICT`（同比/环比冲突） | 精确直引 verified；其余 rejected | 绑定与语义冲突仍拦截 |

---

## B. 派生严格类（fixture 注入）

| 编号 | 验证点 | 代表 fixture | 预期 |
|------|--------|-------------|------|
| B1 | 正确公式（比率×100） | `CX-DERIV-VALID`（`r_ocf_2026q3 / r_np_cons_2026q3 * 100` = -51.1507%）；`CX-DERIV-VALID-NETMARGIN`（净利润/营业收入×100 = 8.4683%，同“持股数/总股本×100”结构）；`CX-DERIV-VALID-RATIO-CONVENTION`（不乘 100 的 ratio 公式） | verified |
| B2 | 公式不可解析 | `CX-DERIV-FORMULA-SYNTAX`（`+ *` 语法错）、`CX-DERIV-FORMULA-NATURAL`（自然语言公式） | rejected `derived_unverified` + `formula_invalid` |
| B3 | inputs 缺失/不可追溯/循环 | `CX-DERIV-INPUT-MISSING-REF`（引用不存在 ref）、`CX-DERIV-NO-INPUTS`（formula 有但 inputs 空）、`CX-DERIV-CYCLE`（两个派生 ref 互相引用） | rejected `derived_unverified`（前两者 `input_missing`） |
| B4 | 量纲错 | `CX-DERIV-DIMENSION-ADD`（元 + % 相加）、`CX-DERIV-PERCENT-AMOUNT`（金额相加输出 %） | rejected `derived_unverified` + `dimension_mismatch` |
| B5 | 期间/口径错 | `CX-DERIV-PERIOD-MISMATCH`（输入 2026Q3 输出 2025Q3）、`CX-DERIV-BASIS-MISMATCH`（归母 vs 合并混用） | rejected `derived_unverified` + `period_mismatch` / `basis_mismatch` |
| B6 | 近似输入产精确值 | `CX-DERIV-PRECISION-FROM-APPROX`（300432 r06 近似 90% → ×1.1 = 99.0%） | rejected（`derived_unverified`/`precision_unverified`） |
| B7 | % 两种写法与容差 | `CX-DERIV-VALID`（显式 ×100）、`CX-DERIV-VALID-RATIO-CONVENTION`（ratio 写法）、`CX-DERIV-TOLERANCE-WITHIN`（-51.4% vs -51.1507%，相对误差 <1%）；`CX-DERIV-TOLERANCE-OUTSIDE`（-53.5%，>1%）、`CX-DERIV-VALUE-01X`、`CX-DERIV-VALUE-10X` | 前两者 verified；容差内 verified；容差外/0.1x/10x rejected `value_mismatch` |
| B8 | 派生未知单位 | `CX-DERIV-UNKNOWN-UNIT`（输出单位“万手”） | rejected `derived_unverified` + `unknown_unit` |

说明：fixture 锚定真实 run 中已 verified 的直接引用作为输入（600392 `r_ocf_2026q3`、`r_np_cons_2026q3`、`r_np_attr_2026q3`、`r_rev_2026q3`、`r_gm_2026q3`），避免旧 run 中 partial 输入干扰派生规则判定；`CX-DERIV-PRECISION-FROM-APPROX` 使用 300432 近似 partial 输入 `r06`。

---

## C. 外围类（CLI / 门禁 / 双语，`[PROGRAM_FIXED]` 后执行）

| 编号 | 验证点 | 执行方式 | 预期 |
|------|--------|----------|------|
| C1 | i18n 双语对齐 | 对比 `i18n/zh-CN.yaml` 与 `i18n/en-US.yaml` 新增 key；`--lang zh-CN` 与 `--lang en-US` 分别运行 `validation`、`adjust`、`--suggest-corrections` | key 对齐，无硬编码/缺失 key，输出语言正确 |
| C2 | validation CLI | `tradingagents validation --run-id <run_id>`、`--suggest-corrections <path>`（新 run） | 展示 direct/derived 与 `reason_code`；有唯一解生成 `adjustments`，无唯一解才 `manual_review` |
| C3 | adjust CLI 与可执行修正 | 对新 run 的派生 rejected 项按 `suggestion_adjustment` 修改 `formula`/`inputs`/`value`/`unit`，`adjust --file` 后 `validation` 重新校验；验证 V-005 豁免（`unknown_evidence` 不可豁免） | 修正后通过校验；豁免仅对指定 ref 生效；不绕过 `unknown_evidence` |
| C4 | flow selftest | `tradingagents selftest --suite flow` | 全部通过 |
| C5 | resume gate | `skills/run-audit/scripts/assess_resume.py` 对真实重跑/续跑 run 检查 | 输出符合预期，`resume_allowed` 判断正确 |
| C6 | 报告审计 | 新 run 完成后检查 `data_ref_validation`、`validation` CLI、报告引用/数值一致性与 partial 项解释 | 历史误报类拦截消除；报告无未解释 partial/rejected |

---

## D. `[PROGRAM_FIXED]` 后执行顺序

1. 运行分类矩阵 A/B：`inject_counterexamples.py`（44 条用例），要求 44/44 通过；真错误（10x、跨维度、公式错、相反方向、精度造假）必须 rejected。
2. 可选抽查代表性旧 run（`replay.py --preset triggers --mode replay`，仅诊断，不计门禁）。
3. 全新分析重跑（串行，一只完成再下一只，使用既有真实配置）：300308、600392、002011 + 一只美股英文样本；每只完成后做报告审计与 C 类检查。
4. 运行 C 类外围检查（双语 CLI、validation/adjust/--suggest-corrections、selftest flow、assess_resume）。
5. 问题通过 `session-bridge issue` 回传 `[TEST_ISSUE]`（附 bug YAML），修复后同标的重测；全部通过后回传 `[TEST_PASSED]` 并汇总主会话。
