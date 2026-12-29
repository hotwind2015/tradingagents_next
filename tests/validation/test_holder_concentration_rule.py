"""前十大股东集中度方法规则（holder_concentration）测试。"""

from __future__ import annotations

from tradingagents.roles.base import RoleOutput
from tradingagents.validation.loader import load_rules
from tradingagents.validation.models import RuleContext


def _rule():
    rules = {rule.rule_id: rule for rule in load_rules()}
    return rules["holder_concentration_method"]


def _check(refs):
    output = RoleOutput(
        role_id="fundamentals_analyst",
        fields={"data_refs": refs},
    )
    ctx = RuleContext(
        stage="analyst_output",
        role_id="fundamentals_analyst",
        output=output,
    )
    return _rule().check(ctx)


def test_rejects_percentage_sum_formula():
    issues = _check(
        [
            {
                "ref_id": "ref-027",
                "metric": "top_5_concentration_pct",
                "value": 44.39,
                "unit": "%",
                "formula": "hold_ratio_1 + hold_ratio_2 + hold_ratio_3",
                "inputs": ["r1", "r2", "r3"],
                "evidence_ids": ["ev-0006"],
            }
        ]
    )

    assert len(issues) == 1
    assert issues[0].blocking is True
    assert issues[0].rule_id == "holder_concentration_method"


def test_rejects_percentage_sum_without_percent_signs():
    issues = _check(
        [
            {
                "ref_id": "ref-027",
                "metric": "top_5_concentration_pct",
                "value": 40.21,
                "unit": "%",
                "formula": "19.52 + 8.01 + 6.57 + 3.35 + 2.76",
                "evidence_ids": ["ev-0006"],
            }
        ]
    )

    assert len(issues) == 1
    assert issues[0].blocking is True


def test_rejects_quote_only_percentage_sum():
    issues = _check(
        [
            {
                "ref_id": "ref-027",
                "metric": "top_5_concentration_pct",
                "value": 40.21,
                "unit": "%",
                "quote": "Sum of top 5 holders: 19.52+8.01+6.94+6.57+3.35 = 44.39%",
                "evidence_ids": ["ev-0006"],
            }
        ]
    )

    assert len(issues) == 1
    assert issues[0].blocking is True


def test_accepts_share_count_formula():
    issues = _check(
        [
            {
                "ref_id": "ref-027",
                "metric": "top_5_concentration_pct",
                "value": 44.39,
                "unit": "%",
                "formula": "(hold_shares_1 + hold_shares_2) / total_shares",
                "inputs": ["r1", "r2", "r3"],
                "evidence_ids": ["ev-0006"],
            }
        ]
    )

    assert issues == []


def test_ignores_unrelated_percentage_refs():
    issues = _check(
        [
            {
                "ref_id": "ref-001",
                "metric": "gross_margin",
                "value": 30.0,
                "unit": "%",
                "formula": "gross_profit / revenue",
                "evidence_ids": ["ev-0001"],
            }
        ]
    )

    assert issues == []


def test_ignores_non_ownership_top_n_metrics():
    issues = _check(
        [
            {
                "ref_id": "perpetual_bond_coupon",
                "metric": "永续债前5大票面利率",
                "value": 1.9,
                "unit": "%",
                "quote": "前5大票面利率1.90%",
                "formula": "",
                "source_path": "",
                "evidence_ids": ["ev-0028"],
            },
            {
                "ref_id": "perpetual_bond_coupon",
                "metric": "资本债前5年票面利率",
                "value": 1.9,
                "unit": "%",
                "quote": "前5年票面利率1.90%",
                "formula": "",
                "source_path": "",
                "evidence_ids": ["ev-0028"],
            },
            {
                "ref_id": "customer_concentration",
                "metric": "前五大客户集中度",
                "value": 35.0,
                "unit": "%",
                "formula": "sum(top5_customer_revenue) / revenue",
                "evidence_ids": ["ev-0001"],
            },
        ]
    )

    assert issues == []


def test_rejects_chinese_holder_concentration_percentage_sum():
    issues = _check(
        [
            {
                "ref_id": "top10_concentration_20250630",
                "metric": "前十大股东持股比例合计",
                "value": 65.5,
                "unit": "%",
                "formula": "sum(hold_ratio)",
                "evidence_ids": ["ev-0006"],
            }
        ]
    )

    assert len(issues) == 1
    assert issues[0].blocking is True
    assert issues[0].rule_id == "holder_concentration_method"


def test_accepts_chinese_holder_concentration_share_formula():
    issues = _check(
        [
            {
                "ref_id": "top10_concentration",
                "metric": "前十大股东持股比例合计",
                "value": 63.45,
                "unit": "%",
                "formula": "sum(hold_shares) / total_shares * 100",
                "quote": "top10 hold_shares sum / total_shares * 100 = 63.45%",
                "evidence_ids": ["ev-0006"],
            }
        ]
    )

    assert issues == []


# --- V-020: 变动/差值类集中度不应被误判为"相加百分比冒充水平值" ---------------

def test_v020_accepts_chinese_concentration_change_without_formula():
    """V-020 样本：前十大机构持股比例合计"变动"是差值，无公式应放行。"""
    issues = _check(
        [
            {
                "ref_id": "r22",
                "metric": "前十大机构持股比例合计变动",
                "value": -1.03,
                "unit": "%",
                "period": "2026年三季度",
                "quote": "2026年三季度已披露前十大机构持股比例合计下跌1.03个百分点",
                "formula": "",
                "source_path": "",
                "evidence_ids": ["ev-0028"],
            }
        ]
    )
    assert issues == []


def test_v020_accepts_english_concentration_change():
    issues = _check(
        [
            {
                "ref_id": "top10_change",
                "metric": "top_10_concentration_change",
                "value": -1.03,
                "unit": "%",
                "quote": "top 10 holder concentration decreased by 1.03 percentage points",
                "evidence_ids": ["ev-0028"],
            }
        ]
    )
    assert issues == []


def test_v020_change_with_real_sum_formula_still_rejected():
    """变动语义但带真实相加公式时不应被豁免。"""
    issues = _check(
        [
            {
                "ref_id": "r22",
                "metric": "前十大机构持股比例合计变动",
                "value": -1.03,
                "unit": "%",
                "formula": "sum(hold_ratio)",
                "evidence_ids": ["ev-0028"],
            }
        ]
    )
    assert len(issues) == 1
    assert issues[0].blocking is True
