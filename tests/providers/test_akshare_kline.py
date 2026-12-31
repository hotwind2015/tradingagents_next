"""AKShare K 线快照合并测试。"""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import pytest
import akshare as ak

import tradingagents.providers.akshare.kline as kline_module
from tradingagents.providers.akshare import _cache
from tradingagents.providers.akshare.kline import AKShareKlineProvider
from tradingagents.providers.base import DataRequest


@pytest.fixture(autouse=True)
def _clean_cache():
    _cache.reset_cache()
    yield
    _cache.reset_cache()


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 9, 16, 0, 0, tzinfo=tz)


def test_append_latest_snapshot_fills_today(monkeypatch):
    monkeypatch.setattr(kline_module, "datetime", _FixedDateTime)
    provider = AKShareKlineProvider()
    df = pd.DataFrame(
        [
            {
                "date": "2026-12-07",
                "open": 12.42,
                "high": 13.10,
                "low": 12.30,
                "close": 13.02,
                "volume": 43308400.0,
                "amount": 557234621.0,
            },
            {
                "date": "2026-12-08",
                "open": 12.98,
                "high": 13.13,
                "low": 12.80,
                "close": 12.93,
                "volume": 24153304.0,
                "amount": 311804899.0,
            },
        ]
    )
    snapshot = pd.DataFrame(
        [
            {
                "代码": "sh600499",
                "名称": "科达制造",
                "最新价": 12.95,
                "成交量": 33650122,
                "成交额": 440146807,
                "最高": 13.27,
                "最低": 12.81,
                "今开": 12.85,
                "昨收": 12.93,
                "换手率": 1.55,
            }
        ]
    )
    monkeypatch.setattr(
        provider,
        "_fetch_snapshot_from_source",
        lambda source, symbol: snapshot,
    )
    req = DataRequest(
        evidence_type="market_raw_kline",
        ticker="600499",
        as_of=date(2026, 12, 9),
        params={},
    )

    result = provider._append_latest_snapshot(df, "600499", req)

    assert result.iloc[-1]["date"] == "2026-12-09"
    assert result.iloc[-1]["close"] == 12.95
    assert result.iloc[-1]["volume"] == 33650122.0
    assert result.iloc[-1]["turnover"] == 0.0155


def test_append_latest_snapshot_does_not_duplicate_today(monkeypatch):
    monkeypatch.setattr(kline_module, "datetime", _FixedDateTime)
    provider = AKShareKlineProvider()
    df = pd.DataFrame(
        [
            {
                "date": "2026-12-08",
                "open": 12.98,
                "high": 13.13,
                "low": 12.80,
                "close": 12.93,
                "volume": 24153304.0,
                "amount": 311804899.0,
            },
            {
                "date": "2026-12-09",
                "open": 12.85,
                "high": 13.27,
                "low": 12.81,
                "close": 12.95,
                "volume": 33650122.0,
                "amount": 440146807.0,
            },
        ]
    )
    snapshot = pd.DataFrame(
        [
            {
                "代码": "sh600499",
                "最新价": 12.95,
                "成交量": 33650122,
                "成交额": 440146807,
            }
        ]
    )
    monkeypatch.setattr(
        provider,
        "_fetch_snapshot_from_source",
        lambda source, symbol: snapshot,
    )
    req = DataRequest(
        evidence_type="market_raw_kline",
        ticker="600499",
        as_of=date(2026, 12, 9),
        params={},
    )

    result = provider._append_latest_snapshot(df, "600499", req)

    assert len(result) == 2
    assert list(result["date"]) == ["2026-12-08", "2026-12-09"]


