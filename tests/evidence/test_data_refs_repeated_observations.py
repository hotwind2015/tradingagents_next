"""V-044 发版前修复回归测试：多日 label=value 观察 quote 不再误判派生值。

覆盖：剥离日期后仅剩重复 ``key=number`` 观察条目的 quote 视为逐字观察，
不触发 ``derived_unverified``；真实算术式与输入/结果并存的等式仍被拒绝。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.evidence.data_refs import (
    _quote_has_calculation,
    normalize_data_refs,
    validate_data_refs,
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
        run_id="v044",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="market_raw_kline",
                provider="test",
                method="test",
                summary="fixture",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-18T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _ref(ref_id: str, value: float, unit: str, quote: str, **extra) -> dict:
    ref = {
        "ref_id": ref_id,
        "metric": "近期多次低点",
        "value": value,
        "unit": unit,
        "period": "2026-12-15..2026-12-18",
        "basis": "日K线最低价重复观察",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
        "source_path": "",
        "formula": "",
        "inputs": [],
        "note": "",
    }
    ref.update(extra)
    return ref


@pytest.mark.parametrize(
    "quote",
    [
        "2026-12-15 low=4.41; 2026-12-16 low=4.41; 2026-12-17 low=4.41; 2026-12-18 low=4.41",
        "2026-12-15 最低价=4.41元; 2026-12-16 最低价=4.41元",
        "open=4.40; high=4.50; low=4.41; close=4.45",
    ],
)
def test_v044_repeated_observation_entries_are_not_calculations(quote):
    assert _quote_has_calculation({"quote": quote}) is False


@pytest.mark.parametrize(
    "quote",
    [
        "1+2=3",
        "a=1; b=2; total=6",
        "a=1, b=2, c=3, total=6",
        "7/(7+3)*100 = 70",
    ],
)
def test_v044_real_calculations_still_detected(quote):
    assert _quote_has_calculation({"quote": quote}) is True


def test_v044_multi_day_low_quote_not_derived_unverified(tmp_path):
    quote = (
        "2026-12-15 low=4.41; 2026-12-16 low=4.41; "
        "2026-12-17 low=4.41; 2026-12-18 low=4.41"
    )
    view = _view(tmp_path, {"notes": f"日K线最低价记录：{quote}"})
    result = validate_data_refs(
        normalize_data_refs([_ref("ref_recent_low_441", 4.41, "price", quote)]), view
    )
    assert result["status"] != "rejected"
    assert result["rejected"] == []
    assert "ref_recent_low_441" in result["verified"] or "ref_recent_low_441" in result["partial"]


@pytest.mark.parametrize(
    "quote",
    ["1+2=3", "a=1; b=2; total=6"],
)
def test_v044_unverified_derived_quote_still_rejected(tmp_path, quote):
    view = _view(tmp_path, {"notes": quote})
    result = validate_data_refs(
        normalize_data_refs([_ref("derived_ref", 3.0, "price", quote)]), view
    )
    assert result["status"] == "rejected"
    assert result["rejected"][0]["failure_kind"] == "derived_unverified"
