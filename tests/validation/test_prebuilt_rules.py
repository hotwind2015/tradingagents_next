"""预置校验规则测试。"""

from __future__ import annotations

from types import SimpleNamespace

from config.validation_rules.report_numeric_scale import _collect_refs as _numeric_scale_collect_refs
from tradingagents.validation import RuleContext, load_rules


class FakeEvidence:
    evidence_ids = {"ev-0001"}

    def get(self, evidence_id):
        return SimpleNamespace(summary="14.76亿元资金今日流出电力设备股")

    def get_raw(self, evidence_id):
        return {"text": "14.76亿元资金今日流出电力设备股"}


class FakeOutput:
    def __init__(self, narrative="", data_refs=None):
        self.narrative = narrative
        self.fields = {"data_refs": data_refs or []}


def _rule(rule_id):
    return next(rule for rule in load_rules() if rule.rule_id == rule_id)


def test_news_fund_flow_scale_detects_10x():
    rule = _rule("news_fund_flow_scale")
    output = FakeOutput(
        data_refs=[
            {
                "ref_id": "dr-001",
                "metric": "电力设备行业资金流出",
                "value": 147.6,
                "unit": "亿元",
                "period": "2026-12-02",
                "basis": "sector",
                "evidence_ids": ["ev-0001"],
            }
        ]
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="news_analyst",
            output=output,
            evidence_view=FakeEvidence(),
        )
    )

    assert issues
    assert issues[0].blocking is True
    assert "10x" in issues[0].message


def test_profit_attribution_detects_consolidated_labeled_as_parent():
    rule = _rule("profit_attribution")
    output = FakeOutput(
        narrative="归母净利 7.60 亿元，同比 +98.4%",
        data_refs=[
            {
                "ref_id": "net_income",
                "metric": "净利润",
                "value": 759578483.47,
                "unit": "CNY",
                "period": "2026Q3",
                "basis": "consolidated",
                "evidence_ids": ["ev-0001"],
            },
            {
                "ref_id": "attributable_net_income",
                "metric": "归属于母公司股东的净利润",
                "value": 644782963.88,
                "unit": "CNY",
                "period": "2026Q3",
                "basis": "attributable",
                "evidence_ids": ["ev-0001"],
            },
        ],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="fundamentals_analyst",
            output=output,
            evidence_view=FakeEvidence(),
        )
    )

    assert issues
    assert issues[0].blocking is True
    assert "归母" in issues[0].message


def test_profit_attribution_ignores_numeric_substrings_and_ratio_refs():
    rule = _rule("profit_attribution")
    output = FakeOutput(
        narrative=(
            "2026Q3当季归母净利润30637421.59元（派生，ev-0002）；"
            "经营活动净现金/归母净利润2.32715倍（ev-0004）。"
        ),
        data_refs=[
            {
                "ref_id": "R012",
                "metric": "净利润",
                "value": 150289513.27,
                "unit": "元",
                "period": "2026Q3",
                "basis": "consolidated",
                "evidence_ids": ["ev-0002"],
            },
            {
                "ref_id": "R110",
                "metric": "经营活动净现金/归属母公司的净利润",
                "value": 2.32715,
                "unit": "倍",
                "period": "2026Q3",
                "basis": "consolidated",
                "evidence_ids": ["ev-0004"],
            },
        ],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="fundamentals_analyst",
            output=output,
            evidence_view=FakeEvidence(),
        )
    )

    assert not issues


def test_profit_attribution_still_flags_consolidated_amount_with_ratio_present():
    rule = _rule("profit_attribution")
    output = FakeOutput(
        narrative="归母净利润 1.5 亿元，同比 +98.36%。",
        data_refs=[
            {
                "ref_id": "R012",
                "metric": "净利润",
                "value": 150289513.27,
                "unit": "元",
                "period": "2026Q3",
                "basis": "consolidated",
                "evidence_ids": ["ev-0002"],
            },
            {
                "ref_id": "R110",
                "metric": "经营活动净现金/归属母公司的净利润",
                "value": 2.32715,
                "unit": "倍",
                "period": "2026Q3",
                "basis": "consolidated",
                "evidence_ids": ["ev-0004"],
            },
        ],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="fundamentals_analyst",
            output=output,
            evidence_view=FakeEvidence(),
        )
    )

    assert len(issues) == 1
    assert issues[0].blocking is True


