"""Round 13 第二批程序修复回归：派生公式维度零常量与跨口径比率。

覆盖 BUG-R13-011（Add/Sub 字面量 0 维度中性、级联回归）与 BUG-R13-012
（纯比率允许 attributable/consolidated 混用、Add/Sub 混用仍拒）。每个用例
都同时覆盖正例与「该拒的仍拒」反例。
"""

from __future__ import annotations

import pytest

from tradingagents.evidence.derived_refs import (
    evaluate_derived_ref,
    parse_derived_spec,
)


def _resolved(value: float, unit: str, period: str, basis: str) -> dict:
    return {
        "value": value,
        "unit": unit,
        "period": period,
        "basis": basis,
        "status": "verified",
        "approximate": False,
    }


def _evaluate(ref: dict, resolved_inputs: dict) -> dict:
    spec = parse_derived_spec(ref)
    assert spec["ok"] is True, spec
    return evaluate_derived_ref(ref, spec, resolved_inputs)


# ---------------------------------------------------------------------------
# BUG-R13-011: Add/Sub 字面量 0 视为维度中性
# ---------------------------------------------------------------------------


def test_literal_zero_is_dimension_neutral_in_add_sub():
    """`0 - amount` / `amount - 0` 采用金额维度（正例）。"""
    c06 = _resolved(-379000000.0, "USD", "2026Q3", "consolidated")
    c01 = _resolved(4928000000.0, "USD", "2026Q3", "consolidated")
    base = {
        "ref_id": "D18",
        "metric": "Capex as share of operating cash flow",
        "value": 7.69,
        "unit": "%",
        "period": "2026Q3",
        "basis": "consolidated",
        "evidence_ids": ["ev-0002"],
        "formula": "(0 - C06) / C01 * 100",
        "inputs": ["C06", "C01"],
    }
    result = _evaluate(base, {"C06": c06, "C01": c01})
    assert result["ok"] is True, result
    assert result["status"] == "verified"

    ref = dict(base)
    ref.update(formula="0 - C06", value=379000000.0, unit="USD", inputs=["C06"])
    result = _evaluate(ref, {"C06": c06})
    assert result["ok"] is True, result
    assert result["computed"] == pytest.approx(379000000.0)

    ref.update(formula="C06 - 0", value=-379000000.0)
    result = _evaluate(ref, {"C06": c06})
    assert result["ok"] is True, result

    ref.update(formula="0 + C06", value=-379000000.0)
    result = _evaluate(ref, {"C06": c06})
    assert result["ok"] is True, result


def test_nonzero_dimensionless_constant_still_rejected():
    """非零无量纲常量与金额相加减仍拒（反例）。"""
    c06 = _resolved(-379000000.0, "USD", "2026Q3", "consolidated")
    c01 = _resolved(4928000000.0, "USD", "2026Q3", "consolidated")
    for formula, value, inputs in (
        ("5 - C06", 379000005.0, ["C06"]),
        ("1 + C01", 4928000001.0, ["C01"]),
    ):
        ref = {
            "ref_id": "bad",
            "metric": "x",
            "value": value,
            "unit": "USD",
            "period": "2026Q3",
            "basis": "consolidated",
            "evidence_ids": ["ev-0002"],
            "formula": formula,
            "inputs": inputs,
        }
        result = _evaluate(ref, {"C06": c06, "C01": c01})
        assert result["ok"] is False, result
        assert result["reason_code"] == "dimension_mismatch"
        assert result["detail"] == "add_sub"


def test_zero_literal_chain_cascade_regression():
    """D20 修复后 D21（D20 / P19 * 100）不再级联 input_missing（级联回归）。"""
    d20 = _resolved(1945000000.0, "USD", "2025Q4-2026Q3", "consolidated")
    p19 = _resolved(16227000320.0, "USD", "TTM", "consolidated")
    ref = {
        "ref_id": "D21",
        "metric": "Capex / OCF",
        "value": 11.99,
        "unit": "%",
        "period": "2025Q4-2026Q3",
        "basis": "consolidated",
        "evidence_ids": ["ev-0002", "ev-0004"],
        "formula": "D20 / P19 * 100",
        "inputs": ["D20", "P19"],
    }
    result = _evaluate(ref, {"D20": d20, "P19": p19})
    assert result["ok"] is True, result
    assert result["status"] == "verified"

    # 级联输入真的缺失时仍报 input_missing（反例）
    result_missing = _evaluate(ref, {"P19": p19})
    assert result_missing["ok"] is False, result_missing
    assert result_missing["reason_code"] == "input_missing"


