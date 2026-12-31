"""Provider payload canonicalization and schema checks.

The preset providers return source-native payloads.  Before an evidence item is
stored, :class:`~tradingagents.run.data_router.DataRouter` passes it through
:func:`canonicalize_payload` so downstream roles see one stable shape for the
report-critical evidence types.

Canonical schemas are intentionally small and explicit.  Provider-specific
payloads (for example financial statement line items or insider records) are
left untouched and must be documented by the provider.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from datetime import datetime
from typing import Any, Mapping

from tradingagents.utils import get_i18n

SCHEMA_VERSION = "1"

_KLINE_FIELD_ALIASES = {
    "date": "date",
    "datetime": "date",
    "time": "date",
    "timestamp": "date",
    "日期": "date",
    "时间": "date",
    "open": "open",
    "开盘": "open",
    "开盘价": "open",
    "high": "high",
    "最高": "high",
    "最高价": "high",
    "low": "low",
    "最低": "low",
    "最低价": "low",
    "close": "close",
    "收盘": "close",
    "收盘价": "close",
    "c": "close",
    "adjclose": "adj_close",
    "adjustedclose": "adj_close",
    "复权收盘价": "adj_close",
    "volume": "volume",
    "vol": "volume",
    "v": "volume",
    "成交量": "volume",
    "amount": "amount",
    "turnovervalue": "amount",
    "成交额": "amount",
    "turnover": "turnover",
    "turnoverrate": "turnover",
    "换手率": "turnover",
    "symbol": "symbol",
    "ticker": "symbol",
    "code": "symbol",
    "代码": "symbol",
    "股票代码": "symbol",
}

_ARTICLE_FIELD_ALIASES = {
    "title": "title",
    "headline": "title",
    "标题": "title",
    "summary": "summary",
    "content": "summary",
    "description": "summary",
    "摘要": "summary",
    "内容": "summary",
    "publishedat": "published_at",
    "publishdate": "published_at",
    "pubdate": "published_at",
    "pubtime": "published_at",
    "timepublished": "published_at",
    "发布时间": "published_at",
    "url": "url",
    "link": "url",
    "链接": "url",
    "source": "source",
    "publisher": "source",
    "来源": "source",
}

_CANONICAL_REQUIRED = {
    "market_raw_kline": ("schema_version", "records", "date_range", "columns", "data"),
    "market_indicators": ("schema_version", "indicator", "values"),
    "market_verified_snapshot": ("schema_version", "symbol", "latest_date"),
    "news_raw": ("schema_version", "articles"),
    "global_news_raw": ("schema_version", "articles"),
    "macro_raw": ("schema_version", "indicator"),
}


def canonicalize_payload(
    evidence_type: str,
    provider_id: str,
    method: str,
    payload: Mapping[str, Any] | None,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the canonical payload for a report-critical evidence type.

    Unknown evidence types and provider error payloads are returned unchanged.
    The function never mutates the input payload.
    """
    if not isinstance(payload, Mapping):
        return dict(payload or {})
    raw = dict(payload)
    if raw.get("error") or raw.get("withheld"):
        return raw

    if evidence_type == "market_raw_kline":
        return _canonical_kline(raw, params or {})
    if evidence_type == "market_indicators":
        return _canonical_indicators(raw, params or {})
    if evidence_type == "market_verified_snapshot":
        return _canonical_snapshot(raw, params or {})
    if evidence_type in {"news_raw", "global_news_raw"}:
        return _canonical_news(evidence_type, raw)
    if evidence_type == "macro_raw":
        return _canonical_macro(raw)
    return raw


_ENVELOPE_REQUIRED = {
    "financials_raw": ("statement_type", "freq", "csv"),
}

_ENVELOPE_PERIOD_METADATA = (
    "periods",
    "period_format",
    "row_count",
    "sort",
    "latest_data_date",
)