def test_profit_attribution_allows_explicit_separation():
    rule = _rule("profit_attribution")
    output = FakeOutput(
        narrative="合并净利润 7.60 亿元，归母净利润 6.45 亿元",
        data_refs=[
            {
                "ref_id": "net_income",
                "metric": "净利润",
                "value": 759578483.47,
                "unit": "CNY",
                "period": "2026Q3",
                "basis": "consolidated",
                "evidence_ids": ["ev-0001"],
            },
            {
                "ref_id": "attributable_net_income",
                "metric": "归属于母公司股东的净利润",
                "value": 644782963.88,
                "unit": "CNY",
                "period": "2026Q3",
                "basis": "attributable",
                "evidence_ids": ["ev-0001"],
            },
        ],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="fundamentals_analyst",
            output=output,
            evidence_view=FakeEvidence(),
        )
    )

    assert not issues


def test_period_label_warns_on_ttm_with_quarterly_refs():
    rule = _rule("period_label")
    output = FakeOutput(
        narrative="2026Q3 TTM 归母净利 7.6 亿元",
        data_refs=[
            {
                "ref_id": "net_income",
                "metric": "净利润",
                "value": 759578483.47,
                "unit": "CNY",
                "period": "2026Q3",
                "basis": "consolidated",
                "evidence_ids": ["ev-0001"],
            }
        ],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="fundamentals_analyst",
            output=output,
            evidence_view=FakeEvidence(),
        )
    )

    assert issues
    assert issues[0].severity == "warning"
    assert issues[0].blocking is False


def test_report_numeric_scale_detects_10x_in_report_text():
    rule = _rule("report_numeric_scale")
    prior = {
        "news_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {"downstream_allowed": True},
                "data_refs": [
                    {
                        "ref_id": "DR-1",
                        "metric": "sector_net_outflow_nov11",
                        "value": 25.28,
                        "unit": "亿元",
                    },
                    {
                        "ref_id": "DR-2",
                        "metric": "sector_net_outflow_dec2",
                        "value": 14.76,
                        "unit": "亿元",
                    },
                    {
                        "ref_id": "DR-3",
                        "metric": "margin_balance_decline_4day",
                        "value": 178.02,
                        "unit": "亿元",
                    },
                ],
            }
        )
    }
    bad_text = "板块11/11流出252.8亿，12/2流出147.6亿，融资余额累计-1780亿"
    good_text = "板块11/11流出25.28亿，12/2流出14.76亿，融资余额累计-178.02亿"

    bad_issues = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text=bad_text,
            config={"prior_outputs": prior},
        )
    )
    good_issues = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text=good_text,
            config={"prior_outputs": prior},
        )
    )

    assert len(bad_issues) == 3
    assert all(issue.blocking for issue in bad_issues)
    assert not good_issues

    first = bad_issues[0]
    assert first.details["old"] == "252.8亿"
    assert first.details["new"] == "25.28亿"
    assert first.details["occurrences"] == 1
    assert first.details["context_before"]
    assert first.details["context_after"]

    repeated = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text="净流出252.8亿，随后再度净流出252.8亿",
            config={"prior_outputs": prior},
        )
    )
    assert len(repeated) == 1
    assert repeated[0].details["occurrences"] == 2


def test_report_numeric_scale_handles_english_prose_with_chinese_units():
    rule = _rule("report_numeric_scale")
    prior = {
        "news_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {"downstream_allowed": True},
                "data_refs": [
                    {
                        "ref_id": "dr-001",
                        "metric": "sector_net_outflow",
                        "value": 25.28,
                        "unit": "亿元",
                        "evidence_ids": ["ev-0001"],
                    }
                ],
            }
        )
    }

    issues = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text="The sector recorded a net outflow of 252.8亿 on the day.",
            config={"prior_outputs": prior},
        )
    )

    assert len(issues) == 1
    assert issues[0].details["old"] == "252.8亿"
    assert issues[0].details["new"] == "25.28亿"


class BareAmountEvidence:
    """Evidence whose macro payload stores amounts without unit labels."""

    evidence_ids = {"ev-0014"}

    def get(self, evidence_id):
        return SimpleNamespace(summary="social financing macro table")

    def get_raw(self, evidence_id):
        return {
            "data": [
                {"date": "2026年09月份", "当月": 3538.0},
                {"date": "2026年10月份", "当月": -5846.0},
            ]
        }