# ---------------------------------------------------------------------------
# BUG-R13-012: 纯比率允许 attributable/consolidated 混用
# ---------------------------------------------------------------------------


def test_cross_basis_ratio_is_allowed():
    """净利率（归母净利 / 合并营收）与 FCF 转化率（合并 FCF / 归母净利）通过。"""
    i11 = _resolved(4009000000.0, "USD", "2026Q3", "attributable")
    i01 = _resolved(13380000000.0, "USD", "2026Q3", "consolidated")
    for basis in ("attributable", "consolidated"):
        ref = {
            "ref_id": "D06",
            "metric": "Net margin",
            "value": 29.96,
            "unit": "%",
            "period": "2026Q3",
            "basis": basis,
            "evidence_ids": ["ev-0003"],
            "formula": "I11 / I01 * 100",
            "inputs": ["I11", "I01"],
        }
        result = _evaluate(ref, {"I11": i11, "I01": i01})
        assert result["ok"] is True, result
        assert result["status"] == "verified"

    d19 = _resolved(14282000000.0, "USD", "2025Q4-2026Q3", "consolidated")
    p18 = _resolved(14629000192.0, "USD", "TTM", "attributable")
    ref = {
        "ref_id": "D26",
        "metric": "Free cash flow conversion of attributable net income",
        "value": 97.63,
        "unit": "%",
        "period": "2025Q4-2026Q3",
        "basis": "consolidated",
        "evidence_ids": ["ev-0002", "ev-0004"],
        "formula": "D19 / P18 * 100",
        "inputs": ["D19", "P18"],
    }
    result = _evaluate(ref, {"D19": d19, "P18": p18})
    assert result["ok"] is True, result
    assert result["status"] == "verified"


def test_add_sub_mixing_accounting_bases_still_rejected():
    """归母净利 + 合并营收 / 合并营收 - 归母净利 仍拒（反例）。"""
    i11 = _resolved(4009000000.0, "USD", "2026Q3", "attributable")
    i01 = _resolved(13380000000.0, "USD", "2026Q3", "consolidated")
    for formula, value in (
        ("I11 + I01", 17389000000.0),
        ("I01 - I11", 9290000000.0),
    ):
        ref = {
            "ref_id": "bad",
            "metric": "x",
            "value": value,
            "unit": "USD",
            "period": "2026Q3",
            "basis": "consolidated",
            "evidence_ids": ["ev-0003"],
            "formula": formula,
            "inputs": ["I11", "I01"],
        }
        result = _evaluate(ref, {"I11": i11, "I01": i01})
        assert result["ok"] is False, result
        assert result["reason_code"] == "basis_mismatch"
        assert result["detail"] == "input_basis_mismatch"


def test_same_basis_add_sub_within_ratio_is_allowed():
    """同口径输入相加后再做跨口径比率不冲突（正例）。"""
    a1 = _resolved(100.0, "USD", "2026Q3", "consolidated")
    a2 = _resolved(50.0, "USD", "2026Q3", "consolidated")
    b1 = _resolved(300.0, "USD", "2026Q3", "attributable")
    ref = {
        "ref_id": "r1",
        "metric": "ratio",
        "value": 50.0,
        "unit": "%",
        "period": "2026Q3",
        "basis": "consolidated",
        "evidence_ids": ["ev-0001"],
        "formula": "(A1 + A2) / B1 * 100",
        "inputs": ["A1", "A2", "B1"],
    }
    result = _evaluate(ref, {"A1": a1, "A2": a2, "B1": b1})
    assert result["ok"] is True, result
    assert result["status"] == "verified"


def test_same_basis_ratio_unchanged_and_wrong_value_rejected():
    """同口径比率行为不变（正例），错值仍拒（反例）。"""
    c01 = _resolved(13380000000.0, "USD", "2026Q3", "consolidated")
    c02 = _resolved(13000000000.0, "USD", "2026Q3", "consolidated")
    ref = {
        "ref_id": "r_same",
        "metric": "growth",
        "value": 2.92,
        "unit": "%",
        "period": "2026Q3",
        "basis": "consolidated",
        "evidence_ids": ["ev-0003"],
        "formula": "(C01 - C02) / C02 * 100",
        "inputs": ["C01", "C02"],
    }
    result = _evaluate(ref, {"C01": c01, "C02": c02})
    assert result["ok"] is True, result

    wrong = dict(ref, value=9.29)
    result_wrong = _evaluate(wrong, {"C01": c01, "C02": c02})
    assert result_wrong["ok"] is False, result_wrong
    assert result_wrong["reason_code"] == "value_mismatch"
