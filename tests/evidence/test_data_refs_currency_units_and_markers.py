"""Round 13 程序修复回归：货币前缀单位、复合单位、派生常量与派生标记。

覆盖 BUG-R13-005（$ 前缀单位）、BUG-R13-006（小数后空格）、BUG-R13-007
（name=value 常量）、BUG-R13-008（来源标注「计算值」）、BUG-R13-010
（report days 复合计数单位）。每个用例都同时覆盖正例与「该拒的仍拒」反例。
"""

from __future__ import annotations

from tradingagents.evidence.data_refs import (
    _quote_has_derived_marker,
    _scan_value_with_unit,
    _unit_key,
)
from tradingagents.evidence.derived_refs import (
    evaluate_derived_ref,
    parse_derived_spec,
)


# ---------------------------------------------------------------------------
# BUG-R13-005: 货币前缀单位（$ billion / $/share / $ million per quarter）
# ---------------------------------------------------------------------------


def test_currency_prefix_units_normalize_to_evidence_units():
    """$ 前缀单位与证据解析出的单位等价（正例）。"""
    assert _unit_key("$ billion") == _unit_key("USD billion")
    assert _unit_key("$/share") == _unit_key("USD/share")
    assert _unit_key("$ million per quarter") == _unit_key("USD million per quarter")
    # 量级不同的单位仍是不同单位（该拒的仍拒）
    assert _unit_key("$ million") != _unit_key("$ billion")

    text = "JPMorgan now expects 2027 expenses of $116 billion to $117 billion"
    assert _scan_value_with_unit(116.0, "$ billion", text) is True
    assert _scan_value_with_unit(117.0, "$ billion", text) is True
    # 错量级 / 错单位仍拒绝
    assert _scan_value_with_unit(116.0, "$ million", text) is False
    assert _scan_value_with_unit(116.0, "%", text) is False
    assert _scan_value_with_unit(150.0, "$ billion", text) is False


def test_per_share_currency_prefix_matches_bare_price():
    """$/share 对裸价格 $311.50 等价（正例），带量级后缀时不匹配（反例）。"""
    assert _scan_value_with_unit(311.5, "$/share", "$311.50") is True
    assert _scan_value_with_unit(262.0, "$/share", "$262 target") is True
    # 带量级后缀不是每股价格
    assert _scan_value_with_unit(311.5, "$/share", "$311.50 million") is False


def test_us_dollar_prefix_normalizes_like_dollar():
    """US$ / us$ 前缀归一为 usd（正例），HK$ 保持独立币种（反例）。"""
    assert _unit_key("US$ billion") == _unit_key("USD billion")
    assert _unit_key("us$ billion") == _unit_key("$ billion")
    assert _unit_key("US$/share") == _unit_key("$/share")
    assert _unit_key("HK$ billion") != _unit_key("USD billion")
    assert _unit_key("HK$ billion") == _unit_key("HK$ billion")

    text = "JPMorgan now expects 2027 expenses of $116 billion to $117 billion"
    assert _scan_value_with_unit(116.0, "US$ billion", text) is True
    assert _scan_value_with_unit(116.0, "US$ million", text) is False
    assert _scan_value_with_unit(116.0, "HK$ billion", text) is False


def test_compound_period_qualifier_matches_base_unit():
    """$ million per quarter 等复合周期单位按基单位比较（正例），错量级仍拒。"""
    text = "Its CEO Just Added $200 Million a Quarter to Cyber Costs"
    assert _scan_value_with_unit(200.0, "$ million per quarter", text) is True
    assert _scan_value_with_unit(200.0, "USD million per quarter", text) is True
    assert _scan_value_with_unit(200.0, "$ billion per quarter", text) is False
    assert _scan_value_with_unit(210.0, "$ million per quarter", text) is False


# ---------------------------------------------------------------------------
# BUG-R13-010: 复合计数/时长单位（report days / trading days）
# ---------------------------------------------------------------------------


def test_compound_count_unit_matches_non_adjacent_quote():
    """report days 在「3 of its last 4 report days」中仍能匹配 3（正例）。"""
    quote = "It fell on 3 of its last 4 report days."
    assert _scan_value_with_unit(3.0, "report days", quote) is True
    assert _scan_value_with_unit(4.0, "report days", quote) is True
    assert _scan_value_with_unit(3.0, "trading days", quote) is True
    # 错值 / 错单位（非 count/duration 基单位）仍拒绝
    assert _scan_value_with_unit(5.0, "report days", quote) is False
    assert _scan_value_with_unit(3.0, "report shares", quote) is False
    assert _scan_value_with_unit(3.0, "report %", quote) is False