class AmountEvidence:
    """Balance-sheet evidence with unit-bearing amounts."""

    evidence_ids = {"ev-0001"}

    def get(self, evidence_id):
        return SimpleNamespace(summary="合同负债152.8亿元，短期借款39.3亿元")

    def get_raw(self, evidence_id):
        return {"text": "合同负债152.8亿元，短期借款39.3亿元"}


def test_narrative_amount_scale_accepts_bare_evidence_amounts():
    rule = _rule("narrative_amount_scale")
    output = SimpleNamespace(
        narrative="10月社融当月-5846亿元、累计同比-24.85%",
        fields={},
        cited_evidence=["ev-0014"],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="research_manager",
            output=output,
            evidence_view=BareAmountEvidence(),
        )
    )

    assert issues == []


def test_narrative_amount_scale_detects_true_10x_and_exposes_details():
    rule = _rule("narrative_amount_scale")
    output = SimpleNamespace(
        narrative="合同负债1528亿元，短期借款393亿元",
        fields={},
        cited_evidence=["ev-0001"],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="research_manager",
            output=output,
            evidence_view=AmountEvidence(),
        )
    )

    assert issues
    assert issues[0].details["old"] == "1528亿元"
    assert issues[0].details["new"] == "152.8亿元"
    assert issues[0].details["occurrences"] == 1
    assert issues[0].details["context_before"]
    assert issues[0].details["evidence_ids"] == ["ev-0001"]


def test_narrative_amount_scale_skips_corrective_mentions():
    rule = _rule("narrative_amount_scale")
    output = SimpleNamespace(
        narrative="合同负债152.8亿元（非1528亿元），短期借款39.3亿元（非393亿元）",
        fields={},
        cited_evidence=["ev-0001"],
    )

    issues = rule.check(
        RuleContext(
            stage="analyst_output",
            role_id="research_manager",
            output=output,
            evidence_view=AmountEvidence(),
        )
    )

    assert issues == []


def test_report_numeric_scale_skips_corrective_mentions():
    rule = _rule("report_numeric_scale")
    prior = {
        "news_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {"downstream_allowed": True},
                "data_refs": [
                    {
                        "ref_id": "dr-001",
                        "metric": "sector_net_inflow",
                        "value": 17.32,
                        "unit": "亿元",
                        "evidence_ids": ["ev-0028"],
                    }
                ],
            }
        )
    }

    issues = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text="初稿曾误写为非173.2亿元净流入，正确值为17.32亿元净流入。",
            config={"prior_outputs": prior},
        )
    )

    assert issues == []





def test_report_numeric_scale_detects_wan_yuan_to_yi_10x():
    rule = _rule("report_numeric_scale")
    prior = {
        "sentiment_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {"downstream_allowed": True},
                "data_refs": [
                    {
                        "ref_id": "dr-15",
                        "metric": "net_outflow_1215",
                        "basis": "主力资金净流出",
                        "value": 59000.0,
                        "unit": "万元",
                        "evidence_ids": ["ev-0028"],
                    }
                ],
            }
        )
    }
    issues = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text="12月15日主力资金净流出 -59 亿元",
            config={"prior_outputs": prior},
        )
    )

    assert len(issues) == 1
    assert issues[0].details["old"] == "-59 亿元"
    assert issues[0].details["new"] == "-5.9 亿元"


def test_report_numeric_scale_detects_aggregated_multi_day_10x():
    rule = _rule("report_numeric_scale")
    prior = {
        "sentiment_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {"downstream_allowed": True},
                "data_refs": [
                    {
                        "ref_id": f"dr-{index}",
                        "metric": f"net_outflow_{day}",
                        "value": value,
                        "unit": "万元",
                        "evidence_ids": ["ev-0028"],
                    }
                    for index, (day, value) in enumerate(
                        [(1211, 48888.61), (1214, 9584.73), (1215, 59031.21)],
                        start=1,
                    )
                ],
            }
        )
    }
    issues = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text="12月11-15日主力净流出合计 117.5亿元",
            config={"prior_outputs": prior},
        )
    )

    assert len(issues) == 1
    assert issues[0].details["old"] == "117.5亿元"
    assert "aggregate" in issues[0].details["ref_id"]


