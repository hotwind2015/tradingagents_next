"""AKShare 数据源缓存与冷却测试。"""

from __future__ import annotations

import pandas as pd
import pytest

import akshare as ak

from tradingagents.providers.akshare import _cache, _em_client
from tradingagents.providers.akshare._common import classify_akshare_error
from tradingagents.providers.akshare.kline import AKShareKlineProvider


@pytest.fixture(autouse=True)
def _clean_cache():
    _cache.reset_cache()
    yield
    _cache.reset_cache()


def _sina_spot() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"代码": "sh600499", "名称": "科达制造", "最新价": 12.95, "成交量": 100},
            {"代码": "sz300750", "名称": "宁德时代", "最新价": 205.3, "成交量": 200},
        ]
    )


def test_spot_snapshot_is_downloaded_once_per_process(monkeypatch):
    calls: list[str] = []

    def fake_spot() -> pd.DataFrame:
        calls.append("sina")
        return _sina_spot()

    monkeypatch.setattr(ak, "stock_zh_a_spot_sina", fake_spot)

    first = AKShareKlineProvider()
    second = AKShareKlineProvider()

    assert first._fetch_snapshot_from_source("sina", "600499") is not None
    assert second._fetch_snapshot_from_source("sina", "300750") is not None
    assert calls == ["sina"]


def test_kline_is_cached_for_same_window(monkeypatch):
    calls: list[str] = []

    def fake_kline(**kwargs) -> pd.DataFrame:
        calls.append(kwargs["symbol"])
        return pd.DataFrame(
            [
                {
                    "date": "2026-12-08",
                    "open": 12.98,
                    "high": 13.13,
                    "low": 12.80,
                    "close": 12.93,
                    "volume": 24153304.0,
                    "amount": 311804899.0,
                }
            ]
        )

    monkeypatch.setattr(ak, "stock_zh_a_hist_sina", fake_kline)

    provider = AKShareKlineProvider()
    args = ("sina", "600499", "daily", "2025-12-16", "2026-12-16", "qfq")

    first = provider._fetch_kline_from_source(*args)
    second = provider._fetch_kline_from_source(*args)

    assert calls == ["sh600499"]
    assert first is not second
    assert list(second["date"]) == ["2026-12-08"]


def test_rate_limit_error_puts_source_into_cooldown(monkeypatch):
    calls: list[str] = []

    def failing_spot(symbol, **kwargs) -> pd.DataFrame:
        calls.append("em")
        raise RuntimeError(
            "东方财富 push2 行情服务器断开了连接，当前 IP 被临时限流。"
        )

    monkeypatch.setattr(_em_client, "fetch_quote", failing_spot)
    provider = AKShareKlineProvider()

    with pytest.raises(RuntimeError):
        provider._fetch_snapshot_from_source("em", "600499")

    assert _cache.cooldown_remaining("em") > 0

    with pytest.raises(_cache.AKShareSourceCooldownError):
        provider._fetch_snapshot_from_source("em", "600499")

    assert calls == ["em"]


def test_network_error_cools_source_but_missing_data_does_not(monkeypatch):
    _cache.mark_source_failure("sina", ConnectionResetError("connection aborted"))
    assert _cache.cooldown_remaining("sina") > 0

    _cache.reset_cache()
    _cache.mark_source_failure("sina", RuntimeError("no data for 600499"))
    assert _cache.cooldown_remaining("sina") == 0


def test_classify_recognises_eastmoney_throttle_and_sina_html_page():
    from tradingagents.providers.akshare._common import (
        AKShareNetworkError,
        AKShareRateLimitError,
    )

    assert (
        classify_akshare_error(
            RuntimeError("东方财富 push2 行情服务器断开了连接，当前 IP 被临时限流。")
        )
        is AKShareRateLimitError
    )
    assert (
        classify_akshare_error(
            RuntimeError(
                "无法解析上游返回的数据：Expecting value: line 1 column 1 (char 0)"
            )
        )
        is AKShareNetworkError
    )
