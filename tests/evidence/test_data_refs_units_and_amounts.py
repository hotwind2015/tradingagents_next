"""V-036 / V-037 / V-038 发版前修复回归测试。

覆盖：同句多金额下的裸金额不再被硬拒绝（V-036）、quantity 单位白名单补齐
（V-037）、中文复合大数「万亿」解析与阈值换算（V-038）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.evidence.data_refs import (
    _iter_numbers_with_units,
    _parse_chinese_number,
    _threshold_claims,
    _unit_supported,
    _value_in_text_any_sign,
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
        run_id="v036-v038",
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


def _fundamentals_payload(quote: str) -> dict:
    # 去掉引号，避免 JSON 序列化引入反斜杠影响 _normalize_quote 的逐字匹配。
    return {"snapshot": quote.replace('"', "")}


# --- V-036: 同句多金额 + 裸金额 -----------------------------------------------

V036_CASES = [
    (
        "R104",
        41.1145,
        '"变动数量": "增持2675.04万", "交易均价": "41.1145"',
    ),
    (
        "R106",
        37.07,
        '"变动数量": "增持1347.58万", "交易均价: 37.0700"',
    ),
    (
        "R108",
        42.09,
        '"变动数量": "增持950.14万", "交易均价: 42.0900"',
    ),
]


@pytest.mark.parametrize("ref_id,value,quote", V036_CASES)
def test_v036_bare_amount_in_multi_amount_quote_verified(tmp_path, ref_id, value, quote):
    ref = {
        "ref_id": ref_id,
        "metric": "信托计划增持交易均价",
        "value": value,
        "unit": "元",
        "period": "2026年11月",
        "basis": "consolidated",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
    }
    result = _validate(tmp_path, [ref], _fundamentals_payload(quote), "fundamentals_raw")
    assert result["rejected"] == []
    assert ref_id in result["verified"] + result["partial"]


def test_v036_guard_still_rejects_value_not_in_quote(tmp_path):
    quote = '"变动数量": "增持2675.04万", "交易均价": "41.1145"'
    assert _value_in_text_any_sign(41.1145, "元", quote) is True
    assert _value_in_text_any_sign(99.99, "元", quote) is False
    ref = {
        "ref_id": "v036-wrong",
        "metric": "信托计划增持交易均价",
        "value": 99.99,
        "unit": "元",
        "period": "2026年11月",
        "basis": "consolidated",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
    }
    result = _validate(tmp_path, [ref], _fundamentals_payload(quote), "fundamentals_raw")
    assert any(
        item["ref_id"] == "v036-wrong" and item["failure_kind"] == "value_not_found"
        for item in result["rejected"]
    )


# --- V-037: quantity 单位白名单 -----------------------------------------------

@pytest.mark.parametrize("unit", ["台", "万台", "千台", "亿台", "部", "万部"])
def test_v037_quantity_units_supported(unit):
    assert _unit_supported(unit) is True
    assert unit_dimension(unit) == "quantity"


def test_v037_d33_shipment_verified(tmp_path):
    quote = "2026年第三季度，全球智能眼镜出货408.5万台，同比下滑7.9%"
    payload = {
        "articles": [
            {
                "title": "IDC：第三季度全球智能眼镜出货408.5万台 同比下滑7.9%",
                "summary": quote,
            }
        ]
    }
    ref = {
        "ref_id": "d33",
        "metric": "全球智能眼镜季度出货量",
        "value": 408.5,
        "unit": "万台",
        "period": "2026年第三季度",
        "basis": "sector",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
    }
    result = _validate(tmp_path, [ref], payload, "news_raw")
    assert result["rejected"] == []
    assert "d33" in result["verified"] + result["partial"]


def test_v037_unknown_unit_matches_literal_quote(tmp_path):
    # 配置层面：未知单位仍不被识别，也不做跨单位换算。
    assert _unit_supported("个奇怪单位") is False
    assert unit_dimension("个奇怪单位") == ""
    # 直接引用路径不再用全局单位注册表拦截：数值+单位与 quote 字面一致即接受。
    quote = "出货408.5万奇怪单位"
    ref = {
        "ref_id": "bad-unit",
        "metric": "出货量",
        "value": 408.5,
        "unit": "万奇怪单位",
        "period": "2026年第三季度",
        "basis": "sector",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
    }
    result = _validate(tmp_path, [ref], {"articles": [{"summary": quote}]}, "news_raw")
    assert result["rejected"] == []
    assert "bad-unit" in result["verified"] + result["partial"]


# --- V-038: 中文复合大数「万亿」 ----------------------------------------------

def test_v038_trillion_number_parsing():
    assert _parse_chinese_number("一万亿") == 1e12
    assert _parse_chinese_number("十万亿") == 1e13
    assert _parse_chinese_number("两万亿") == 2e12
    assert (1.0, 1e12) in list(_iter_numbers_with_units("1万亿"))
    assert (1.4, 1e12) in list(_iter_numbers_with_units("约1.4万亿"))


def test_v038_threshold_conversion_to_yi():
    claims = _threshold_claims(
        {"quote": "预计全天成交金额约1.4万亿", "unit": "亿元"}
    )
    assert claims
    assert claims[0]["quote_unit"] == "万亿"
    assert claims[0]["bound"] == pytest.approx(14000.0)

    # 纯中文数目字路径：一万亿 = 1e12 元 = 10000 亿元，不得拆成「万 + 亿」。
    cn_claims = _threshold_claims({"quote": "成交额超一万亿", "unit": "亿元"})
    assert cn_claims
    assert cn_claims[0]["bound"] == pytest.approx(10000.0)


def test_v038_r36_r37_verified(tmp_path):
    quote36 = "沪深两市成交额突破1万亿 较上一日此时放量超600亿"
    quote37 = "预计全天成交金额约1.4万亿"
    payload = {"articles": [{"title": quote36, "summary": quote37}]}
    refs = [
        {
            "ref_id": "r36",
            "metric": "沪深两市成交额（突破）",
            "value": 10000.0,
            "unit": "亿元",
            "period": "2026-12-21",
            "basis": "sector",
            "evidence_ids": ["ev-0001"],
            "quote": "沪深两市成交额突破1万亿",
        },
        {
            "ref_id": "r37",
            "metric": "预计全天成交金额",
            "value": 14000.0,
            "unit": "亿元",
            "period": "2026-12-21",
            "basis": "sector",
            "evidence_ids": ["ev-0001"],
            "quote": quote37,
        },
    ]
    result = _validate(tmp_path, refs, payload, "news_raw")
    assert result["rejected"] == []
    assert "r36" in result["verified"] + result["partial"]
    assert "r37" in result["verified"] + result["partial"]


def test_v038_existing_scales_not_regressed():
    assert (600.0, 1e8) in list(_iter_numbers_with_units("600亿"))
    assert (1.4, 1e4) in list(_iter_numbers_with_units("1.4万"))
    assert _parse_chinese_number("六百亿") == 6e10
