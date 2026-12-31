"""data_refs 结构与确定性校验测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.evidence.data_refs import (
    _iter_numbers,
    _looks_derived,
    _quote_unit_amounts,
    _threshold_claims,
    _unit_supported,
    normalize_data_refs,
    unit_dimension,
    validate_data_refs,
)
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest


def _evidence_view(tmp_path: Path) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "ev-0001.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "news": [
                        {
                            "title": "14.76亿元资金今日流出电力设备股",
                            "content": "电力设备行业净流出14.76亿元",
                        }
                    ],
                    "归母净利润": 644782963.88,
                    "净利润": 759578483.47,
                    "buyback": "回购资金总额不低于5000万元且不超过1亿元",
                    "holdings": "合计持股数量1.46亿股",
                    "cumulative": "剩余股份总数: 4265.53万",
                    "sector_flow": "17.30亿元主力资金净流出建筑材料板块",
                    "counts": "Bullish: 11, Bearish: 3, Unlabeled: 16",
                    "cashflow": "Capital Expenditure: -2677000000.0",
                    "buyback_yi": "拟0.5亿元至1亿元回购公司股份",
                    "block_trade": "转让总价款为14.38亿元",
                    "shipment": "9月负极材料出货量1.5万吨",
                    "threshold_flow": "中国中免等18股净流出资金超千万元",
                    "csv": "2026-12-04,140.05,141.18,136.51,138.81,345830900,0.0,0.0",
                    "fields": [
                        {"指标": "归母净利润", "20260930": 644782963.88},
                        {"指标": "净利润", "20260930": 759578483.47},
                    ],
                    "values": {"2026-12-08": 51.19526719987911},
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="test-run",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="news sample",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-08T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _error_evidence_view(tmp_path: Path) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "ev-0002.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "error": "No data",
                    "statement_type": "cash_flow",
                }
            }
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="test-run",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0002",
                evidence_type="financials_raw",
                provider="test",
                method="test",
                summary="cash flow unavailable",
                raw_ref="raw/ev-0002.json",
                fetched_at="2026-12-09T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _us_amount_view(tmp_path: Path) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "ev-0003.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "articles": [
                        {
                            "title": "Anthropic unlock",
                            "summary": (
                                "Up to $35 billion of Anthropic stock unlocks "
                                "on Dec. 15"
                            ),
                        },
                        {
                            "title": "Nvidia exposure",
                            "summary": (
                                "Nvidia pouring $10b into Anthropic; deepening "
                                "nearly $50b of exposure"
                            ),
                        },
                        {
                            "title": "Anthropic valuation",
                            "summary": (
                                "Anthropic worth about $1.66 trillion three weeks "
                                "after its IPO"
                            ),
                        },
                        {
                            "title": "Sentiment counts",
                            "summary": (
                                "Bullish: 11 after $8 billion inflow, Bearish: 3, "
                                "Unlabeled: 16"
                            ),
                        },
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="test-run",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0003",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="US news sample",
                raw_ref="raw/ev-0003.json",
                fetched_at="2026-12-13T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _ref(**overrides):
    value = {
        "ref_id": "dr-0001",
        "metric": "电力设备行业资金流出",
        "value": 14.76,
        "unit": "亿元",
        "period": "2026-12-02",
        "basis": "sector",
        "evidence_ids": ["ev-0001"],
        "quote": "14.76亿元资金今日流出电力设备股",
    }
    value.update(overrides)
    return value


def test_normalize_data_refs_requires_core_fields():
    normalized = normalize_data_refs([_ref()])
    assert normalized[0]["ref_id"] == "dr-0001"
    assert normalized[0]["value"] == pytest.approx(14.76)

    with pytest.raises(ValueError, match="unit"):
        normalize_data_refs([_ref(unit="")])
    with pytest.raises(ValueError, match="evidence_ids"):
        normalize_data_refs([_ref(evidence_ids=[])])


def test_normalize_data_refs_rejects_range_and_text_values():
    # 校验消息已改为 i18n 文案，语言随运行 locale 变化；只断言与语言无关的关键内容
    with pytest.raises(ValueError, match="376-410") as range_error:
        normalize_data_refs([_ref(value="376-410", unit="元")])
    assert "narrative" in str(range_error.value)

    with pytest.raises(ValueError, match="narrative"):
        normalize_data_refs([_ref(value="宁德时代新能源科技股份有限公司")])


def test_normalize_data_refs_coerces_descriptive_fields():
    normalized = normalize_data_refs(
        [
            _ref(
                quote=14.76,
                source_path={"path": "raw[x]"},
                formula=["a", 1],
                inputs=[{"metric": "revenue", "value": 100}, 0.5, "x"],
                note=123,
            )
        ]
    )
    ref = normalized[0]

    assert ref["quote"] == "14.76"
    assert ref["source_path"].startswith('{"path"')
    assert ref["formula"] == '["a", 1]'
    assert ref["inputs"][0].startswith('{"metric"')
    assert ref["inputs"][1:] == ["0.5", "x"]
    assert ref["note"] == "123"


def test_unit_supported_includes_common_us_units():
    assert _unit_supported("USD")
    assert _unit_supported("percent")
    assert _unit_supported("percentage")
    assert _unit_supported("pct")
    assert _unit_supported("date (YYYYMMDD)")
    assert _unit_supported("USD (millions)")
    assert _unit_supported("percent (of labeled)")
    assert _unit_supported("count")
    assert _unit_supported("boolean")
    assert _unit_supported("YYYYMMDD")
    assert _unit_supported("subreddits")
    assert _unit_supported("billion CNY")
    assert _unit_supported("billion RMB")
    assert _unit_supported("articles")
    assert _unit_supported("10k tons")
    assert _unit_supported("万吨")
    assert _unit_supported("ratio")
    assert _unit_supported("times")
    assert _unit_supported("multiple")
    assert _unit_supported("dimensionless")
    assert _unit_supported("无量纲")


def test_iter_numbers_ignores_ticker_date_tokens():
    title_numbers = list(
        _iter_numbers(
            "机构风向标 | 科顺股份3007372026年三季度；"
            "科顺股份30073711月24日公告；持仓机构仅6家"
        )
    )
    assert 3007372026.0 not in title_numbers
    assert 30073711.0 not in title_numbers
    assert 6.0 in title_numbers

    assert list(_iter_numbers("成交额 1234567890元")) == [1234567890.0]


def test_looks_derived_recognizes_ratio_metrics_and_derived_quotes():
    assert _looks_derived(
        {
            "metric": "Current Ratio 20260630",
            "quote": "Derived: Current Assets / Current Liabilities",
        }
    )
    assert _looks_derived(
        {
            "metric": "Debt-to-Equity (Parent)",
            "quote": "Derived: Total Debt / Parent Equity",
        }
    )
    assert not _looks_derived(
        {
            "metric": "Corporate Revenue",
            "quote": "Revenue was reported in the filing",
        }
    )


def test_validate_data_refs_classifies_derived_ratio_without_formula(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="Current Ratio 20260630",
        value=1.5857,
        unit="ratio",
        period="20260630",
        basis="consolidated",
        quote="Derived: Current Assets / Current Liabilities",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"
    assert result["rejected"][0]["failure_kind"] == "derived_unverified"


def test_validate_data_refs_accepts_derived_ratio_with_formula(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="Current Ratio 20260630",
        value=1.5857,
        unit="ratio",
        period="20260630",
        basis="consolidated",
        quote="Derived: Current Assets / Current Liabilities",
        formula="current_assets / current_liabilities",
        inputs=["current_assets", "current_liabilities"],
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    # Strict derived validation requires inputs to resolve to same-role ref_ids
    # or numeric constants; free-form names such as current_assets are rejected.
    assert result["status"] == "rejected"
    rejection = result["rejected"][0]
    assert rejection["failure_kind"] == "derived_unverified"
    assert rejection["reason_code"] in {"input_missing", "formula_invalid"}


def test_validate_data_refs_verifies_quoted_value(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(normalize_data_refs([_ref()]), view)
    assert result["status"] == "verified"
    assert result["verified"] == ["dr-0001"]


def test_validate_data_refs_verifies_mapping_quote(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="rsi_14",
        value=51.195,
        unit="index",
        period="2026-12-08",
        basis="indicator_calculation",
        quote='values["2026-12-08"]: 51.19526719987911',
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified"
    assert result["verified"] == ["dr-0001"]
    assert result["warnings"] == []


def test_validate_data_refs_converts_wan_amounts(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="share_buyback_amount",
        value=50_000_000,
        unit="CNY",
        period="2026-11-20",
        basis="company_announcement",
        quote="回购资金总额不低于5000万元且不超过1亿元",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    # 不低于/不超过 is a threshold statement: the bound value is accepted as
    # partial with a warning rather than a verified exact figure.
    assert result["status"] == "partial"
    assert result["partial"] == ["dr-0001"]
    assert result["rejected"] == []
    assert result["threshold_claims"][0]["semantics"] == "lower"


def test_validate_data_refs_allows_unit_equivalent_expressions(tmp_path):
    view = _evidence_view(tmp_path)
    quote = "17.30亿元主力资金净流出建筑材料板块"

    yi_result = validate_data_refs(
        normalize_data_refs(
            [_ref(metric="sector_flow", value=17.3, unit="亿元", quote=quote)]
        ),
        view,
    )
    assert yi_result["status"] == "verified"

    rmb_result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    ref_id="dr-0002",
                    metric="sector_flow",
                    value=1_730_000_000,
                    unit="RMB",
                    quote=quote,
                )
            ]
        ),
        view,
    )
    assert rmb_result["status"] == "verified"

    wrong_unit_result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    ref_id="dr-0003",
                    metric="sector_flow",
                    value=17.3,
                    unit="RMB",
                    quote=quote,
                )
            ]
        ),
        view,
    )
    assert wrong_unit_result["status"] == "rejected"


def test_validate_data_refs_converts_bare_wan_amounts(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="ESOP Accumulation 2022",
        value=42_650_000,
        unit="shares",
        period="2022",
        basis="consolidated",
        quote="剩余股份总数: 4265.53万",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified"
    assert result["verified"] == ["dr-0001"]


def test_validate_data_refs_converts_yi_share_amounts(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="institutional_holding_shares",
        value=146_000_000,
        unit="shares",
        period="2026-10-30",
        basis="quarterly_disclosure",
        quote="合计持股数量1.46亿股",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified"
    assert result["verified"] == ["dr-0001"]


def test_validate_data_refs_still_rejects_10x_with_unit_suffix(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="sector_flow",
        value=173.0,
        unit="亿元",
        period="2026-11-13",
        basis="sector",
        quote="17.30亿元主力资金净流出建筑材料板块",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"
    assert result["rejected"][0]["failure_kind"] == "value_scale_mismatch"


def test_validate_data_refs_rejects_mapping_quote_with_wrong_value(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="rsi_14",
        value=64.0,
        unit="index",
        period="2026-12-08",
        basis="indicator_calculation",
        quote='values["2026-12-08"]: 64.0',
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"


def test_validate_data_refs_does_not_match_bare_number_outside_quote(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="share_buyback_amount",
        value=0.5,
        unit="billion CNY",
        period="2026-12-04",
        basis="company announcement lower bound",
        quote="拟0.5亿元至1亿元回购公司股份",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"


def test_validate_data_refs_matches_billion_cny_against_yi_quote(tmp_path):
    view = _evidence_view(tmp_path)
    lower = _ref(
        metric="share_buyback_amount",
        value=0.05,
        unit="billion CNY",
        period="2026-12-04",
        basis="company announcement lower bound",
        quote="拟0.5亿元至1亿元回购公司股份",
    )
    block = _ref(
        ref_id="dr-0002",
        metric="block_trade_value",
        value=1.438,
        unit="billion CNY",
        period="2026-11-25",
        basis="share transfer agreement",
        quote="转让总价款为14.38亿元",
    )

    result = validate_data_refs(normalize_data_refs([lower, block]), view)

    assert lower["ref_id"] in result["verified"]
    assert block["ref_id"] in result["verified"]


def test_validate_data_refs_matches_10k_tons(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="anode_monthly_shipment",
        value=1.5,
        unit="10k tons",
        period="2026-09",
        basis="company research disclosure",
        quote="9月负极材料出货量1.5万吨",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified"
    assert result["verified"] == ["dr-0001"]


def test_validate_data_refs_matches_negative_cashflow_magnitude(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="Capital Expenditure (Q2)",
        value=2_677_000_000,
        unit="USD",
        period="2026-07-31",
        basis="consolidated",
        quote="Capital Expenditure: -2677000000.0",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified"
    assert result["rejected"] == []
    assert any("dr-0001" in w for w in result["warnings"])


def test_validate_data_refs_rejects_scaled_value(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs([_ref(value=147.6, quote="")]),
        view,
    )
    assert result["status"] == "rejected"
    item = result["rejected"][0]
    assert item["failure_kind"] == "value_scale_mismatch"
    assert "14.76" in item["suggestion"]
    assert item["closest_matches"]
    assert item["suggestion_adjustment"]["new_value"] == pytest.approx(14.76)


def test_validate_data_refs_rejects_error_payload_as_unavailable(tmp_path):
    view = _error_evidence_view(tmp_path)
    ref = _ref(
        ref_id="dr-0002",
        metric="Cash Flow Statement Availability",
        value=0,
        unit="boolean",
        period="current",
        basis="consolidated",
        evidence_ids=["ev-0002"],
        quote="error: No data",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"
    assert result["rejected"][0]["failure_kind"] == "evidence_unavailable"


def test_validate_data_refs_rejects_unknown_evidence(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs([_ref(evidence_ids=["ev-9999"], quote="")]),
        view,
    )
    assert result["status"] == "rejected"
    assert "ev-9999" in result["rejected"][0]["reason"]


def test_validate_data_refs_downgrades_quote_mismatch_to_partial(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs([_ref(quote="14.76亿元资金今日流入电力设备股")]),
        view,
    )
    assert result["status"] == "partial"
    assert result["partial"] == ["dr-0001"]
    assert any("dr-0001" in warning for warning in result["warnings"])


def test_validate_data_refs_marks_derived_fact_partial(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    metric="销售净利率",
                    value=4.15,
                    unit="%",
                    formula="净利润 / 营收",
                    inputs=["dr-0002", "dr-0003"],
                    quote="",
                )
            ]
        ),
        view,
    )
    # Natural-language formula is not an evaluable arithmetic expression under
    # strict derived validation.
    assert result["status"] == "rejected"
    assert result["rejected"][0]["failure_kind"] == "derived_unverified"
    assert result["rejected"][0]["reason_code"] == "formula_invalid"


def test_validate_data_refs_accepts_threshold_bound_as_partial(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    ref_id="dr-009",
                    metric="individual_stock_outflow",
                    value=1000.0,
                    unit="万元",
                    period="2026-11-18",
                    basis="company",
                    quote="中国中免等18股净流出资金超千万元",
                )
            ]
        ),
        view,
    )

    assert result["status"] == "partial"
    assert result["partial"] == ["dr-009"]
    assert result["rejected"] == []
    claim = result["threshold_claims"][0]
    assert claim["ref_id"] == "dr-009"
    assert claim["expression"] == "超千万元"
    assert claim["bound"] == pytest.approx(1000.0)
    assert claim["semantics"] == "lower"


def test_validate_data_refs_accepts_approximate_threshold(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    ref_id="dr-010",
                    metric="individual_stock_outflow",
                    value=1000.0,
                    unit="万元",
                    quote="个股净流出近千万",
                )
            ]
        ),
        view,
    )

    assert result["status"] == "partial"
    assert result["threshold_claims"][0]["semantics"] == "approx"


def test_validate_data_refs_rejects_wrong_threshold_value(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    ref_id="dr-011",
                    metric="individual_stock_outflow",
                    value=1.0,
                    unit="万元",
                    quote="中国中免等18股净流出资金超千万元",
                )
            ]
        ),
        view,
    )

    assert result["status"] == "rejected"
    rejection = result["rejected"][0]
    assert rejection["failure_kind"] == "value_not_found"
    assert rejection["threshold_claim"] is True
    assert rejection["threshold_bound"] == pytest.approx(1000.0)


def test_validate_data_refs_flags_unsupported_unit(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    metric="buyback_amount",
                    value=10000.0,
                    unit="RMB万",
                    quote="",
                )
            ]
        ),
        view,
    )
    # Unknown units no longer fail with unsupported_unit on the direct path;
    # the value must still be locatable in the evidence (unknown units only
    # match literally, never by conversion).
    assert result["status"] == "rejected"
    item = result["rejected"][0]
    assert item["failure_kind"] == "value_not_found"


def test_validate_data_refs_flags_unformulated_derived_value(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    metric="Top 5 Holder Concentration",
                    value=46.66,
                    unit="%",
                    quote="24.61 + 7.12 + 6.83 + 4.80 + 3.30 = 46.66",
                )
            ]
        ),
        view,
    )
    assert result["status"] == "rejected"
    item = result["rejected"][0]
    assert item["failure_kind"] == "derived_unverified"
    assert "formula" in item["suggestion"]


def test_validate_data_refs_accepts_negative_sign_from_context(tmp_path):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs([_ref(value=-14.76)]),
        view,
    )
    # Direction-inferred sign is partial + warning (never verified).
    assert result["status"] == "partial"
    assert result["partial"] == ["dr-0001"]
    assert any("dr-0001" in warning for warning in result["warnings"])


def test_validate_data_refs_does_not_merge_csv_fields(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        ref_id="vol",
        metric="volume",
        value=345830900,
        unit="shares",
        period="2026-12-04",
        basis="kline_history",
        quote="2026-12-04 Volume: 345830900",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["rejected"] == []
    assert "vol" in result["partial"] or "vol" in result["verified"]


def test_source_path_verifies_attributable_and_consolidated_fields(tmp_path):
    view = _evidence_view(tmp_path)
    refs = normalize_data_refs(
        [
            _ref(
                metric="归属于母公司股东的净利润",
                value=6.45,
                unit="亿元",
                period="2026Q3",
                basis="attributable",
                source_path="raw_payload.fields[0].20260930",
                quote="",
            ),
            _ref(
                ref_id="dr-0002",
                metric="净利润",
                value=7.59,
                unit="亿元",
                period="2026Q3",
                basis="consolidated",
                source_path="raw_payload.fields[1].20260930",
                quote="",
            ),
        ]
    )
    result = validate_data_refs(refs, view)
    assert result["status"] == "verified"
    assert result["verified"] == ["dr-0001", "dr-0002"]


def test_source_path_rejects_basis_mismatch(tmp_path):
    view = _evidence_view(tmp_path)
    ref = _ref(
        metric="归属于母公司股东的净利润",
        value=7.59,
        unit="亿元",
        period="2026Q3",
        basis="attributable",
        source_path="raw_payload.fields[1].20260930",
        quote="",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected"
    assert "source_path" in result["rejected"][0]["reason"]


def _view_with_payload(tmp_path: Path, payload: dict) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps({"raw_payload": payload}, ensure_ascii=False),
        encoding="utf-8",
    )
    item = EvidenceItem(
        evidence_id="ev-0001",
        evidence_type="news_raw",
        provider="test",
        method="test",
        summary="test evidence",
        raw_ref="raw/ev-0001.json",
        fetched_at="2026-12-08T00:00:00Z",
    )
    manifest = EvidenceManifest(
        run_id="test-run",
        recipe_id="test",
        recipe_version="1",
        items=[item],
    )
    return EvidenceView(manifest.items, raw_dir)


def test_quote_with_percentage_does_not_hide_plain_value(tmp_path):
    view = _view_with_payload(
        tmp_path,
        {"snapshot": "最新收盘价：42.47，涨跌幅：-0.21%"},
    )
    ref = _ref(
        metric="close",
        value=42.47,
        unit="CNY",
        period="2026-12-10",
        basis="snapshot",
        quote="最新收盘价：42.47，涨跌幅：-0.21%",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] != "rejected"


def test_large_amount_does_not_match_unrelated_historical_value(tmp_path):
    view = _view_with_payload(
        tmp_path,
        {"fields": [{"指标": "现金等价物", "20100630": 168345000000.0}]},
    )
    ref = _ref(
        metric="归母净利润",
        value=168302000000.0,
        unit="CNY",
        period="20251231",
        basis="attributable",
        quote="归属于母公司股东的净利润: 168302000000.0 (报告日 20251231)",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected"
    assert result["rejected"][0]["suggestion_adjustment"] is None


def test_unsafe_10x_suggestion_is_marked_ambiguous(tmp_path):
    view = _view_with_payload(
        tmp_path,
        {
            "rows": [
                {"holder": "A", "ratio": 19.0},
                {"holder": "B", "ratio": 18.07},
                {"holder": "C", "ratio": 1.88},
            ]
        },
    )
    ref = _ref(
        metric="第一大股东持股比例",
        value=18.75,
        unit="%",
        period="20251231",
        basis="consolidated",
        quote="招商局集团有限公司 hold_ratio: 18.75",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected"
    item = result["rejected"][0]
    assert item["suggestion_adjustment"] is None
    assert "18.75" in item["suggestion"]


def test_year_month_unit_is_treated_as_date(tmp_path):
    view = _view_with_payload(
        tmp_path,
        {"latest_data_date": "2026年11月份"},
    )
    ref = _ref(
        metric="CPI最新数据日期",
        value=202611.0,
        unit="年月",
        period="2026-11",
        basis="macro",
        quote="latest_data_date: 2026年11月份",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified"

def test_usd_scale_units_and_quote_amounts_are_supported():
    assert _unit_supported("亿美元")
    assert _unit_supported("万亿美元")
    assert unit_dimension("亿美元") == "amount"
    assert _quote_unit_amounts("Up to $35 billion of stock unlocks") == [
        35_000_000_000.0
    ]
    assert _quote_unit_amounts("deepening nearly $50b of exposure") == [
        50_000_000_000.0
    ]
    assert _quote_unit_amounts("worth about $1.66 trillion") == [
        1_660_000_000_000.0
    ]
    assert _quote_unit_amounts("5 big") == []


def test_usd_quote_value_matches_supported_units(tmp_path: Path):
    view = _us_amount_view(tmp_path)
    ref = _ref(
        ref_id="us-1",
        metric="Anthropic unlock",
        value=350.0,
        unit="亿美元",
        period="2026-12-15",
        basis="company",
        evidence_ids=["ev-0003"],
        quote="Up to $35 billion of Anthropic stock unlocks on Dec. 15",
    )

    result = validate_data_refs([ref], view)

    assert result["status"] == "verified"
    assert not result["rejected"]


def test_usd_quote_scale_mismatch_suggests_correct_value(tmp_path: Path):
    view = _us_amount_view(tmp_path)
    ref = _ref(
        ref_id="us-2",
        metric="Anthropic unlock",
        value=35.0,
        unit="亿美元",
        period="2026-12-15",
        basis="company",
        evidence_ids=["ev-0003"],
        quote="Up to $35 billion of Anthropic stock unlocks on Dec. 15",
    )

    result = validate_data_refs([ref], view)

    assert result["status"] == "rejected"
    rejection = result["rejected"][0]
    assert rejection["failure_kind"] == "value_scale_mismatch"
    assert rejection["suggestion_adjustment"]["new_value"] == 350.0
    assert "350" in rejection["suggestion"]


def test_trillion_quote_matches_wan_yi_usd_unit(tmp_path: Path):
    view = _us_amount_view(tmp_path)
    ref = _ref(
        ref_id="us-3",
        metric="Anthropic valuation",
        value=1.66,
        unit="万亿美元",
        period="2026-12-13",
        basis="company",
        evidence_ids=["ev-0003"],
        quote="Anthropic worth about $1.66 trillion three weeks after its IPO",
    )

    result = validate_data_refs([ref], view)

    assert result["status"] == "verified"
    assert not result["rejected"]


def test_quote_amount_does_not_reject_non_amount_units(tmp_path: Path):
    view = _us_amount_view(tmp_path)
    ref = _ref(
        ref_id="count-1",
        metric="Bullish message count",
        value=11.0,
        unit="count",
        period="2026-12-13",
        basis="sample",
        evidence_ids=["ev-0003"],
        quote="Bullish: 11 after $8 billion inflow, Bearish: 3, Unlabeled: 16",
    )

    result = validate_data_refs([ref], view)

    assert not any(
        item.get("failure_kind") == "value_scale_mismatch"
        for item in result["rejected"]
    )

def test_unit_label_in_quote_is_not_threshold_claim():
    ref = _ref(
        value=-48.89,
        unit="亿元",
        quote="主力资金流量（万元） 600036 招商银行 0.09 0.51 -48888.61",
    )
    assert _threshold_claims(ref) == []


def test_threshold_prefix_still_parses_bare_magnitude():
    ref = _ref(
        value=1000.0,
        unit="万元",
        quote="净流出资金超千万元",
    )
    claims = _threshold_claims(ref)
    assert claims
    assert claims[0]["bound"] == 1000.0


@pytest.mark.parametrize(
    ("quote", "expected_bound", "expected_semantics"),
    [
        ("富临精工(300432)预期涨幅接近九成", 90.0, "approx"),
        ("富临精工预期涨幅近九成", 90.0, "approx"),
        ("预期涨幅九成", 90.0, "approx"),
        ("超九成公司预增", 90.0, "lower"),
        ("不足五成公司预增", 50.0, "upper"),
    ],
)
def test_threshold_claims_parse_chinese_cheng_percentage(
    quote, expected_bound, expected_semantics
):
    ref = {"value": expected_bound, "unit": "%", "quote": quote}
    claims = _threshold_claims(ref)
    assert claims
    assert claims[0]["quote_unit"] == "成"
    assert claims[0]["bound"] == pytest.approx(expected_bound)
    assert claims[0]["semantics"] == expected_semantics


def test_validate_data_refs_accepts_chinese_cheng_threshold_as_partial(
    tmp_path,
):
    view = _evidence_view(tmp_path)
    result = validate_data_refs(
        normalize_data_refs(
            [
                _ref(
                    ref_id="dr-012",
                    metric="expected_upside",
                    value=90.0,
                    unit="%",
                    quote="富临精工(300432)预期涨幅接近九成",
                )
            ]
        ),
        view,
    )

    assert result["status"] == "partial"
    assert result["partial"] == ["dr-012"]
    assert result["rejected"] == []
    claim = result["threshold_claims"][0]
    assert claim["expression"] == "接近九成"
    assert claim["bound"] == pytest.approx(90.0)
    assert claim["semantics"] == "approx"

def test_percent_value_matches_decimal_ratio_evidence(tmp_path):
    view = _view_with_payload(
        tmp_path,
        {
            "financials": {
                "profitMargins": 0.27604,
                "returnOnEquity": 1.42312,
            }
        },
    )
    ref = _ref(
        ref_id="dr-0101",
        metric="Net Profit Margin",
        value=27.6,
        unit="%",
        period="2026Q3",
        basis="consolidated",
        quote="profitMargins: 0.27604",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified"


def test_bug_r13_001_baifendian_classifier(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "ev-0028.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "articles": [
                        {
                            "title": "机构风向标 | 富临精工(300432)2026年三季度已披露前十大机构持股比例合计下跌3.11个百分点"
                        }
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="test",
        ticker="300432",
        recipe_id="default",
        recipe_version="1",
        created_at="2026-12-29T00:00:00",
        items=[
            EvidenceItem(
                evidence_id="ev-0028",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="test",
                raw_ref="raw/ev-0028.json",
                fetched_at="2026-12-29T00:00:00Z",
            )
        ],
    )
    (tmp_path / "evidence_manifest.json").write_text(
        manifest.model_dump_json(), encoding="utf-8"
    )
    view = EvidenceView(manifest.items, raw_dir)
    ref = _ref(
        ref_id="n09",
        metric="前十大机构持股比例合计下跌幅度",
        value=3.11,
        unit="百分点",
        period="2026年三季度",
        basis="attributable",
        evidence_ids=["ev-0028"],
        quote="机构风向标 | 富临精工(300432)2026年三季度已披露前十大机构持股比例合计下跌3.11个百分点",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified", result
    assert result["verified"] == ["n09"]


@pytest.mark.parametrize(
    ("evidence_text", "value", "unit"),
    [
        ("前十大机构持股比例合计下跌3.11个百分点", 3.11, "百分点"),
        ("前十大机构持股比例合计下跌3.11百分点", 3.11, "百分点"),
        ("前十大机构持股比例合计下跌3.11 个百分点", 3.11, "个百分点"),
        ("机构持股比例合计下跌3.11 percentage points", 3.11, "percentage points"),
        ("机构持股比例合计下跌3.11 pp", 3.11, "pp"),
    ],
)
def test_baifendian_unit_variants_match_direct_quote(tmp_path, evidence_text, value, unit):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps(
            {"raw_payload": {"news": [{"title": evidence_text}]}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="test",
        ticker="300432",
        recipe_id="default",
        recipe_version="1",
        created_at="2026-12-29T00:00:00",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="test",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-29T00:00:00Z",
            )
        ],
    )
    view = EvidenceView(manifest.items, raw_dir)
    ref = _ref(
        ref_id="n09",
        metric="前十大机构持股比例合计下跌幅度",
        value=value,
        unit=unit,
        period="2026年三季度",
        basis="attributable",
        evidence_ids=["ev-0001"],
        quote=evidence_text,
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified", result
    assert result["verified"] == ["n09"]


@pytest.mark.parametrize(
    ("value", "unit"),
    [
        (31.1, "百分点"),  # 10x 放大
        (3.11, "%"),  # 错量纲：% 与 百分点 不可混同
        (0.311, "百分点"),  # 0.1x 缩小
    ],
)
def test_baifendian_unit_variants_still_reject_bad_refs(tmp_path, value, unit):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "news": [
                        {"title": "前十大机构持股比例合计下跌3.11个百分点"}
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="test",
        ticker="300432",
        recipe_id="default",
        recipe_version="1",
        created_at="2026-12-29T00:00:00",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="test",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-29T00:00:00Z",
            )
        ],
    )
    view = EvidenceView(manifest.items, raw_dir)
    ref = _ref(
        ref_id="n09",
        metric="持股比例变动",
        value=value,
        unit=unit,
        period="2026年三季度",
        basis="attributable",
        evidence_ids=["ev-0001"],
        quote="前十大机构持股比例合计下跌3.11个百分点",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"], result


def test_percent_value_still_rejects_unrelated_ratio(tmp_path):
    view = _view_with_payload(tmp_path, {"financials": {"profitMargins": 0.1234}})
    ref = _ref(
        metric="Net Profit Margin",
        value=27.6,
        unit="%",
        period="TTM",
        basis="company",
        quote="profitMargins: 0.1234",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected"
    assert result["rejected"][0]["failure_kind"] in {
        "value_not_found",
        "derived_unverified",
    }


def test_percent_mapping_quote_matches_decimal_ratio(tmp_path):
    view = _view_with_payload(
        tmp_path,
        {"values": {"2026-12-11": 0.4670467735658875}},
    )
    ref = _ref(
        metric="Money Flow Index",
        value=46.7,
        unit="%",
        period="2026-12-11",
        basis="market",
        quote='values["2026-12-11"]: 0.4670467735658875',
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified", result["rejected"]

def test_small_percent_does_not_match_unrelated_small_ratio(tmp_path):
    view = _view_with_payload(
        tmp_path,
        {"financials": {"dividendYield": 0.005}},
    )
    ref = _ref(
        metric="Dividend Yield",
        value=0.78,
        unit="%",
        period="TTM",
        basis="company",
        quote="dividendYield: 0.005",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected"


# ---------------------------------------------------------------------------
# BUG-R13-003: 百分点单位的方向符号推断与「变动/变化」signed 分类
# ---------------------------------------------------------------------------

_BUG_R13_003_QUOTE = (
    "机构风向标 | 富临精工(300432)2026年三季度已披露前十大机构持股比例合计下跌3.11个百分点"
)
_BUG_R13_003_QUOTE_UP = (
    "机构风向标 | 富临精工(300432)2026年三季度已披露前十大机构持股比例合计上涨3.11个百分点"
)
_BUG_R13_003_METRIC = "前十大机构持股比例合计变动"


def _baifendian_view(tmp_path: Path, quote: str) -> EvidenceView:
    """构造只含一条新闻标题证据的最小 EvidenceView。"""
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps(
            {"raw_payload": {"articles": [{"title": quote}]}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="test",
        ticker="300432",
        recipe_id="default",
        recipe_version="1",
        created_at="2026-12-29T00:00:00",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="test",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-29T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def test_baifendian_negative_value_sign_inferred(tmp_path):
    """-3.11 百分点 + 变动 + 下跌3.11个百分点 → partial（sign_inferred），不再 rejected。"""
    view = _baifendian_view(tmp_path, _BUG_R13_003_QUOTE)
    ref = _ref(
        ref_id="d_inst_change",
        metric=_BUG_R13_003_METRIC,
        value=-3.11,
        unit="百分点",
        period="2026年三季度",
        basis="界面新闻标题所述2026年三季报已披露口径",
        evidence_ids=["ev-0001"],
        quote=_BUG_R13_003_QUOTE,
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "partial", result
    assert result["rejected"] == [], result["rejected"]
    assert result["partial"] == ["d_inst_change"], result["partial"]
    reasons = result.get("warnings") or []
    assert any("方向词" in str(item) for item in reasons), reasons


def test_baifendian_positive_value_against_down_quote_not_verified(tmp_path):
    """+3.11 百分点 + 变动 对「下跌3.11个百分点」不得静默 verified。"""
    view = _baifendian_view(tmp_path, _BUG_R13_003_QUOTE)
    ref = _ref(
        ref_id="d_inst_change",
        metric=_BUG_R13_003_METRIC,
        value=3.11,
        unit="百分点",
        period="2026年三季度",
        basis="attributable",
        evidence_ids=["ev-0001"],
        quote=_BUG_R13_003_QUOTE,
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["reason_code"] == "opposite_direction", result


def test_baifendian_negative_value_against_up_quote_rejected(tmp_path):
    """证据「上涨3.11个百分点」而 ref -3.11 百分点 → opposite_direction rejected。"""
    view = _baifendian_view(tmp_path, _BUG_R13_003_QUOTE_UP)
    ref = _ref(
        ref_id="d_inst_change",
        metric=_BUG_R13_003_METRIC,
        value=-3.11,
        unit="百分点",
        period="2026年三季度",
        basis="attributable",
        evidence_ids=["ev-0001"],
        quote=_BUG_R13_003_QUOTE_UP,
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["reason_code"] == "opposite_direction", result


@pytest.mark.parametrize(
    ("value", "unit"),
    [
        (31.1, "百分点"),  # 10x
        (0.311, "百分点"),  # 0.1x
        (3.11, "%"),  # 错量纲：% 与 百分点 不互相换算
    ],
)
def test_baifendian_scale_and_unit_still_rejected(tmp_path, value, unit):
    """10x/0.1x 与 unit=% 对「百分点」证据仍应拒绝。"""
    view = _baifendian_view(tmp_path, _BUG_R13_003_QUOTE)
    ref = _ref(
        ref_id="d_inst_change",
        metric=_BUG_R13_003_METRIC,
        value=value,
        unit=unit,
        period="2026年三季度",
        basis="attributable",
        evidence_ids=["ev-0001"],
        quote=_BUG_R13_003_QUOTE,
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"], result


def test_baifendian_magnitude_metric_positive_value_verified(tmp_path):
    """幅度类（下跌幅度）正数 3.11 百分点对「下跌3.11个百分点」仍 verified（n09 场景）。"""
    view = _baifendian_view(tmp_path, _BUG_R13_003_QUOTE)
    ref = _ref(
        ref_id="n09",
        metric="前十大机构持股比例合计下跌幅度",
        value=3.11,
        unit="百分点",
        period="2026年三季度",
        basis="attributable",
        evidence_ids=["ev-0001"],
        quote=_BUG_R13_003_QUOTE,
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified", result
    assert result["verified"] == ["n09"]


def test_baifendian_non_signed_dimensions_unaffected(tmp_path):
    """quantity/count/duration 非符号量不得被方向拒绝（正数 3.11 配下跌不误拒）。"""
    from tradingagents.evidence.data_refs import _direction_allows_sign_inference

    assert _direction_allows_sign_inference("变动数量", "股") is False
    assert _direction_allows_sign_inference("下跌天数", "天") is False
    assert _direction_allows_sign_inference("变动项数", "项") is False
    assert _direction_allows_sign_inference("变动", "百分点") is True


def test_baifendian_aliases_still_literal_equivalent(tmp_path):
    """百分点/个百分点/percentage points/pp 别名仍字面等价（BUG-R13-001 不回归）。"""
    from tradingagents.evidence.data_refs import _unit_key

    assert _unit_key("百分点") == _unit_key("个百分点")
    assert _unit_key("percentage points") == _unit_key("百分点")
    assert _unit_key("pp") == _unit_key("百分点")
    # 别名等价但不与 % 换算
    assert _unit_key("%") != _unit_key("百分点")
