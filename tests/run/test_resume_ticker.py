"""续跑标的解析与 kline 全量落盘测试。"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tradingagents.providers.akshare.indicators import AKShareIndicatorsProvider
from tradingagents.providers.akshare.kline import AKShareKlineProvider
from tradingagents.providers.base import DataRequest, RawEvidence
from tradingagents.run.orchestrator import Orchestrator


class FakeI18n:
    def t(self, key, **kwargs):
        if key == "run.resume_ticker_mismatch":
            return (
                "mismatch {ticker} != {expected}".format(**kwargs)
            )
        if key == "run.resume_ticker_unknown":
            return "unknown {run_id}".format(**kwargs)
        return key


def _orchestrator(run_dir: Path, ticker: str | None, resume: str | None):
    obj = object.__new__(Orchestrator)
    obj.ticker = (ticker or "").strip()
    obj.resume_run_id = resume
    obj.run_id = resume or "new-run"
    obj.run_dir = run_dir
    return obj


def _write_manifest(run_dir: Path, payload: dict) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "evidence_manifest.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def test_resolve_ticker_uses_manifest_ticker(tmp_path):
    _write_manifest(tmp_path, {"ticker": "NVDA", "items": []})
    orchestrator = _orchestrator(tmp_path, None, "run-1")

    assert orchestrator._resolve_ticker(FakeI18n()) == "NVDA"


def test_resolve_ticker_rejects_mismatch(tmp_path):
    _write_manifest(tmp_path, {"ticker": "NVDA", "items": []})
    orchestrator = _orchestrator(tmp_path, "AMD", "run-1")

    with pytest.raises(ValueError, match="mismatch AMD != NVDA"):
        orchestrator._resolve_ticker(FakeI18n())


def test_resolve_ticker_infers_legacy_manifest(tmp_path):
    _write_manifest(
        tmp_path,
        {
            "items": [
                {"summary": "Balance Sheet (quarterly) for 300737"},
                {"summary": "300737 最新收盘价：3.80"},
            ]
        },
    )
    orchestrator = _orchestrator(tmp_path, None, "run-1")

    assert orchestrator._resolve_ticker(FakeI18n()) == "300737"


def test_resolve_ticker_fails_when_run_dir_is_missing(tmp_path):
    orchestrator = _orchestrator(tmp_path / "missing", None, "run-1")

    with pytest.raises(ValueError, match="run.resume_run_missing"):
        orchestrator._resolve_ticker(FakeI18n())


def test_resolve_ticker_fails_for_unknown_legacy_run(tmp_path):
    _write_manifest(tmp_path, {"items": []})
    orchestrator = _orchestrator(tmp_path, None, "run-1")

    with pytest.raises(ValueError, match="unknown run-1"):
        orchestrator._resolve_ticker(FakeI18n())


def test_akshare_kline_payload_keeps_full_window():
    df = pd.DataFrame(
        [
            {"date": f"2026-01-{day:02d}", "open": 1.0, "close": 2.0}
            for day in range(1, 11)
        ]
    )
    provider = AKShareKlineProvider()

    payload = provider._df_to_raw_payload(df, "sina")

    assert payload["records"] == 10
    assert len(payload["data"]) == 10
    assert payload["data"][0]["date"] == "2026-01-01"
    assert payload["data"][-1]["date"] == "2026-01-10"
    assert "sample" not in payload


def test_akshare_indicators_read_full_payload(monkeypatch):
    rows = [
        {
            "date": f"2026-01-{day:02d}",
            "open": 10.0,
            "high": 11.0,
            "low": 9.0,
            "close": 10.0,
            "volume": 1000.0,
        }
        for day in range(1, 11)
    ]

    def fake_fetch(self, req):
        return [
            RawEvidence(
                evidence_type="market_raw_kline",
                provider="akshare_kline",
                method="fake",
                params={},
                summary="fake",
                raw_payload={"records": len(rows), "data": rows},
            )
        ]

    monkeypatch.setattr(AKShareKlineProvider, "fetch", fake_fetch)
    provider = AKShareIndicatorsProvider()
    req = DataRequest(
        evidence_type="market_indicators",
        ticker="300737",
        as_of=date(2026, 1, 10),
        params={},
    )

    df = provider._get_kline_data(req)

    assert len(df) == 10
    assert list(df["date"]) == [row["date"] for row in rows]


def test_akshare_indicators_fall_back_to_legacy_sample(monkeypatch):
    rows = [
        {
            "date": "2026-01-01",
            "open": 10.0,
            "high": 11.0,
            "low": 9.0,
            "close": 10.0,
            "volume": 1000.0,
        }
    ]

    def fake_fetch(self, req):
        return [
            RawEvidence(
                evidence_type="market_raw_kline",
                provider="akshare_kline",
                method="fake",
                params={},
                summary="fake",
                raw_payload={"records": 1, "sample": rows},
            )
        ]

    monkeypatch.setattr(AKShareKlineProvider, "fetch", fake_fetch)
    provider = AKShareIndicatorsProvider()
    req = DataRequest(
        evidence_type="market_indicators",
        ticker="300737",
        as_of=date(2026, 1, 10),
        params={},
    )

    df = provider._get_kline_data(req)

    assert len(df) == 1
