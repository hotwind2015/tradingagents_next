"""下游分析文本金额 10x 缩放检测测试。"""

from __future__ import annotations

from types import SimpleNamespace

from tradingagents.validation import RuleContext, RuleEngine, load_rules

RULE_ID = "narrative_amount_scale"


class FakeEvidence:
    evidence_ids = {"ev-0001"}

    def get(self, evidence_id):
        return SimpleNamespace(summary="2026年前三季度营收167.44亿元，归母净利润2.25亿元。")

    def get_raw(self, evidence_id):
        return {"summary": "2026年前三季度营收167.44亿元，归母净利润2.25亿元。"}


def _rule():
    return next(rule for rule in load_rules() if rule.rule_id == RULE_ID)


def _output(narrative="", **fields):
    return SimpleNamespace(
        narrative=narrative,
        fields=fields,
        cited_evidence=["ev-0001"],
    )


def _ctx(output, role_id="risk_manager"):
    return RuleContext(
        stage="analyst_output",
        role_id=role_id,
        output=output,
        evidence_view=FakeEvidence(),
    )


def test_narrative_amount_scale_detects_10x_in_narrative():
    issues = _rule().check(_ctx(_output(narrative="营收规模1674亿锚定")))

    assert len(issues) == 1
    assert "10x too large" in issues[0].message
    assert issues[0].blocking is False
    assert issues[0].severity == "warning"
    assert issues[0].details["requires_confirmation"] is True


def test_narrative_amount_scale_detects_10x_in_named_field():
    issues = _rule().check(
        _ctx(
            _output(
                narrative="三方就估值与订单展开辩论。",
                aggressive_view="2026前三季营收1674.4亿，规模效应显著。",
            )
        )
    )

    assert len(issues) == 1
    assert issues[0].location == "aggressive_view"


def test_narrative_amount_scale_accepts_matching_amount():
    issues = _rule().check(
        _ctx(_output(narrative="营收167.44亿元，归母净利润2.25亿元。"))
    )

    assert issues == []


def test_narrative_amount_scale_ignores_unknown_amounts():
    issues = _rule().check(_ctx(_output(narrative="营收999.99亿元，与证据无关。")))

    assert issues == []


def test_narrative_amount_scale_skips_roles_outside_scope():
    issues = RuleEngine([_rule()]).run(
        "analyst_output",
        _ctx(_output(narrative="营收规模1674亿"), role_id="news_analyst"),
    )

    assert issues == []


class BareBaseAmountEvidence:
    """Financial statement evidence storing base-unit amounts as bare numbers."""

    evidence_ids = {"ev-0001"}

    def get(self, evidence_id):
        return SimpleNamespace(summary="2026年三季报财务数据")

    def get_raw(self, evidence_id):
        return {
            "values": [
                64530063000.0,
                61578271700.0,
                19467134327.39,
            ]
        }


def test_narrative_amount_scale_accepts_bare_base_unit_evidence():
    issues = _rule().check(
        RuleContext(
            stage="analyst_output",
            role_id="research_manager",
            output=_output(
                narrative="归母净利645.3亿元，经营现金流616亿，自由现金流194.6亿"
            ),
            evidence_view=BareBaseAmountEvidence(),
        )
    )

    assert issues == []


def test_large_flat_number_index_does_not_silence_coincidental_amounts():
    from tradingagents.evidence.data_refs import amount_in_number_index

    plain = [116.421568, 59.311304] + [float(i) * 1.7 for i in range(500)]
    plain.append(11758000000.0)
    assert not amount_in_number_index(117.5, "亿元", (plain, []))
    assert not amount_in_number_index(59, "亿元", (plain, []))

    small = [116.421568]
    assert amount_in_number_index(117.5, "亿元", (small, []))
