"""BUG-DRD-009 回归测试：source_path 记录日期检查覆盖全部日期/日期区间字段。

交易明细记录同时包含 公告日期 与 变动期间 时，ref.period 取交易日期（落在
变动期间内）或公告日期都应视为与记录一致；period 与所有日期字段均不匹配时
仍拒绝 source_path_mismatch；CSV 紧凑日期（YYYYMMDD）不得被误拒。
"""

from __future__ import annotations

import json
from pathlib import Path

from tradingagents.evidence.data_refs import normalize_data_refs, validate_data_refs
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest


def _view(tmp_path: Path, payload: dict) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "ev-0007.json").write_text(
        json.dumps({"raw_payload": payload}, ensure_ascii=False), encoding="utf-8"
    )
    manifest = EvidenceManifest(
        run_id="drd009",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0007",
                evidence_type="insider_raw",
                provider="akshare_fundamentals",
                method="akshare_shareholder_change_ths",
                summary="shareholder changes fixture",
                raw_ref="raw/ev-0007.json",
                fetched_at="2026-12-28T00:00:00Z",
            )
        ],
    )
    return EvidenceView(manifest.items, raw_dir)


def _tx_ref(ref_id: str, value: float, period: str, source_path: str) -> dict:
    return {
        "ref_id": ref_id,
        "metric": "增持数量",
        "value": value,
        "unit": "万股",
        "period": period,
        "basis": "transaction",
        "evidence_ids": ["ev-0007"],
        "quote": "",
        "source_path": source_path,
        "formula": "",
        "inputs": [],
        "note": "",
    }


_TX_PAYLOAD = {
    "transactions": [
        {
            "公告日期": "2022-03-19",
            "变动股东": "胡泽松",
            "变动数量": "增持2.00万",
            "交易均价": "未披露",
            "剩余股份总数": "1.00亿",
            "变动期间": "2022.03.18-2022.03.18",
            "变动途径": "二级市场",
        },
        {
            "公告日期": "2022-03-17",
            "变动股东": "郭晓雷",
            "变动数量": "增持2.29万",
            "交易均价": "未披露",
            "剩余股份总数": "9000.00万",
            "变动期间": "2022.03.16-2022.03.16",
            "变动途径": "二级市场",
        },
    ]
}


def test_drd009_transaction_period_matching_change_date_verified(tmp_path):
    view = _view(tmp_path, _TX_PAYLOAD)
    refs = normalize_data_refs(
        [
            _tx_ref("r072", 2.0, "2022-03-18", "fields.transactions[0]['变动数量']"),
            _tx_ref("r073", 2.29, "2022-03-16", "fields.transactions[1]['变动数量']"),
        ]
    )

    result = validate_data_refs(refs, view)

    assert result["status"] == "verified", result["rejected"]
    assert result["verified"] == ["r072", "r073"]


def test_drd009_transaction_period_matching_announcement_date_verified(tmp_path):
    view = _view(tmp_path, _TX_PAYLOAD)
    refs = normalize_data_refs(
        [
            _tx_ref("r072", 2.0, "2022-03-19", "fields.transactions[0]['变动数量']"),
            _tx_ref("r073", 2.29, "2022-03-17", "fields.transactions[1]['变动数量']"),
        ]
    )

    result = validate_data_refs(refs, view)

    assert result["status"] == "verified", result["rejected"]
    assert result["verified"] == ["r072", "r073"]


def test_drd009_period_inside_change_period_range_verified(tmp_path):
    payload = {
        "transactions": [
            {
                "公告日期": "2022-03-20",
                "变动数量": "增持2.00万",
                "变动期间": "2022.03.15-2022.03.18",
            }
        ]
    }
    view = _view(tmp_path, payload)
    ref = _tx_ref("r-inrange", 2.0, "2022-03-16", "fields.transactions[0]['变动数量']")

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified", result["rejected"]


def test_drd009_period_matching_no_date_field_still_rejected(tmp_path):
    view = _view(tmp_path, _TX_PAYLOAD)
    ref = _tx_ref("r-bad", 2.0, "2022-04-01", "fields.transactions[0]['变动数量']")

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "rejected"
    rejected = result["rejected"][0]
    assert rejected["failure_kind"] == "source_path_mismatch"
    assert rejected["reason_code"] == "source_path_mismatch"
    assert "2022-03-19" in rejected["reason"]
    assert "2022-04-01" in rejected["reason"]


def test_drd009_compact_csv_report_date_not_rejected(tmp_path):
    payload = {
        "statement_type": "balance_sheet",
        "freq": "quarterly",
        "csv": "报告日,资产总计\n20260930,23212419113.46\n",
    }
    view = _view(tmp_path, payload)
    ref = {
        "ref_id": "r023",
        "metric": "资产总计",
        "value": 23212419113.46,
        "unit": "元",
        "period": "2026-09-30",
        "basis": "consolidated",
        "evidence_ids": ["ev-0007"],
        "quote": "",
        "source_path": "fields.csv_records[0]['资产总计']",
        "formula": "",
        "inputs": [],
        "note": "",
    }

    result = validate_data_refs(normalize_data_refs([ref]), view)

    assert result["status"] == "verified", result["rejected"]
