"""V-040 / V-041 / V-042 发版前修复回归测试。

覆盖：count 维度数组长度计数（V-040）、area 维度与面积单位（V-041）、
count 维度中文数词计数（V-042）。正确值转 partial 且不阻断；错误值、
未知单位和没有数量锚点的 quote 仍被拒绝。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.evidence.data_refs import (
    _parse_chinese_number,
    _unit_supported,
    normalize_data_refs,
    unit_dimension,
    validate_data_refs,
)
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest


def _view(tmp_path: Path, evidence_id: str, evidence_type: str, payload: dict) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / f"{evidence_id}.json").write_text(
        json.dumps({"raw_payload": payload}, ensure_ascii=False), encoding="utf-8"
    )
    manifest = EvidenceManifest(
        run_id="v040-v042",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id=evidence_id,
                evidence_type=evidence_type,
                provider="test",
                method="test",
                summary="fixture",
                raw_ref=f"raw/{evidence_id}.json",
                fetched_at="2026-12-21T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _validate(tmp_path: Path, refs: list[dict], payload: dict, evidence_type: str) -> dict:
    view = _view(tmp_path, "ev-0001", evidence_type, payload)
    return validate_data_refs(normalize_data_refs(refs), view)


def _ref(ref_id: str, value: float, unit: str, quote: str, **extra) -> dict:
    ref = {
        "ref_id": ref_id,
        "metric": "counted facts",
        "value": value,
        "unit": unit,
        "period": "2026-12-21",
        "basis": "reported",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
        "source_path": "",
        "formula": "",
        "inputs": [],
        "note": "",
    }
    ref.update(extra)
    return ref


# --- V-040: count 单位 + 数组长度计数 -----------------------------------------

@pytest.mark.parametrize(
    "unit",
    ["transactions", "transaction", "笔数", "笔交易", "honor(s)", "honors", "honor", "项", "项荣誉"],
)
def test_v040_v042_count_units_supported(unit):
    assert _unit_supported(unit) is True
    assert unit_dimension(unit) == "count"


def _insider_payload(count: int) -> dict:
    return {"insider_transactions": [{"insider": "a-shareholder"} for _ in range(count)]}


def test_v040_ref059_array_length_count_is_partial(tmp_path):
    payload = _insider_payload(70)
    ref = _ref(
        "ref-059", 70.0, "transactions", "records: 70",
        metric="insider_transaction_count", basis="consolidated",
    )
    result = _validate(tmp_path, [ref], payload, "fundamentals_raw")
    assert result["rejected"] == []
    assert "ref-059" in result["partial"]
    assert any("数组长度" in warning for warning in result["warnings"])


def test_v040_wrong_array_length_count_is_rejected(tmp_path):
    payload = _insider_payload(70)
    ref = _ref(
        "ref-059-wrong", 71.0, "transactions", "records: 70",
        metric="insider_transaction_count", basis="consolidated",
    )
    result = _validate(tmp_path, [ref], payload, "fundamentals_raw")
    assert any(item["ref_id"] == "ref-059-wrong" for item in result["rejected"])


def test_v040_array_length_via_source_path_is_partial(tmp_path):
    payload = _insider_payload(70)
    ref = _ref(
        "ref-059-sp", 70.0, "transactions", "",
        metric="insider_transaction_count",
        source_path="insider_transactions",
    )
    result = _validate(tmp_path, [ref], payload, "fundamentals_raw")
    assert result["rejected"] == []
    assert "ref-059-sp" in result["partial"]
    assert any("数组长度" in warning for warning in result["warnings"])


def test_v040_source_path_array_wrong_length_is_rejected(tmp_path):
    payload = _insider_payload(70)
    ref = _ref(
        "ref-059-sp-wrong", 69.0, "transactions", "",
        metric="insider_transaction_count",
        source_path="insider_transactions",
    )
    result = _validate(tmp_path, [ref], payload, "fundamentals_raw")
    assert any(item["ref_id"] == "ref-059-sp-wrong" for item in result["rejected"])


def test_v040_count_without_anchor_is_rejected(tmp_path):
    """没有 quote 数字锚点也没有 source_path 时，任意 count 值不得放行。"""
    payload = _insider_payload(70)
    ref = _ref("count-no-anchor", 999.0, "transactions", "records: 70",
               metric="insider_transaction_count")
    result = _validate(tmp_path, [ref], payload, "fundamentals_raw")
    assert any(item["ref_id"] == "count-no-anchor" for item in result["rejected"])


def test_v040_unknown_count_unit_not_rescued_by_array_length(tmp_path):
    """未知单位即使数组长度吻合也不得放行（不把任意单位当合法计数）。"""
    payload = _insider_payload(70)
    ref = _ref("unknown-count-unit", 70.0, "gizmos", "records: 70",
               metric="insider_transaction_count")
    result = _validate(tmp_path, [ref], payload, "fundamentals_raw")
    assert any(
        item["ref_id"] == "unknown-count-unit"
        and item["failure_kind"] == "value_not_found"
        for item in result["rejected"]
    )


# --- V-041: area 维度 ---------------------------------------------------------

@pytest.mark.parametrize(
    "unit", ["平方米", "万平方米", "亿平方米", "平方公里", "平方英尺", "万平方英尺"]
)
def test_v041_area_units_supported(unit):
    assert _unit_supported(unit) is True
    assert unit_dimension(unit) == "area"


def _capacity_payload() -> dict:
    return {
        "articles": [
            {
                "title": "佛塑科技扩产",
                "summary": "9月，佛塑科技抛出韶关、武安合计80亿平方米的扩产计划。",
            }
        ]
    }


def test_v041_d002_yi_square_meter_is_partial(tmp_path):
    ref = _ref(
        "D002", 80.0, "亿平方米", "",
        metric="Separator capacity expansion plan", basis="company",
    )
    result = _validate(tmp_path, [ref], _capacity_payload(), "news_raw")
    assert result["rejected"] == []
    assert "D002" in result["partial"] + result["verified"]


def test_v041_d002_with_verbatim_quote_is_verified(tmp_path):
    ref = _ref(
        "D002-quote", 80.0, "亿平方米", "合计80亿平方米的扩产计划",
        metric="Separator capacity expansion plan", basis="company",
    )
    result = _validate(tmp_path, [ref], _capacity_payload(), "news_raw")
    assert result["rejected"] == []
    assert "D002-quote" in result["verified"]


def test_v041_unknown_area_unit_matches_literally(tmp_path):
    # Unknown units are no longer rejected by a global registry gate on the
    # direct path; a literal adjacent number+unit token is accepted.
    ref = _ref(
        "bad-area", 80.0, "万平方米数", "80万平方米数", metric="建筑面积"
    )
    result = _validate(
        tmp_path, [ref], {"articles": [{"summary": "合计80万平方米数"}]}, "news_raw"
    )
    assert result["rejected"] == []
    assert "bad-area" in result["verified"] + result["partial"]


def test_v041_area_multipliers():
    from tradingagents.evidence.data_refs import amount_unit_multiplier

    assert amount_unit_multiplier("平方米") == 1.0
    assert amount_unit_multiplier("万平方米") == 10000.0
    assert amount_unit_multiplier("亿平方米") == 1e8
    assert amount_unit_multiplier("平方公里") == 1e6


# --- V-042: count 维度中文数词计数 ---------------------------------------------

HONOR_SUMMARY = (
    "全资子公司金力新能源在锂电池行业连获两项荣誉：2026高工金球奖“年度产品”奖项、"
    "“中国电池新能源行业2026年度优秀供应商”称号。"
)


def _honor_payload() -> dict:
    return {
        "articles": [
            {"title": "子公司荣誉", "summary": HONOR_SUMMARY + " 子公司获得行业荣誉。"}
        ]
    }


def test_v042_chinese_numeral_count_is_partial(tmp_path):
    ref = _ref(
        "subsidiary_industry_honors", 2.0, "honor(s)", HONOR_SUMMARY,
        metric="Industry honors reported for subsidiary",
        basis="article explicitly states two industry honors and lists them",
    )
    result = _validate(tmp_path, [ref], _honor_payload(), "sentiment_raw")
    assert result["rejected"] == []
    assert "subsidiary_industry_honors" in result["partial"]
    assert any("中文数词" in warning for warning in result["warnings"])


def test_v042_wrong_chinese_numeral_count_is_rejected(tmp_path):
    ref = _ref("honors-wrong", 3.0, "honor(s)", HONOR_SUMMARY,
               metric="Industry honors reported for subsidiary")
    result = _validate(tmp_path, [ref], _honor_payload(), "sentiment_raw")
    assert any(item["ref_id"] == "honors-wrong" for item in result["rejected"])


def test_v042_quote_without_count_is_rejected(tmp_path):
    ref = _ref("honors-no-count", 2.0, "honor(s)", "子公司获得行业荣誉",
               metric="Industry honors reported for subsidiary")
    result = _validate(tmp_path, [ref], _honor_payload(), "sentiment_raw")
    assert any(item["ref_id"] == "honors-no-count" for item in result["rejected"])


def test_v042_chinese_numeral_parser_unchanged():
    assert _parse_chinese_number("两") == 2
    assert _parse_chinese_number("二") == 2
    assert _parse_chinese_number("三") == 3
