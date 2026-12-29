"""发版前必修修复回归测试：V-023 / V-024a / V-024b（data_refs 校验启发式）。

覆盖合法映射/日期 quote 不再被误判为派生计算，以及同句多金额时
无单位后缀金额（US$2.21）不再被大额缩放金额吞掉。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.evidence.data_refs import (
    _quote_amounts_for_dimension,
    _quote_has_calculation,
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
        run_id="prerelease-fixes",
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
                fetched_at="2026-12-20T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _validate(tmp_path: Path, refs: list[dict], payload: dict, evidence_type: str) -> dict:
    view = _view(tmp_path, "ev-0001", evidence_type, payload)
    return validate_data_refs(normalize_data_refs(refs), view)


# --- V-023 / V-024a: _quote_has_calculation 不再误判合法引用 -----------------

@pytest.mark.parametrize(
    "quote",
    [
        "holder_name=崔颖琦, hold_shares=77112000.0, 截至日期=2026-09-30",
        "公告日期=2025-12-24, 变动股东=谭炳文, 变动数量=减持247.48万",
        '"2026-11-30": 0.7074320403802731 (... peak reading 0.7093 on 2026-12-01 = 0.7092306374593452)',
        '"2026-12-01": 0.7092306374593452',
        "2026年三季度已披露前十大机构持股比例合计下跌1.03个百分点",
        "2026-11-30T09:30:00Z close = 51.19",
    ],
)
def test_quote_has_calculation_ignores_dates_and_mappings(quote):
    assert _quote_has_calculation({"quote": quote}) is False


@pytest.mark.parametrize(
    "quote",
    [
        "7/(7+3)*100 = 70",
        "sum = 1 + 2 + 3",
        "a=1, b=2, c=3, total=6",
        "19.52+8.01+6.94+6.57+3.35 = 44.39%",
    ],
)
def test_quote_has_calculation_still_detects_real_calculation(quote):
    assert _quote_has_calculation({"quote": quote}) is True


def test_v023_holder_mapping_quote_verified(tmp_path):
    payload = {
        "holders": [
            {"holder_name": "崔颖琦", "hold_shares": 77112000.0, "截至日期": "2026-09-30"}
        ]
    }
    ref = {
        "ref_id": "r-holder",
        "metric": "hold_shares",
        "value": 77112000.0,
        "unit": "shares",
        "period": "2026-09-30",
        "basis": "holder",
        "evidence_ids": ["ev-0001"],
        "quote": "holder_name=崔颖琦, hold_shares=77112000.0, 截至日期=2026-09-30",
    }
    result = _validate(tmp_path, [ref], payload, "fundamentals_raw")
    assert result["rejected"] == []
    assert "r-holder" in result["verified"] + result["partial"]


def test_v024a_r49_mapping_quote_verified(tmp_path):
    payload = {"values": {"2026-12-01": 0.7092306374593452}}
    ref = {
        "ref_id": "R49",
        "metric": "mfi",
        "value": 0.7092,
        "unit": "倍",
        "period": "2026-12-01",
        "basis": "indicator",
        "evidence_ids": ["ev-0001"],
        "quote": '"2026-12-01": 0.7092306374593452',
    }
    result = _validate(tmp_path, [ref], payload, "market_indicators")
    assert result["rejected"] == []
    assert "R49" in result["verified"]


# --- V-024b: 同句多金额 + 无单位后缀金额 -------------------------------------

def test_quote_amounts_keeps_bare_currency_amount():
    quote = "Q2FY27 revenue was US$3,287.3 million and earnings per share of US$2.21"
    amounts = _quote_amounts_for_dimension(quote, "amount")
    assert 3287300000.0 in amounts
    assert 2.21 in amounts


@pytest.mark.parametrize("quote", ["earnings per share of US$2.21", "earnings per share of USD 2.21", "EPS $2.21"])
def test_quote_amounts_handles_currency_prefix_variants(quote):
    assert 2.21 in _quote_amounts_for_dimension(quote, "amount")


def test_quote_amounts_does_not_treat_other_dimensions_as_amount():
    assert _quote_amounts_for_dimension("growth 7/3 = 2.33", "amount") == []


def _eps_payload() -> dict:
    return {
        "articles": [
            {
                "title": "Q2FY27 results",
                "summary": (
                    "Q2FY27 revenue was US$3,287.3 million and earnings per share of US$2.21"
                ),
            }
        ]
    }


def test_v024b_correct_eps_value_verified(tmp_path):
    ref = {
        "ref_id": "dr-eps",
        "metric": "earnings per share",
        "value": 2.21,
        "unit": "USD",
        "period": "Q2FY27",
        "basis": "reported",
        "evidence_ids": ["ev-0001"],
        "quote": "earnings per share of US$2.21",
    }
    result = _validate(tmp_path, [ref], _eps_payload(), "news_raw")
    assert result["rejected"] == []
    assert "dr-eps" in result["verified"]


def test_v024b_wrong_eps_value_still_rejected(tmp_path):
    ref = {
        "ref_id": "dr-eps-wrong",
        "metric": "earnings per share",
        "value": 3.21,
        "unit": "USD",
        "period": "Q2FY27",
        "basis": "reported",
        "evidence_ids": ["ev-0001"],
        "quote": "earnings per share of US$2.21",
    }
    result = _validate(tmp_path, [ref], _eps_payload(), "news_raw")
    assert any(r["ref_id"] == "dr-eps-wrong" for r in result["rejected"])


def test_unit_normalization_usd_amount():
    assert unit_dimension("USD") == "amount"
    assert unit_dimension("usd") == "amount"


# --- V-032: 情景假设 data_ref 不再按事实值拒绝 --------------------------------

def _v032_payload() -> dict:
    """ev-0002 等价 fixture：含 55 与 2026H1/2025Q4 数值，但不含情景值 3.67B。"""
    return {
        "values": {
            "营业总收入_2026H1": 3727098667.0,
            "营业总收入_2025Q4": 3597198539.0,
            "期间费用率": 55.0,
        },
        "summary": "2026H1 营业总收入 3,727,098,667 元；期间费用率 55%",
    }


def _v032_scenario_refs() -> list[dict]:
    """V-032 run 的三条 basis=scenario_assumption 引用（ref_id 与结构一致）。"""
    return [
        {
            "ref_id": "scenario_q4_rev",
            "metric": "情景假设：2026Q4单季营业总收入",
            "value": 3670000000.0,
            "unit": "元",
            "period": "2026Q4",
            "basis": "scenario_assumption",
            "evidence_ids": ["ev-0001"],
            "quote": "",
            "source_path": "",
            "formula": "",
            "inputs": [],
            "note": "熊方情景假设，非证据事实；参考2025Q4单季3,597,198,539元",
        },
        {
            "ref_id": "scenario_q4_exp_ratio",
            "metric": "情景假设：2026Q4单季期间费用率",
            "value": 55.0,
            "unit": "%",
            "period": "2026Q4",
            "basis": "scenario_assumption",
            "evidence_ids": ["ev-0001"],
            "quote": "",
            "source_path": "",
            "formula": "",
            "inputs": [],
            "note": "熊方情景假设，非证据事实",
        },
        {
            "ref_id": "exp_ratio_fy2026_scenario",
            "metric": "情景假设：2026全年期间费用率",
            "value": 65.64,
            "unit": "%",
            "period": "2026FY",
            "basis": "scenario_assumption",
            "evidence_ids": ["ev-0001"],
            "quote": "",
            "source_path": "",
            "formula": "(4168819161+0.55*3670000000)/(5755551727+3670000000)*100",
            "inputs": [
                "exp_sum_2026q3",
                "rev_2026q3",
                "scenario_q4_rev",
                "scenario_q4_exp_ratio",
            ],
            "note": "",
        },
    ]


def test_v032_all_scenario_refs_are_partial_with_warning(tmp_path):
    result = _validate(tmp_path, _v032_scenario_refs(), _v032_payload(), "financials_raw")

    assert result["status"] == "partial"
    assert result["rejected"] == []
    assert result["verified"] == []
    assert set(result["partial"]) == {
        "scenario_q4_rev",
        "scenario_q4_exp_ratio",
        "exp_ratio_fy2026_scenario",
    }
    # 三条处理一致：即使 55 碰巧在证据文本里、即使带 formula，也走同一分支。
    assert len(result["scenario_claims"]) == 3
    for ref_id in (
        "scenario_q4_rev",
        "scenario_q4_exp_ratio",
        "exp_ratio_fy2026_scenario",
    ):
        assert any(ref_id in warning for warning in result["warnings"])


@pytest.mark.parametrize(
    "basis",
    [
        "scenario_assumption",
        "Scenario-Assumption",
        "SCENARIO ASSUMPTION",
        "scenario",
        "hypothetical",
        "assumption",
        "情景假设",
        "假设",
    ],
)
def test_v032_scenario_basis_variants_are_partial(tmp_path, basis):
    ref = {
        "ref_id": "dr-scenario",
        "metric": "情景假设营收",
        "value": 3670000000.0,
        "unit": "元",
        "period": "2026Q4",
        "basis": basis,
        "evidence_ids": ["ev-0001"],
        "quote": "",
    }
    result = _validate(tmp_path, [ref], _v032_payload(), "financials_raw")
    assert result["rejected"] == []
    assert result["partial"] == ["dr-scenario"]


def test_v032_note_disclaimer_also_treated_as_scenario(tmp_path):
    ref = {
        "ref_id": "dr-scenario-note",
        "metric": "熊方假设营收",
        "value": 3670000000.0,
        "unit": "元",
        "period": "2026Q4",
        "basis": "reported",
        "evidence_ids": ["ev-0001"],
        "quote": "",
        "note": "熊方情景假设，非证据事实",
    }
    result = _validate(tmp_path, [ref], _v032_payload(), "financials_raw")
    assert result["rejected"] == []
    assert result["partial"] == ["dr-scenario-note"]


def test_v032_downstream_allowed_restored(tmp_path):
    from types import SimpleNamespace

    from tradingagents.evidence.data_refs import validate_output_data_refs

    view = _view(tmp_path, "ev-0001", "financials_raw", _v032_payload())
    output = SimpleNamespace(
        fields={"data_refs": _v032_scenario_refs()},
        narrative="",
        role_id="research_manager",
    )
    validation = validate_output_data_refs(
        output, view, "research_manager", log=False
    )
    assert validation["status"] == "partial"
    assert validation["rejected"] == []
    assert validation["downstream_allowed"] is True


# --- V-032 反例：事实类校验语义不变 -------------------------------------------

def test_v032_fact_ref_value_not_found_still_rejected(tmp_path):
    ref = {
        "ref_id": "dr-fact-missing",
        "metric": "营业总收入",
        "value": 999999999.0,
        "unit": "元",
        "period": "2026Q4",
        "basis": "reported",
        "evidence_ids": ["ev-0001"],
        "quote": "",
    }
    result = _validate(tmp_path, [ref], _v032_payload(), "financials_raw")
    assert any(
        item["ref_id"] == "dr-fact-missing"
        and item["failure_kind"] == "value_not_found"
        for item in result["rejected"]
    )


def test_v032_unknown_evidence_rejected_even_with_scenario_basis(tmp_path):
    ref = {
        "ref_id": "dr-scenario-bad-ev",
        "metric": "情景假设营收",
        "value": 3670000000.0,
        "unit": "元",
        "period": "2026Q4",
        "basis": "scenario_assumption",
        "evidence_ids": ["ev-9999"],
        "quote": "",
    }
    result = _validate(tmp_path, [ref], _v032_payload(), "financials_raw")
    assert any(
        item["ref_id"] == "dr-scenario-bad-ev"
        and item["failure_kind"] == "unknown_evidence"
        for item in result["rejected"]
    )


def test_v032_real_derived_calc_without_formula_still_rejected(tmp_path):
    ref = {
        "ref_id": "dr-derived-no-formula",
        "metric": "费用率合计",
        "value": 70.0,
        "unit": "%",
        "period": "2026Q4",
        "basis": "derived",
        "evidence_ids": ["ev-0001"],
        "quote": "7/(7+3)*100 = 70",
        "formula": "",
    }
    result = _validate(tmp_path, [ref], _v032_payload(), "financials_raw")
    assert any(
        item["ref_id"] == "dr-derived-no-formula"
        and item["failure_kind"] == "derived_unverified"
        for item in result["rejected"]
    )
