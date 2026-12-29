"""BUG-R12-004 回归：source_path 按证据工具读取视图（最新在前）解析。"""

from __future__ import annotations

import json
from pathlib import Path

from tradingagents.evidence.data_refs import normalize_data_refs, validate_data_refs
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest

# 与 000908 现场一致：raw 落盘按日期升序，工具读取时降序（最新在前）。
_RAW_ASCENDING = [
    {"date": "2025-12-26", "close": 5.06, "high": 5.10, "volume": 100},
    {"date": "2025-12-29", "close": 5.05, "high": 5.08, "volume": 110},
    {"date": "2025-12-30", "close": 5.04, "high": 5.07, "volume": 120},
    {"date": "2025-12-31", "close": 4.92, "high": 4.99, "volume": 130},
    {"date": "2026-12-22", "close": 4.94, "high": 5.15, "volume": 13465201},
    {"date": "2026-12-23", "close": 5.15, "high": 5.43, "volume": 71929811},
    {"date": "2026-12-24", "close": 5.12, "high": 5.20, "volume": 200},
    {"date": "2026-12-25", "close": 4.72, "high": 4.80, "volume": 34210643},
]
# 最新在前索引：0=2026-12-25, 1=2026-12-24, 2=2026-12-23, 3=2026-12-22, 4=2026-12-31(4.92)


def _view(tmp_path: Path, payload: dict) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "ev-0026.json").write_text(
        json.dumps({"raw_payload": payload}, ensure_ascii=False), encoding="utf-8"
    )
    manifest = EvidenceManifest(
        run_id="bug-r12-004",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0026",
                evidence_type="market_raw_kline",
                provider="akshare_kline",
                method="akshare_sina_kline",
                summary="kline fixture",
                raw_ref="raw/ev-0026.json",
                fetched_at="2026-12-26T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _ref(ref_id: str, value: float, unit: str, period: str, source_path: str, **extra) -> dict:
    ref = {
        "ref_id": ref_id,
        "metric": "日线字段",
        "value": value,
        "unit": unit,
        "period": period,
        "basis": "daily qfq kline (sina)",
        "evidence_ids": ["ev-0026"],
        "quote": "",
        "source_path": source_path,
        "formula": "",
        "inputs": [],
        "note": "",
    }
    ref.update(extra)
    return ref


def test_source_path_newest_first_index_verifies_without_mutating_raw(tmp_path):
    payload = {"data": _RAW_ASCENDING}
    view = _view(tmp_path, payload)
    refs = normalize_data_refs(
        [
            _ref("R07", 4.72, "price", "2026-12-25", "data[0].close"),
            _ref("R08", 34210643, "shares", "2026-12-25", "data[0].volume"),
            _ref("R09", 5.12, "price", "2026-12-24", "data[1].close"),
            _ref("R10", 5.15, "price", "2026-12-23", "data[2].close"),
        ]
    )

    result = validate_data_refs(refs, view)

    assert result["status"] == "verified", result["rejected"]
    assert result["verified"] == ["R07", "R08", "R09", "R10"]

    cached = view.get_raw("ev-0026")
    assert cached["data"][0]["date"] == "2025-12-26"
    on_disk = json.loads(
        (tmp_path / "raw" / "ev-0026.json").read_text(encoding="utf-8")
    )["raw_payload"]
    assert on_disk["data"][0]["date"] == "2025-12-26"


def test_source_path_r14_resolves_newest_first_record_not_raw_tolerance(tmp_path):
    view = _view(tmp_path, {"data": _RAW_ASCENDING})
    ref = _ref("R14", 4.94, "price", "2026-12-22", "data[3].close")

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified", result["rejected"]
    # 最新在前 data[3].close = 4.94（2026-12-22），而非 raw 升序 data[3] = 4.92
    assert result["verified"] == ["R14"]


def test_source_path_off_by_four_still_rejected(tmp_path):
    view = _view(tmp_path, {"data": _RAW_ASCENDING})
    # 模型索引用错位置：读取视图 data[5] 是 2025-12-30 high=5.07，值 7.24 不在该记录
    ref = _ref("R23", 7.24, "price", "2026-08-07", "data[5].high")

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"
    rejected = result["rejected"][0]
    assert rejected["ref_id"] == "R23"
    assert rejected["failure_kind"] == "source_path_mismatch"
    assert rejected["source_path_value"] == 5.07


def test_source_path_record_date_must_match_explicit_period(tmp_path):
    view = _view(tmp_path, {"data": _RAW_ASCENDING})
    # 4.72 数值上匹配 data[0]，但该记录日期是 2026-12-25，不是 2026-12-24
    ref = _ref("R-date", 4.72, "price", "2026-12-24", "data[0].close")

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"
    rejected = result["rejected"][0]
    assert rejected["failure_kind"] == "source_path_mismatch"
    assert rejected["ref_id"] == "R-date"
    assert "2026-12-25" in rejected["reason"]
    assert "2026-12-24" in rejected["reason"]


def test_source_path_range_period_not_restricted_by_record_date(tmp_path):
    view = _view(tmp_path, {"data": _RAW_ASCENDING})
    ref = _ref(
        "R-range",
        4.72,
        "price",
        "2026-12-22..2026-12-25",
        "data[0].close",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified", result["rejected"]


def test_non_dated_list_source_path_unchanged(tmp_path):
    view = _view(
        tmp_path,
        {
            "fields": [
                {"指标": "归母净利润", "20260930": 644782963.88},
                {"指标": "净利润", "20260930": 759578483.47},
            ],
            "data": _RAW_ASCENDING,
        },
    )
    ref = {
        "ref_id": "dr-0001",
        "metric": "归属于母公司股东的净利润",
        "value": 6.45,
        "unit": "亿元",
        "period": "2026Q3",
        "basis": "attributable",
        "evidence_ids": ["ev-0026"],
        "quote": "",
        "source_path": "raw_payload.fields[0].20260930",
    }

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified", result["rejected"]


def test_array_length_count_after_read_time_sort_is_partial(tmp_path):
    view = _view(tmp_path, {"data": _RAW_ASCENDING})
    ref = _ref(
        "ref-count",
        8.0,
        "records",
        "2026-12-25",
        "data",
        metric="kline_record_count",
    )

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["rejected"] == []
    assert "ref-count" in result["partial"]
