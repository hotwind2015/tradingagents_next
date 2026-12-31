"""provider payload 归一化与 schema 校验测试。"""

from __future__ import annotations

from tradingagents.providers.canonical import (
    canonical_schema_errors,
    canonicalize_payload,
    envelope_warnings,
)


def test_canonicalize_yfinance_kline_csv():
    payload = {
        "csv": (
            "# Stock data for NVDA\n"
            "Date,Open,High,Low,Close,Volume\n"
            "2026-12-08,129.68,132.46,126.54,130.87,328936700\n"
            "2026-12-07,129.68,132.46,126.54,130.87,328936700\n"
        ),
        "records": 2,
    }

    out = canonicalize_payload(
        "market_raw_kline", "yfinance_kline", "yf_history", payload, {}
    )

    assert out["schema_version"] == "1"
    assert out["records"] == 2
    assert out["columns"] == ["date", "open", "high", "low", "close", "volume"]
    assert out["date_range"] == {"start": "2026-12-07", "end": "2026-12-08"}
    assert out["data"][0]["date"] == "2026-12-07"
    assert out["data"][-1]["close"] == 130.87
    assert "csv" not in out
    assert canonical_schema_errors("market_raw_kline", out) == []


def test_canonicalize_akshare_kline_data_lowercases_fields():
    rows = [
        {
            "Date": "2026-12-08",
            "Open": 3.6,
            "High": 3.82,
            "Low": 3.57,
            "Close": 3.8,
            "Volume": "21883926",
            "Amount": "81335012",
        }
    ]

    out = canonicalize_payload(
        "market_raw_kline",
        "akshare_kline",
        "akshare_sina_kline",
        {"data": rows, "source": "sina"},
        {},
    )

    record = out["data"][0]
    assert record["date"] == "2026-12-08"
    assert record["close"] == 3.8
    assert record["volume"] == 21883926.0
    assert record["amount"] == 81335012.0
    assert out["columns"] == [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ]


def test_canonicalize_kline_deduplicates_dates():
    out = canonicalize_payload(
        "market_raw_kline",
        "akshare_kline",
        "akshare_sina_kline",
        {
            "data": [
                {"date": "2026-12-08", "close": 1.0},
                {"date": "2026-12-08", "close": 2.0},
                {"date": "2026-12-09", "close": 3.0},
            ]
        },
        {},
    )

    assert [row["date"] for row in out["data"]] == [
        "2026-12-08",
        "2026-12-09",
    ]
    assert out["data"][0]["close"] == 2.0
    assert out["records"] == 2


def test_canonicalize_indicators_drops_na_strings_and_sorts():
    out = canonicalize_payload(
        "market_indicators",
        "yfinance_kline",
        "stockstats",
        {
            "indicator": "rsi",
            "as_of_date": "2026-12-08",
            "values": {
                "2026-12-08": "51.195",
                "2026-12-07": "N/A: Not a trading day",
                "2026-12-06": 48.2,
            },
        },
        {},
    )

    assert list(out["values"]) == ["2026-12-06", "2026-12-07", "2026-12-08"]
    assert out["values"]["2026-12-07"] is None
    assert out["values"]["2026-12-08"] == 51.195
    assert canonical_schema_errors("market_indicators", out) == []


def test_canonicalize_yfinance_snapshot_flattens_text_and_values():
    snapshot_text = (
        "## Verified market data snapshot for NVDA\n"
        "- Latest trading row used: 2026-12-07\n"
        "| Field | Value |\n"
        "|---|---:|\n"
        "| Open | 129.68 |\n"
        "| High | 132.46 |\n"
        "| Low | 126.54 |\n"
        "| Close | 130.87 |\n"
        "| Volume | 328936700 |\n"
    )

    out = canonicalize_payload(
        "market_verified_snapshot",
        "yfinance_snapshot",
        "verified_snapshot",
        {
            "snapshot": snapshot_text,
            "indicators": {"rsi": "51.19", "macd": "N/A (KeyError)"},
            "recent_closes": {
                "2026-12-04": "138.81",
                "2026-12-07": "130.87",
            },
        },
        {"ticker": "NVDA", "as_of_date": "2026-12-08"},
    )

    assert out["symbol"] == "NVDA"
    assert out["latest_date"] == "2026-12-07"
    assert out["close"] == 130.87
    assert out["price"] == 130.87
    assert out["prev_close"] == 138.81
    assert out["pct_change"] == -5.720048987825082
    assert out["indicators"]["rsi"] == 51.19
    assert out["indicators"]["macd"] is None
    assert canonical_schema_errors("market_verified_snapshot", out) == []