def envelope_warnings(
    evidence_type: str,
    payload: Mapping[str, Any] | None,
) -> list[str]:
    """Return non-blocking envelope contract warnings for non-canonical types.

    Financial statement payloads keep provider-specific row labels, but they
    must expose a minimal envelope so downstream tools can pick the latest
    period without guessing. These checks stay as warnings during the v1.0
    freeze.
    """
    if (
        not isinstance(payload, Mapping)
        or payload.get("error")
        or payload.get("withheld")
    ):
        return []
    required = _ENVELOPE_REQUIRED.get(evidence_type)
    if not required:
        return []
    warnings: list[str] = []
    for field in required:
        value = payload.get(field)
        if value is None or (isinstance(value, (str, list, dict)) and not value):
            warnings.append(
                get_i18n().t("providers.canonical.envelope_missing_field", field=field)
            )
    if evidence_type == "financials_raw" and payload.get("csv"):
        for field in _ENVELOPE_PERIOD_METADATA:
            if field not in payload:
                warnings.append(
                    get_i18n().t(
                        "providers.canonical.envelope_missing_period_metadata",
                        field=field,
                    )
                )
    return warnings


def canonical_schema_errors(
    evidence_type: str,
    payload: Mapping[str, Any] | None,
) -> list[str]:
    """Return human-readable contract violations for a canonical payload."""
    if not isinstance(payload, Mapping) or payload.get("error") or payload.get("withheld"):
        return []
    if evidence_type not in _CANONICAL_REQUIRED:
        return []

    errors: list[str] = []
    for field in _CANONICAL_REQUIRED[evidence_type]:
        if field not in payload:
            errors.append(
                get_i18n().t("providers.canonical.schema_missing_field", field=field)
            )

    if evidence_type == "market_raw_kline":
        rows = payload.get("data")
        if not isinstance(rows, list) or not rows:
            errors.append(get_i18n().t("providers.canonical.schema_kline_nonempty"))
        elif not any(row.get("close") is not None for row in rows):
            errors.append(get_i18n().t("providers.canonical.schema_kline_no_close"))
    elif evidence_type == "market_indicators":
        values = payload.get("values")
        if not isinstance(values, Mapping) or not values:
            errors.append(get_i18n().t("providers.canonical.schema_indicators_nonempty"))
    elif evidence_type == "market_verified_snapshot":
        if payload.get("price") is None and payload.get("close") is None:
            errors.append(get_i18n().t("providers.canonical.schema_snapshot_price"))
        if not payload.get("latest_date"):
            errors.append(get_i18n().t("providers.canonical.schema_snapshot_date"))
    elif evidence_type in {"news_raw", "global_news_raw"}:
        articles = payload.get("articles")
        if not isinstance(articles, list):
            errors.append(
                get_i18n().t(
                    "providers.canonical.schema_articles_list",
                    evidence_type=evidence_type,
                )
            )
    elif evidence_type == "macro_raw":
        data = payload.get("data")
        report = payload.get("report")
        if (not isinstance(data, list) or not data) and not isinstance(report, str):
            errors.append(get_i18n().t("providers.canonical.schema_macro"))
    return errors


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _norm_key(value: Any) -> str:
    return re.sub(r"[\s_\-]+", "", str(value or "").strip().casefold())


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return None if math.isnan(number) else number
    text = str(value).strip().replace(",", "").replace("%", "")
    if not text or text.casefold() in {
        "n/a",
        "na",
        "nan",
        "none",
        "null",
        "-",
        "--",
    }:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return None if math.isnan(number) else number