def test_snapshot_enriches_missing_valuation_from_em(monkeypatch):
    provider = AKShareKlineProvider()
    sina = pd.DataFrame(
        [
            {
                "代码": "sh600499",
                "名称": "科达制造",
                "最新价": 12.95,
                "成交量": 33650122,
                "成交额": 440146807,
            }
        ]
    )
    em = pd.DataFrame(
        [
            {
                "代码": "600499",
                "名称": "科达制造",
                "最新价": 12.95,
                "市盈率-动态": 8.5,
                "市净率": 0.9,
                "总市值": 25000000000.0,
                "流通市值": 22000000000.0,
            }
        ]
    )
    calls: list[str] = []

    def fake_snapshot(source, symbol):
        calls.append(source)
        return sina if source == "sina" else em

    monkeypatch.setattr(provider, "_fetch_snapshot_from_source", fake_snapshot)
    monkeypatch.setattr(
        kline_module._em_client,
        "fetch_company_info",
        lambda symbol, **kwargs: pd.DataFrame(
            [
                {"item": "行业", "value": "银行Ⅱ"},
                {"item": "总股本", "value": 25219845601.0},
                {"item": "流通股", "value": 20628944429.0},
                {"item": "上市时间", "value": 20020409},
            ]
        ),
    )
    req = DataRequest(
        evidence_type="market_verified_snapshot",
        ticker="600499",
        as_of=date(2026, 12, 9),
        params={},
    )

    result = provider._fetch_verified_snapshot(req)

    payload = result[0].raw_payload
    assert calls == ["sina", "em"]
    assert payload["pe_ttm"] == 8.5
    assert payload["pb"] == 0.9
    assert payload["total_market_cap"] == 25000000000.0


def test_snapshot_keeps_complete_valuation_without_em(monkeypatch):
    provider = AKShareKlineProvider()
    complete = pd.DataFrame(
        [
            {
                "代码": "600499",
                "最新价": 12.95,
                "市盈率-动态": 8.5,
                "市净率": 0.9,
                "总市值": 25000000000.0,
            }
        ]
    )
    calls: list[str] = []

    def fake_snapshot(source, symbol):
        calls.append(source)
        return complete

    monkeypatch.setattr(provider, "_fetch_snapshot_from_source", fake_snapshot)
    monkeypatch.setattr(
        kline_module._em_client,
        "fetch_company_info",
        lambda symbol, **kwargs: pd.DataFrame(
            [
                {"item": "行业", "value": "银行Ⅱ"},
                {"item": "总股本", "value": 25219845601.0},
                {"item": "流通股", "value": 20628944429.0},
                {"item": "上市时间", "value": 20020409},
            ]
        ),
    )
    req = DataRequest(
        evidence_type="market_verified_snapshot",
        ticker="600499",
        as_of=date(2026, 12, 9),
        params={},
    )

    result = provider._fetch_verified_snapshot(req)

    assert calls == ["sina"]
    assert result[0].raw_payload["pe_ttm"] == 8.5


def test_snapshot_enriches_company_info(monkeypatch):
    provider = AKShareKlineProvider()
    complete = pd.DataFrame(
        [
            {
                "代码": "600499",
                "最新价": 12.95,
                "市盈率-动态": 8.5,
                "市净率": 0.9,
                "总市值": 25000000000.0,
            }
        ]
    )
    monkeypatch.setattr(
        provider,
        "_fetch_snapshot_from_source",
        lambda source, symbol: complete,
    )
    monkeypatch.setattr(
        kline_module._em_client,
        "fetch_company_info",
        lambda symbol, **kwargs: pd.DataFrame(
            [
                {"item": "股票简称", "value": "科达制造"},
                {"item": "行业", "value": "专用设备"},
                {"item": "总股本", "value": 25219845601.0},
                {"item": "流通股", "value": 20628944429.0},
                {"item": "上市时间", "value": 20020409},
            ]
        ),
    )
    req = DataRequest(
        evidence_type="market_verified_snapshot",
        ticker="600499",
        as_of=date(2026, 12, 9),
        params={},
    )

    payload = provider._fetch_verified_snapshot(req)[0].raw_payload

    assert payload["industry"] == "专用设备"
    assert payload["total_shares"] == 25219845601.0
    assert payload["circulating_shares"] == 20628944429.0
    assert payload["listing_date"] == "2002-04-09"