# ---------------------------------------------------------------------------
# BUG-R13-006: 源文本小数后空格（"down 15. 2%"）
# ---------------------------------------------------------------------------


def test_malformed_decimal_with_space_after_point():
    """「15. 2%」归一为 15.2%（正例），无单位时仍拆成两个数字（反例）。"""
    text = "Bank of America stock is down 15. 2% in 2026, trailing JPMorgan's 4."
    assert _scan_value_with_unit(15.2, "%", text) is True
    assert _scan_value_with_unit(15.0, "%", text) is False
    # 无单位后缀时不合并（"15. 2" 是源文本的两段，不是 15.2）
    assert _scan_value_with_unit(15.2, "", "values 15. 2 reported") is False
    assert _scan_value_with_unit(15.2, "", "15 and 2") is False


# ---------------------------------------------------------------------------
# BUG-R13-008: 来源标注「（计算值）」不再触发派生路径
# ---------------------------------------------------------------------------


def test_source_side_derived_annotation_not_routed_to_derived_path():
    """证据自带的「（计算值）」是来源标注，不触发派生路径（正例）。"""
    assert _quote_has_derived_marker("撤标规模相当于发行金额的2%（计算值）") is False
    assert _quote_has_derived_marker("撤标规模相当于发行金额的2%") is False
    # 真正的派生标记仍走派生路径
    assert _quote_has_derived_marker("Derived: A / B") is True
    assert _quote_has_derived_marker("计算方式：A/B") is True
    assert _quote_has_derived_marker("计算公式：rev/rev*100") is True
    assert _quote_has_derived_marker("推算得出 12.3") is True
    # 既有的「按…计算」豁免不变
    assert _quote_has_derived_marker("按证据计算") is False


# ---------------------------------------------------------------------------
# BUG-R13-007: inputs 支持 name=value 常量
# ---------------------------------------------------------------------------


def test_derived_spec_supports_named_constants():
    """name=value 常量真正参与求值（正例），未绑定名称仍被拒（反例）。"""
    ref = {
        "ref_id": "r_profit_margin_pct",
        "metric": "Profit Margin",
        "value": 34.592,
        "unit": "%",
        "period": "2026Q3",
        "basis": "consolidated",
        "evidence_ids": ["ev-0004"],
        "formula": "profit_margin_source*100",
        "inputs": ["profit_margin_source=0.34592"],
    }
    spec = parse_derived_spec(ref)
    assert spec["ok"] is True
    assert spec["input_constants"] == {"profit_margin_source": 0.34592}
    assert spec["input_ref_names"] == []
    result = evaluate_derived_ref(ref, spec, {})
    assert result["ok"] is True, result
    assert result["status"] == "verified"

    # 旧写法 100=percent（左值不是标识符）按注解忽略，不绑定也不报错
    ref_old = {
        "ref_id": "rev_yoy",
        "metric": "营收同比",
        "value": 5.3425,
        "unit": "%",
        "period": "2026Q3",
        "basis": "consolidated",
        "evidence_ids": ["ev-0002"],
        "formula": "(rev_2026Q3-rev_2025Q3)/rev_2025Q3*100",
        "inputs": ["rev_2026Q3", "rev_2025Q3", "100=percent"],
    }
    spec_old = parse_derived_spec(ref_old)
    assert spec_old["ok"] is True
    assert spec_old["input_ref_names"] == ["rev_2026Q3", "rev_2025Q3"]
    assert spec_old["ignored_input_annotations"] == ["100=percent"]
    resolved = {
        "rev_2026Q3": {
            "value": 100.0,
            "unit": "亿元",
            "period": "2026Q3",
            "basis": "consolidated",
            "status": "verified",
            "approximate": False,
        },
        "rev_2025Q3": {
            "value": 94.9,
            "unit": "亿元",
            "period": "2025Q3",
            "basis": "consolidated",
            "status": "verified",
            "approximate": False,
        },
    }
    result_old = evaluate_derived_ref(ref_old, spec_old, resolved)
    assert result_old["ok"] is True, result_old

    # 反例：公式引用了未绑定的名字仍拒绝
    ref_bad = {
        "formula": "x*100",
        "inputs": ["profit_margin_source=0.34592"],
    }
    spec_bad = parse_derived_spec(ref_bad)
    assert spec_bad["ok"] is False
    assert spec_bad["reason_code"] == "input_missing"
    assert spec_bad["missing_input_bindings"] == ["x"]

    # 反例：非数值右值的 name=value 不绑定，公式仍引用该名字时拒绝
    ref_bad2 = {"formula": "a*100", "inputs": ["a=percent"]}
    spec_bad2 = parse_derived_spec(ref_bad2)
    assert spec_bad2["ok"] is False
    assert spec_bad2["reason_code"] == "input_missing"
