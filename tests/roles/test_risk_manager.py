"""Risk Manager 输出兼容性测试。"""

from __future__ import annotations

import json

from tradingagents.roles.risk_manager import RiskManager


def test_risk_manager_accepts_text_fields_as_arrays_or_objects():
    raw = json.dumps(
        {
            "risk_assessment": {"summary": "核心风险可控但波动偏高"},
            "aggressive_view": ["上行空间来自 FSD", "估值不是主要矛盾"],
            "conservative_view": "下行风险来自估值压缩",
            "neutral_view": {"text": "多空均有依据"},
            "risk_factors": ["估值", "监管"],
            "mitigation_strategies": [],
            "correlation_analysis": {"note": "缺少组合数据，无法计算"},
            "stress_test_results": [],
            "aggressive_conservative_table": [],
            "scenario_analysis": [],
            "narrative": "三方观点综合",
            "cited_evidence": ["ev-0001"],
            "data_suggestions": [],
        },
        ensure_ascii=False,
    )

    output = RiskManager().parse_output(raw)

    assert output.fields["risk_assessment"] == "核心风险可控但波动偏高"
    assert output.fields["aggressive_view"] == (
        "上行空间来自 FSD\n估值不是主要矛盾"
    )
    assert output.fields["neutral_view"] == "多空均有依据"
    assert output.fields["conservative_view"] == "下行风险来自估值压缩"
