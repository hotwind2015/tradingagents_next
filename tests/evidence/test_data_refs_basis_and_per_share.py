"""BUG-DRD-007 / BUG-DRD-008 回归测试：归母口径标签与派生期间/口径归一。

BUG-DRD-007：basis=attributable 应接受天然归母口径字段标签（扣非净利润、
基本/稀释每股收益、每股净资产等），同时保留真口径冲突拒绝。
BUG-DRD-008：period_key 应把季度标签与季度末日期归一为同一 token；
basis 比较区分会计口径与来源类别标签，来源类别混用不误拒，真实会计口径
冲突仍拒绝。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.evidence.data_refs import (
    _label_matches_basis,
    normalize_data_refs,
    validate_data_refs,
)
from tradingagents.evidence.derived_refs import (
    evaluate_derived_ref,
    parse_derived_spec,
    period_key,
)
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest


def _view(tmp_path: Path, payload: dict) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps({"raw_payload": payload}, ensure_ascii=False), encoding="utf-8"
    )
    manifest = EvidenceManifest(
        run_id="drd007-008",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="fundamentals_raw",
                provider="test",
                method="test",
                summary="fixture",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-28T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


# --- BUG-DRD-007: _label_matches_basis -------------------------------------

@pytest.mark.parametrize(
    "label",
    [
        "扣非净利润",
        "扣除非经常性损益后的净利润",
        "扣除非经常性损益的净利润",
        "基本每股收益",
        "稀释每股收益",
        "EPS",
        "每股净资产",
        "归属于母公司股东的每股净资产",
        "BVPS",
        "归母净利润",
    ],
)
def test_drd007_attributable_accepts_natural_attributable_labels(label):
    assert _label_matches_basis(label, label, "attributable") is True


@pytest.mark.parametrize("label", ["净利润", "营业总收入", "营业收入"])
def test_drd007_attributable_rejects_ordinary_labels(label):
    assert _label_matches_basis(label, label, "attributable") is False


@pytest.mark.parametrize(
    "label",
    ["归母净利润", "归属于母公司股东的净利润", "attributable net profit"],
)
def test_drd007_consolidated_rejects_attributable_labels(label):
    assert _label_matches_basis(label, label, "consolidated") is False


def test_drd007_source_path_attributable_labels_verified(tmp_path):
    payload = {
        "fields": [
            {"指标": "扣非净利润", "20260930": 1120878037.06},
            {"指标": "基本每股收益", "20260930": 0.6423},
            {"指标": "每股净资产", "20260930": 7.324567},
        ]
    }
    view = _view(tmp_path, payload)
    refs = [
        {
            "ref_id": "r_ded_ni_2026q3",
            "metric": "扣非净利润",
            "value": 1120878037.06,
            "unit": "元",
            "period": "2026Q3",
            "basis": "attributable",
            "evidence_ids": ["ev-0001"],
            "source_path": 'raw_payload.fields[0]["20260930"]',
        },
        {
            "ref_id": "r_eps_2026q3",
            "metric": "基本每股收益",
            "value": 0.6423,
            "unit": "元/股",
            "period": "2026Q3",
            "basis": "attributable",
            "evidence_ids": ["ev-0001"],
            "source_path": 'raw_payload.fields[1]["20260930"]',
        },
        {
            "ref_id": "r_bvps_2026q3",
            "metric": "每股净资产",
            "value": 7.324567,
            "unit": "元/股",
            "period": "2026Q3",
            "basis": "attributable",
            "evidence_ids": ["ev-0001"],
            "source_path": 'raw_payload.fields[2]["20260930"]',
        },
    ]
    result = validate_data_refs(normalize_data_refs(refs), view)
    assert result["status"] == "verified", result["rejected"]
    assert sorted(result["verified"]) == [
        "r_bvps_2026q3",
        "r_ded_ni_2026q3",
        "r_eps_2026q3",
    ]


def test_drd007_source_path_true_basis_conflicts_still_rejected(tmp_path):
    payload = {
        "fields": [
            {"指标": "净利润", "20260930": 1125794528.99},
            {"指标": "归母净利润", "20260930": 1125794528.99},
        ]
    }
    view = _view(tmp_path, payload)
    refs = [
        {
            "ref_id": "r_cons_as_attr",
            "metric": "净利润",
            "value": 1125794528.99,
            "unit": "元",
            "period": "20260930",
            "basis": "attributable",
            "evidence_ids": ["ev-0001"],
            "source_path": 'raw_payload.fields[0]["20260930"]',
        },
        {
            "ref_id": "r_attr_as_cons",
            "metric": "归母净利润",
            "value": 1125794528.99,
            "unit": "元",
            "period": "20260930",
            "basis": "consolidated",
            "evidence_ids": ["ev-0001"],
            "source_path": 'raw_payload.fields[1]["20260930"]',
        },
    ]
    result = validate_data_refs(normalize_data_refs(refs), view)
    assert result["status"] == "rejected"
    rejected_ids = {item["ref_id"] for item in result["rejected"]}
    assert rejected_ids == {"r_cons_as_attr", "r_attr_as_cons"}
    assert all(item["reason_code"] == "basis_mismatch" for item in result["rejected"])


# --- BUG-DRD-008: period_key & basis category vs accounting -----------------

@pytest.mark.parametrize(
    "quarter,date_texts",
    [
        ("2026Q1", ["2026-03-31", "20260331", "2026年3月31日", "2026/03/31"]),
        ("2026Q2", ["2026-06-30", "20260630", "2026年6月30日"]),
        ("2026Q3", ["2026-09-30", "20260930", "2026年9月30日", "2026/09/30"]),
        ("2026Q4", ["2026-12-31", "20261231", "2026年12月31日"]),
    ],
)
def test_drd008_period_key_quarter_equals_quarter_end(quarter, date_texts):
    expected = period_key(quarter)
    assert expected == quarter
    for text in date_texts:
        assert period_key(text) == expected


def test_drd008_period_key_real_mismatches_still_distinct():
    assert period_key("2026Q3") != period_key("2026Q2")
    assert period_key("2026-09-30") != period_key("2025-12-31")
    assert period_key("2026-09-28") != period_key("2026Q3")
    assert period_key("2026Q3") is not None
    assert period_key("2026年9月30日") == period_key("2026-09-30")


def _ratio_ref(output_period: str, output_basis: str = "major_holders") -> dict:
    ref = {
        "ref_id": "r_ratio",
        "metric": "持股集中度",
        "value": 25.0,
        "unit": "%",
        "period": output_period,
        "basis": output_basis,
        "formula": "r_holder / r_total * 100",
        "inputs": ["r_holder", "r_total"],
    }
    return ref


def _resolved(period: str, basis: str, value: float = 25.0) -> dict:
    return {
        "value": value,
        "unit": "股",
        "period": period,
        "basis": basis,
        "status": "verified",
        "approximate": False,
    }


def test_drd008_quarter_and_date_equivalent_across_source_categories():
    ref = _ratio_ref("2026-09-30", "major_holders")
    spec = parse_derived_spec(ref)
    resolved = {
        "r_holder": _resolved("2026-09-30", "major_holders"),
        "r_total": _resolved("2026Q3", "share_capital", value=100.0),
    }
    result = evaluate_derived_ref(ref, spec, resolved)
    assert result["ok"] is True, result
    assert result["status"] == "verified"


def test_drd008_chinese_date_equivalent_to_compact_date():
    ref = _ratio_ref("2026年9月30日", "major_holders")
    spec = parse_derived_spec(ref)
    resolved = {
        "r_holder": _resolved("2026-09-30", "major_holders"),
        "r_total": _resolved("20260930", "share_capital", value=100.0),
    }
    result = evaluate_derived_ref(ref, spec, resolved)
    assert result["ok"] is True, result


def test_drd008_real_period_mismatch_rejected():
    ref = _ratio_ref("2026Q2", "major_holders")
    spec = parse_derived_spec(ref)
    resolved = {
        "r_holder": _resolved("2026-09-30", "major_holders"),
        "r_total": _resolved("2026Q3", "share_capital", value=100.0),
    }
    result = evaluate_derived_ref(ref, spec, resolved)
    assert result["ok"] is False
    assert result["reason_code"] == "period_mismatch"


def test_drd008_accounting_input_conflict_still_rejected():
    # R13-012: a pure ratio may mix consolidated/attributable inputs; the
    # accounting-basis conflict still applies when Add/Sub combines them.
    ratio_ref = _ratio_ref("2026Q3", "consolidated")
    ratio_resolved = {
        "r_holder": _resolved("2026Q3", "consolidated"),
        "r_total": _resolved("2026Q3", "attributable", value=100.0),
    }
    ratio_result = evaluate_derived_ref(
        ratio_ref, parse_derived_spec(ratio_ref), ratio_resolved
    )
    assert ratio_result["ok"] is True, ratio_result

    sum_ref = {
        "ref_id": "r_sum",
        "metric": "会计口径冲突求和",
        "value": 125.0,
        "unit": "股",
        "period": "2026Q3",
        "basis": "consolidated",
        "formula": "r_holder + r_total",
        "inputs": ["r_holder", "r_total"],
    }
    result = evaluate_derived_ref(
        sum_ref, parse_derived_spec(sum_ref), ratio_resolved
    )
    assert result["ok"] is False
    assert result["reason_code"] == "basis_mismatch"
    assert result["detail"] == "input_basis_mismatch"


def test_drd008_output_accounting_conflict_still_rejected():
    ref = _ratio_ref("2026Q3", "consolidated")
    spec = parse_derived_spec(ref)
    resolved = {
        "r_holder": _resolved("2026Q3", "attributable"),
        "r_total": _resolved("2026Q3", "attributable", value=100.0),
    }
    result = evaluate_derived_ref(ref, spec, resolved)
    assert result["ok"] is False
    assert result["reason_code"] == "basis_mismatch"
    assert result["detail"] == "output_basis_mismatch"

    ref_attr = _ratio_ref("2026Q3", "attributable")
    result2 = evaluate_derived_ref(
        ref_attr,
        parse_derived_spec(ref_attr),
        {
            "r_holder": _resolved("2026Q3", "consolidated"),
            "r_total": _resolved("2026Q3", "consolidated", value=100.0),
        },
    )
    assert result2["ok"] is False
    assert result2["detail"] == "output_basis_mismatch"


def test_drd008_source_category_output_accepted_with_accounting_inputs():
    ref = _ratio_ref("2026Q3", "major_holders")
    spec = parse_derived_spec(ref)
    resolved = {
        "r_holder": _resolved("2026Q3", "consolidated"),
        "r_total": _resolved("2026Q3", "consolidated", value=100.0),
    }
    result = evaluate_derived_ref(ref, spec, resolved)
    assert result["ok"] is True, result


def test_drd008_validate_data_refs_integration_top3_concentration(tmp_path):
    payload = {
        "fields": [
            {"指标": "实收资本(或股本)", "20260930": 1000.0},
            {"指标": "持股数量", "20260930": 250.0},
        ]
    }
    view = _view(tmp_path, payload)
    refs = [
        {
            "ref_id": "r_total_shares",
            "metric": "总股本",
            "value": 1000.0,
            "unit": "股",
            "period": "2026Q3",
            "basis": "share_capital",
            "evidence_ids": ["ev-0001"],
            "source_path": 'raw_payload.fields[0]["20260930"]',
        },
        {
            "ref_id": "r_holder1_shares",
            "metric": "第一大股东持股数量",
            "value": 250.0,
            "unit": "股",
            "period": "2026-09-30",
            "basis": "major_holders",
            "evidence_ids": ["ev-0001"],
            "source_path": 'raw_payload.fields[1]["20260930"]',
        },
        {
            "ref_id": "r_top3_concentration",
            "metric": "前三大股东集中度",
            "value": 25.0,
            "unit": "%",
            "period": "2026-09-30",
            "basis": "major_holders",
            "evidence_ids": ["ev-0001"],
            "formula": "r_holder1_shares / r_total_shares * 100",
            "inputs": ["r_holder1_shares", "r_total_shares"],
        },
    ]
    result = validate_data_refs(normalize_data_refs(refs), view)
    assert result["status"] == "verified", result["rejected"]
    assert sorted(result["verified"]) == [
        "r_holder1_shares",
        "r_top3_concentration",
        "r_total_shares",
    ]