def test_canonicalize_news_maps_yfinance_and_akshare_keys():
    yfinance = canonicalize_payload(
        "news_raw",
        "yfinance_news",
        "yf_news",
        {
            "canonical": "NVDA",
            "articles": [
                {
                    "title": "Headline",
                    "summary": "Summary",
                    "publisher": "Yahoo",
                    "link": "https://example.com/a",
                    "pub_date": "2026-12-07T22:22:10+00:00",
                }
            ],
        },
        {},
    )
    assert yfinance["symbol"] == "NVDA"
    assert yfinance["articles"][0] == {
        "title": "Headline",
        "summary": "Summary",
        "published_at": "2026-12-07T22:22:10+00:00",
        "url": "https://example.com/a",
        "source": "Yahoo",
    }

    akshare = canonicalize_payload(
        "news_raw",
        "akshare_news",
        "akshare_news_em",
        {
            "symbol": "300737",
            "articles": [
                {
                    "title": "标题",
                    "content": "摘要内容",
                    "pub_time": "2026-10-30 09:57:59",
                    "source": "东方财富",
                    "url": "https://example.com/b",
                }
            ],
        },
        {},
    )
    assert akshare["articles"][0]["summary"] == "摘要内容"
    assert akshare["articles"][0]["published_at"] == "2026-10-30T09:57:59"
    assert akshare["articles"][0]["url"] == "https://example.com/b"


def test_canonicalize_fred_report_into_macro_data():
    report = (
        "## FRED: Consumer Price Index (CPIAUCSL)\n"
        "- Units: Index 1982-1984=100\n"
        "- Frequency: Monthly\n"
        "\n| Date | Value |\n| --- | --- |\n"
        "| 2026-09-01 | 336.298 |\n"
        "| 2026-10-01 | 337.476 |\n"
    )

    out = canonicalize_payload(
        "macro_raw",
        "fred_macro",
        "fred_api",
        {"indicator": "cpi", "report": report, "as_of_date": "2026-12-08"},
        {},
    )

    assert out["indicator"] == "cpi"
    assert out["name"] == "Consumer Price Index"
    assert out["latest_data_date"] == "2026-10-01"
    assert out["data"] == [
        {"date": "2026-09-01", "value": 336.298},
        {"date": "2026-10-01", "value": 337.476},
    ]
    assert canonical_schema_errors("macro_raw", out) == []


def test_canonicalize_macro_quarter_rows():
    out = canonicalize_payload(
        "macro_raw",
        "akshare_macro",
        "akshare_macro_china_gdp",
        {
            "indicator": "gdp",
            "data": [
                {"quarter": "2026年第1-3季度", "gdp_current": 1071071.2},
                {"quarter": "2026年第1-2季度", "gdp_current": 695704.0},
            ],
        },
        {},
    )

    assert out["schema_version"] == "1"
    assert [row["date"] for row in out["data"]] == [
        "2026年第1-2季度",
        "2026年第1-3季度",
    ]
    assert out["latest_data_date"] == "2026年第1-3季度"
    assert canonical_schema_errors("macro_raw", out) == []


def test_canonical_schema_errors_report_missing_fields():
    from tradingagents.utils import set_i18n
    set_i18n("en-US")
    errors = canonical_schema_errors("market_raw_kline", {"data": []})
    assert "missing canonical field: records" in errors
    assert "market_raw_kline.data must be a non-empty list" in errors


def test_envelope_warnings_reports_missing_financial_period_metadata():
    warnings = envelope_warnings(
        "financials_raw",
        {"statement_type": "income", "freq": "quarterly", "csv": "a,b"},
    )
    assert any("periods" in warning for warning in warnings)
    assert any("latest_data_date" in warning for warning in warnings)


def test_envelope_warnings_accepts_complete_financial_envelope():
    warnings = envelope_warnings(
        "financials_raw",
        {
            "statement_type": "income",
            "freq": "quarterly",
            "csv": "a,b",
            "periods": ["2026-09-30"],
            "period_format": "YYYY-MM-DD",
            "row_count": 1,
            "sort": "desc",
            "latest_data_date": "2026-09-30",
        },
    )
    assert warnings == []