def _to_iso_date(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    for separator in ("T", " "):
        if separator in text:
            text = text.split(separator, 1)[0]
            break
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text


def _to_iso_datetime(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except ValueError:
        return text


def _rows_from_csv(csv_text: str) -> list[dict[str, Any]]:
    lines = [
        line
        for line in str(csv_text).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not lines:
        return []
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    rows: list[dict[str, Any]] = []
    for row in reader:
        if not isinstance(row, dict):
            continue
        cleaned: dict[str, Any] = {}
        for key, value in row.items():
            name = str(key or "").strip().lstrip("\ufeff")
            if not name:
                name = "date"
            cleaned[name] = value
        rows.append(cleaned)
    return rows


def _json_clone(value: Any) -> Any:
    """Best-effort JSON-native copy used for small provider-specific values."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


# ---------------------------------------------------------------------------
# market_raw_kline
# ---------------------------------------------------------------------------


def _canonical_kline(
    payload: dict[str, Any],
    params: Mapping[str, Any],
) -> dict[str, Any]:
    rows = _extract_kline_rows(payload)
    records: list[dict[str, Any]] = []
    for row in rows:
        canonical: dict[str, Any] = {}
        for key, value in row.items():
            field = _KLINE_FIELD_ALIASES.get(_norm_key(key))
            if field and field not in canonical:
                canonical[field] = value
        date_value = _to_iso_date(canonical.get("date"))
        if not date_value:
            continue
        record: dict[str, Any] = {"date": date_value}
        for field in (
            "open",
            "high",
            "low",
            "close",
            "adj_close",
            "volume",
            "amount",
            "turnover",
        ):
            if field in canonical:
                record[field] = _to_float(canonical[field])
        if canonical.get("symbol") not in (None, ""):
            record["symbol"] = str(canonical["symbol"])
        records.append(record)

    if not records:
        # Keep the original payload so a malformed provider response is still
        # visible to the schema warning and downstream diagnostics.
        return dict(payload)

    by_date = {record["date"]: record for record in records}
    records = [by_date[date] for date in sorted(by_date)]
    columns = [
        field
        for field in (
            "date",
            "open",
            "high",
            "low",
            "close",
            "adj_close",
            "volume",
            "amount",
            "turnover",
            "symbol",
        )
        if any(field in record for record in records)
    ]
    source = payload.get("source") or params.get("source") or ""
    return {
        "schema_version": SCHEMA_VERSION,
        "source": str(source),
        "records": len(records),
        "date_range": {
            "start": records[0]["date"] if records else None,
            "end": records[-1]["date"] if records else None,
        },
        "columns": columns,
        "data": records,
    }


def _extract_kline_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    for key in ("data", "records"):
        value = payload.get(key)
        if isinstance(value, list) and value and all(
            isinstance(item, Mapping) for item in value
        ):
            return [dict(item) for item in value]
    csv_value = payload.get("csv")
    if isinstance(csv_value, str):
        return _rows_from_csv(csv_value)
    return []


# ---------------------------------------------------------------------------
# market_indicators
# ---------------------------------------------------------------------------


def _canonical_indicators(
    payload: dict[str, Any],
    params: Mapping[str, Any],
) -> dict[str, Any]:
    values = _extract_indicator_values(payload.get("values"))
    if not values:
        return dict(payload)
    as_of_date = _to_iso_date(payload.get("as_of_date"))
    if not as_of_date or as_of_date.casefold() == "auto":
        as_of_date = _to_iso_date(params.get("as_of_date"))
    return {
        "schema_version": SCHEMA_VERSION,
        "indicator": str(payload.get("indicator") or ""),
        "config": _json_clone(payload.get("config") or {}),
        "description": str(payload.get("description") or ""),
        "as_of_date": as_of_date,
        "look_back_days": payload.get("look_back_days"),
        "values": values,
    }


def _extract_indicator_values(value: Any) -> dict[str, float | None]:
    pairs: list[tuple[Any, Any]] = []
    if isinstance(value, Mapping):
        pairs = list(value.items())
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, Mapping):
                pairs.append(
                    (
                        item.get("date")
                        or item.get("datetime")
                        or item.get("period"),
                        item.get("value"),
                    )
                )
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                pairs.append((item[0], item[1]))
            elif isinstance(item, str) and ":" in item:
                key, raw = item.split(":", 1)
                pairs.append((key, raw))
    elif isinstance(value, str):
        for line in value.splitlines():
            if ":" in line:
                key, raw = line.split(":", 1)
                pairs.append((key, raw))

    result: dict[str, float | None] = {}
    for key, raw in pairs:
        date_value = _to_iso_date(key)
        if not date_value:
            continue
        result[date_value] = _to_float(raw)
    return dict(sorted(result.items()))


# ---------------------------------------------------------------------------
# market_verified_snapshot
# ---------------------------------------------------------------------------


def _canonical_snapshot(
    payload: dict[str, Any],
    params: Mapping[str, Any],
) -> dict[str, Any]:
    data = dict(payload)
    snapshot_text = data.get("snapshot")
    if isinstance(snapshot_text, str):
        data.update(_parse_snapshot_text(snapshot_text))

    indicators = data.get("indicators")
    normalized_indicators: dict[str, float | None] = {}
    if isinstance(indicators, Mapping):
        normalized_indicators = {
            str(key): _to_float(value) for key, value in indicators.items()
        }
    elif isinstance(indicators, list):
        for item in indicators:
            if isinstance(item, Mapping):
                name = item.get("name") or item.get("indicator")
                if name:
                    normalized_indicators[str(name)] = _to_float(item.get("value"))

    recent_closes = data.get("recent_closes")
    normalized_recent: dict[str, float | None] = {}
    if isinstance(recent_closes, Mapping):
        for key, value in recent_closes.items():
            date_value = _to_iso_date(key)
            if date_value:
                normalized_recent[date_value] = _to_float(value)
        normalized_recent = dict(sorted(normalized_recent.items()))

    close_value = _to_float(data.get("close"))
    if close_value is None and normalized_recent:
        close_value = list(normalized_recent.values())[-1]
    price_value = _to_float(data.get("price"))
    if close_value is None:
        close_value = price_value
    if price_value is None:
        price_value = close_value

    prev_close = _to_float(data.get("prev_close"))
    if prev_close is None and len(normalized_recent) >= 2:
        prev_close = list(normalized_recent.values())[-2]

    pct_change = _to_float(data.get("pct_change"))
    if (
        pct_change is None
        and prev_close not in (None, 0)
        and close_value is not None
    ):
        pct_change = (close_value - prev_close) / prev_close * 100
    elif pct_change is None and len(normalized_recent) >= 2:
        first = list(normalized_recent.values())[-2]
        last = list(normalized_recent.values())[-1]
        if first not in (None, 0) and last is not None:
            pct_change = (last - first) / first * 100

    latest_date = _to_iso_date(
        data.get("latest_date") or params.get("as_of_date")
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "symbol": str(data.get("symbol") or params.get("ticker") or ""),
        "name": str(data.get("name") or ""),
        "as_of_date": _to_iso_date(params.get("as_of_date") or data.get("as_of_date")),
        "latest_date": latest_date,
        "price": price_value,
        "open": _to_float(data.get("open")),
        "high": _to_float(data.get("high")),
        "low": _to_float(data.get("low")),
        "close": close_value,
        "prev_close": prev_close,
        "pct_change": pct_change,
        "change": _to_float(data.get("change")),
        "volume": _to_float(data.get("volume")),
        "amount": _to_float(data.get("amount")),
        "indicators": normalized_indicators,
        "recent_closes": normalized_recent,
    }


def _parse_snapshot_text(text: str) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    match = re.search(r"Latest trading row used:\s*(\d{4}-\d{2}-\d{2})", text)
    if match:
        parsed["latest_date"] = match.group(1)
    for label in ("Open", "High", "Low", "Close", "Volume"):
        match = re.search(rf"\|\s*{label}\s*\|\s*([^|]+)\|", text)
        if match:
            parsed[label.lower()] = _to_float(match.group(1))
    if "close" in parsed:
        parsed["price"] = parsed["close"]
    return parsed


# ---------------------------------------------------------------------------
# news_raw / global_news_raw
# ---------------------------------------------------------------------------


def _canonical_news(evidence_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    articles = payload.get("articles")
    if not isinstance(articles, list):
        return payload

    canonical_articles: list[dict[str, str]] = []
    for article in articles:
        if not isinstance(article, Mapping):
            continue
        mapped: dict[str, Any] = {}
        for key, value in article.items():
            field = _ARTICLE_FIELD_ALIASES.get(_norm_key(key))
            if field and field not in mapped:
                mapped[field] = value
        title = str(mapped.get("title") or "").strip()
        summary = str(mapped.get("summary") or "").strip()
        if not title and not summary:
            continue
        canonical_articles.append(
            {
                "title": title,
                "summary": summary,
                "published_at": _to_iso_datetime(mapped.get("published_at")),
                "url": str(mapped.get("url") or ""),
                "source": str(mapped.get("source") or ""),
            }
        )

    if not canonical_articles and articles:
        return dict(payload)

    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "articles": canonical_articles,
    }
    symbol = payload.get("symbol") or payload.get("canonical") or payload.get("resolved")
    if symbol:
        result["symbol"] = str(symbol)
    if evidence_type == "global_news_raw":
        if "queries" in payload:
            result["queries"] = list(payload.get("queries") or [])
        if "topics" in payload:
            result["topics"] = payload.get("topics")
    if "sources_tried" in payload:
        result["sources_tried"] = payload.get("sources_tried")
    return result


# ---------------------------------------------------------------------------
# macro_raw
# ---------------------------------------------------------------------------


def _canonical_macro(payload: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    raw_data = payload.get("data")
    if isinstance(raw_data, list):
        rows = [_canonical_macro_row(row) for row in raw_data if isinstance(row, Mapping)]
        rows = [row for row in rows if row.get("date") is not None]
        rows.sort(key=lambda row: _macro_sort_key(row.get("date")))

    report = payload.get("report")
    if not rows and isinstance(report, str):
        rows = _parse_fred_report(report)
    if not rows and not isinstance(report, str):
        return dict(payload)

    latest_data_date = (
        payload.get("latest_data_date")
        or (rows[-1]["date"] if rows else None)
    )
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "indicator": str(payload.get("indicator") or ""),
        "name": str(payload.get("name") or _fred_name(payload.get("report")) or ""),
        "description": str(payload.get("description") or ""),
        "as_of_date": _to_iso_date(payload.get("as_of_date")),
        "latest_data_date": latest_data_date,
        "look_back_days": payload.get("look_back_days"),
        "data": rows,
    }
    if isinstance(report, str):
        result["report"] = report
    for key in ("unit", "units", "frequency", "currency", "failed_indicators"):
        if key in payload:
            result[key] = payload.get(key)
    return result


def _canonical_macro_row(row: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in row.items():
        norm = _norm_key(key)
        if norm in {
            "date",
            "period",
            "time",
            "quarter",
            "month",
            "year",
            "时间",
            "日期",
            "月份",
            "季度",
        } or "date" in norm:
            result["date"] = value
        else:
            number = _to_float(value)
            result[str(key)] = number if number is not None else value
    return result


def _macro_sort_key(value: Any) -> tuple[int, int, int]:
    text = str(value or "")
    match = re.match(r"(\d{4})年(\d{1,2})月份?", text)
    if match:
        return (int(match.group(1)), int(match.group(2)), 0)
    match = re.match(r"(\d{4})年第?(\d{1,2})(?:-(\d{1,2}))?季度", text)
    if match:
        quarter = int(match.group(2))
        if match.group(3):
            quarter = int(match.group(3))
        return (int(match.group(1)), quarter * 3, 0)
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    return (9999, 99, 99)


def _parse_fred_report(report: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in report.splitlines():
        match = re.match(r"\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*([^|]+)\|", line)
        if match:
            rows.append(
                {
                    "date": match.group(1),
                    "value": _to_float(match.group(2)),
                }
            )
    return rows


def _fred_name(report: Any) -> str:
    match = re.search(r"## FRED:\s*(.+?)\s*\(", str(report or ""))
    return match.group(1) if match else ""