def test_report_numeric_scale_detects_billion_cny_10x():
    rule = _rule("report_numeric_scale")
    prior = {
        "news_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {"downstream_allowed": True},
                "data_refs": [
                    {
                        "ref_id": "dr-001",
                        "metric": "perpetual_bond_outflow",
                        "value": 230.0,
                        "unit": "亿元",
                        "evidence_ids": ["ev-0028"],
                    }
                ],
            }
        )
    }
    issues = rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text="Capital action with net outflow of 230 billion CNY.",
            config={"prior_outputs": prior},
        )
    )

    assert len(issues) == 1
    assert issues[0].details["old"] == "230 billion CNY"
    assert issues[0].details["new"] == "23 billion CNY"


# --- V-043: 千分位尾段、元/股股价、partial 阈值引用与容差边界 -----------------

def _v043_prior():
    """复刻 95efda 的两条上游：verified 精确资金 ref + partial 阈值 ref。"""
    return {
        "sentiment_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {
                    "downstream_allowed": True,
                    "verified": ["ref_exact"],
                    "partial": ["ref_15"],
                    "threshold_claims": [
                        {
                            "ref_id": "ref_15",
                            "expression": "超千万元",
                            "semantics": "lower",
                            "bound": 1000.0,
                            "value": 1000.0,
                            "unit": "万元",
                        }
                    ],
                },
                "data_refs": [
                    {
                        "ref_id": "ref_exact",
                        "metric": "verified_net_outflow",
                        "value": 1000.0,
                        "unit": "万元",
                        "evidence_ids": ["ev-0028"],
                    },
                    {
                        "ref_id": "ref_15",
                        "metric": "眼科医疗概念主力资金净流出下限",
                        "basis": "证券时报网概念板块统计（原文表述为“超千万元”）",
                        "value": 1000.0,
                        "unit": "万元",
                        "evidence_ids": ["ev-0028"],
                    },
                ],
            }
        )
    }


def _check_v043(rule, report_text, prior=None):
    return rule.check(
        RuleContext(
            stage="report_final",
            role_id="report_generator",
            output=FakeOutput(),
            evidence_view=FakeEvidence(),
            report_text=report_text,
            config={"prior_outputs": prior if prior is not None else _v043_prior()},
        )
    )


def test_report_numeric_scale_v043_ignores_thousand_separator_tails_and_share_prices():
    rule = _rule("report_numeric_scale")
    report_text = (
        "筹资活动现金流量净额1,547,082,032.86元，偿还债务支付272,133,890.81元 [ev-0003]。"
        "2026Q3货币资金160,225,370.99元、交易性金融资产1,480,482,239.06元。"
        "回购价格不超过6.92元/股，股价4.94元/股，资金总额下限1000万元 [ev-0028]。"
    )
    assert _check_v043(rule, report_text) == []


def test_report_numeric_scale_v043_excludes_partial_threshold_refs():
    rule = _rule("report_numeric_scale")
    prior = _v043_prior()
    refs = _numeric_scale_collect_refs(prior)
    assert [ref["ref_id"] for ref in refs] == ["ref_exact"]
    assert all("verified" not in issue.message for issue in _check_v043(rule, "流出1000万元", prior))


def test_report_numeric_scale_v043_no_additive_floor_in_yi_space():
    """0.1 亿元 / 10 = 0.01 亿元：32.86 元不再因 0.01 亿元绝对容差误命中。"""
    rule = _rule("report_numeric_scale")
    assert _check_v043(rule, "主力资金净流出32.86元 [ev-0028]") == []
    # 真实 10x 偏小（1 亿元写成 1000 万元 / 反过来）仍须拦截。
    issues = _check_v043(rule, "主力资金净流出100万元 [ev-0028]")
    assert len(issues) == 1
    assert issues[0].details["old"] == "100万元"
    assert issues[0].details["new"] == "1000万元"


def test_report_numeric_scale_v043_still_catches_real_10x_error():
    rule = _rule("report_numeric_scale")
    prior = {
        "news_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {"downstream_allowed": True, "verified": ["dr-001"]},
                "data_refs": [
                    {
                        "ref_id": "dr-001",
                        "metric": "sector_net_outflow",
                        "value": 230.0,
                        "unit": "亿元",
                        "evidence_ids": ["ev-0028"],
                    }
                ],
            }
        )
    }
    issues = _check_v043(rule, "Capital action with net outflow of 230 billion CNY.", prior)
    assert len(issues) == 1
    assert issues[0].details["old"] == "230 billion CNY"
    assert issues[0].blocking is True

