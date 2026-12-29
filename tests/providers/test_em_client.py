"""东方财富直连客户端测试（不发起真实网络请求）。"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from tradingagents.providers.akshare import _em_client
from tradingagents.providers.akshare._common import (
    AKShareDataUnavailableError,
    AKShareNetworkError,
    AKShareRateLimitError,
)


class _FakeResponse:
    def __init__(self, payload=None, status_code: int = 200, text: str | None = None):
        self.status_code = status_code
        if text is not None:
            self.content = text.encode("utf-8")
        else:
            self.content = json.dumps(payload, ensure_ascii=False).encode("utf-8")


@pytest.fixture(autouse=True)
def _reset_em_client():
    _em_client.reset_client()
    yield
    _em_client.reset_client()


def test_parse_jsonp_accepts_json_and_jsonp():
    assert _em_client._parse_jsonp('{"a": 1}') == {"a": 1}
    assert _em_client._parse_jsonp('jQuery123_456({"a": 1});') == {"a": 1}
    with pytest.raises(ValueError):
        _em_client._parse_jsonp("<html>blocked</html>")


def test_em_get_json_rotates_hosts_on_empty_data(monkeypatch):
    calls: list[str] = []

    def fake_get(url, params, headers, timeout, impersonate, delay):
        calls.append(url)
        if len(calls) == 1:
            return _FakeResponse({"rc": 0, "data": None})
        return _FakeResponse({"rc": 0, "data": {"ok": True}})

    monkeypatch.setattr(_em_client, "_http_get", fake_get)
    payload = _em_client._em_get_json(
        "/api/qt/stock/get", {"secid": "1.600519"}, _em_client.QUOTE_HOSTS,
        attempts=2, delay=0,
    )
    assert payload["data"] == {"ok": True}
    assert len(calls) == 2
    assert all(".push2.eastmoney.com/" in url for url in calls)


def test_em_get_json_rate_limit_raises_rate_limit_error(monkeypatch):
    monkeypatch.setattr(
        _em_client, "_http_get",
        lambda *a, **k: _FakeResponse(status_code=429),
    )
    with pytest.raises(AKShareRateLimitError):
        _em_client._em_get_json(
            "/api/qt/stock/get", {}, _em_client.QUOTE_HOSTS, attempts=2, delay=0
        )


def test_em_get_json_empty_data_raises_data_unavailable(monkeypatch):
    monkeypatch.setattr(
        _em_client, "_http_get",
        lambda *a, **k: _FakeResponse({"rc": 0, "data": None}),
    )
    with pytest.raises(AKShareDataUnavailableError):
        _em_client._em_get_json(
            "/api/qt/stock/get", {}, _em_client.QUOTE_HOSTS, attempts=2, delay=0
        )


def test_em_get_json_connection_error_raises_network_error(monkeypatch):
    def boom(*args, **kwargs):
        raise ConnectionError("connection aborted")

    monkeypatch.setattr(_em_client, "_http_get", boom)
    with pytest.raises(AKShareNetworkError):
        _em_client._em_get_json(
            "/api/qt/stock/get", {}, _em_client.QUOTE_HOSTS, attempts=2, delay=0
        )


def test_warmup_runs_only_once(monkeypatch):
    get_calls: list[str] = []

    class _FakeSession:
        def __init__(self, impersonate=None):
            self.impersonate = impersonate

        def get(self, url, **kwargs):
            get_calls.append(url)
            return _FakeResponse({"ok": True})

        def close(self):
            pass

    monkeypatch.setattr(_em_client.curl_requests, "Session", _FakeSession)
    _em_client._get_session("chrome")
    _em_client._get_session("chrome")
    assert get_calls == [_em_client._WARMUP_URL]


def test_fetch_kline_converts_lots_to_shares_and_columns(monkeypatch):
    line = "2026-12-08,12.98,12.93,13.13,12.80,241533,311804899,2.53,0.54,0.06,1.55"
    monkeypatch.setattr(
        _em_client, "_em_get_json",
        lambda *a, **k: {"rc": 0, "data": {"klines": [line]}},
    )
    df = _em_client.fetch_kline("600499", period="daily", start_date="20261201", end_date="20261209", adjust="qfq")
    assert list(df.columns) == [
        "date", "open", "high", "low", "close", "volume", "amount", "turnover",
    ]
    assert str(df.iloc[0]["date"]) == "2026-12-08"
    assert df.iloc[0]["close"] == 12.93
    assert df.iloc[0]["volume"] == 241533 * 100
    assert df.iloc[0]["turnover"] == 1.55 / 100


def test_fetch_quote_maps_fields_and_converts_volume(monkeypatch):
    data = {
        "f57": "600499", "f58": "科达制造", "f43": 12.94, "f170": 1.97,
        "f169": 0.25, "f47": 219356, "f48": 284597804.0, "f171": 3.86,
        "f44": 13.11, "f45": 12.62, "f46": 12.65, "f60": 12.69,
        "f50": 1.45, "f168": 1.14, "f162": 9.74, "f167": 1.79,
        "f116": 24817061699.54, "f117": 24817061699.54,
    }
    monkeypatch.setattr(_em_client, "_em_get_json", lambda *a, **k: {"rc": 0, "data": data})
    df = _em_client.fetch_quote("600499")
    row = df.iloc[0]
    assert list(df.columns) == [
        "symbol", "name", "price", "pct_change", "change", "volume", "amount",
        "high", "low", "open", "prev_close", "volume_ratio", "turnover_rate",
        "pe_ttm", "pb", "total_market_cap", "circulating_market_cap",
    ]
    assert row["symbol"] == "600499"
    assert row["price"] == 12.94
    assert row["volume"] == 219356 * 100
    assert row["pe_ttm"] == 9.74
    assert row["total_market_cap"] == 24817061699.54


def test_fetch_company_info_returns_item_value(monkeypatch):
    data = {
        "f57": "600499", "f58": "科达制造", "f84": 25219845601.0,
        "f85": 20628944429.0, "f127": "专用设备", "f189": 20020409,
        "f43": 12.95,
    }
    monkeypatch.setattr(_em_client, "_em_get_json", lambda *a, **k: {"rc": 0, "data": data})
    df = _em_client.fetch_company_info("600499")
    mapping = dict(zip(df["item"], df["value"]))
    assert mapping["股票简称"] == "科达制造"
    assert mapping["行业"] == "专用设备"
    assert mapping["上市时间"] == 20020409
    assert "最新价" in mapping
