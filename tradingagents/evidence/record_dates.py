"""记录列表证据的日期键识别、排序与范围推导（tools / indexer 共用）。

证据 raw 文件不可变：本模块只提供**读取时**的排序与日期范围推导，
不改写落盘文件，也不修改调用方传入的原始列表对象。

日期键候选集中在此，tools.py 与 indexer.py 共用同一份表，避免两处不一致。
"""

from __future__ import annotations

import re
from typing import Any

# 按优先级排列（小写形式）；保留 akshare 现有高优先级列，并补充 yfinance 常见列名。
RECORD_DATE_KEYS: tuple[str, ...] = (
    "报告日期",
    "报告期",
    "report_date",
    "截至日期",
    "截止日期",
    "数据日期",
    "公告日期",
    "announce_date",
    "变动日期",
    "变动期间",
    "change_date",
    "start date",
    "start_date",
    "transaction date",
    "file date",
    "published_at",
    "publish_date",
    "date",
    "日期",
    "time",
    "时间",
    "timestamp",
    "datetime",
    "trade_date",
    "period",
)

# 供 _TIME_SERIES_KEYS 等既有集合复用，保持向后兼容。
TIME_SERIES_KEYS: frozenset[str] = frozenset(RECORD_DATE_KEYS)

_DATE_RE = re.compile(r"(\d{4})[-/]?(\d{2})[-/]?(\d{2})")


def record_date_key(rows: list[dict[str, Any]]) -> str:
    """返回记录列表用于排序的日期键（原始拼写）；无日期键返回空串。"""
    if not rows:
        return ""
    keys = {str(key).strip().casefold(): str(key) for key in rows[0]}
    for candidate in RECORD_DATE_KEYS:
        key = keys.get(candidate)
        if key is not None:
            return key
    return ""


def normalize_date(value: Any) -> str | None:
    """把日期值归一为 ``YYYYMMDD`` 用于排序/比较；无法解析返回 ``None``。"""
    match = _DATE_RE.search(str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    if not (1 <= int(month) <= 12 and 1 <= int(day) <= 31):
        return None
    return f"{year}{month}{day}"


def is_time_series_records(rows: list[dict[str, Any]]) -> bool:
    """记录列表是否带有可识别的日期列。"""
    return bool(record_date_key(rows))


def sorted_records_desc(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按日期降序返回新列表（最新在前）；无日期键/日期不可解析时保持原序。

    同日期的记录保持原有相对顺序（稳定排序）。不修改原始列表对象。
    """
    date_key = record_date_key(rows)
    if not date_key:
        return list(rows)
    dated: list[tuple[str, int]] = []
    for index, row in enumerate(rows):
        key = normalize_date(row.get(date_key))
        if key is None:
            return list(rows)
        dated.append((key, index))
    ordered = sorted(dated, key=lambda item: item[0], reverse=True)
    return [rows[index] for _, index in ordered]


def records_date_span(
    rows: list[dict[str, Any]],
) -> tuple[str, str, Any, Any] | None:
    """返回 ``(归一起日, 归一止日, 原始起日, 原始止日)``；无日期键返回 ``None``。"""
    date_key = record_date_key(rows)
    if not date_key:
        return None
    dated: list[tuple[str, Any]] = []
    for row in rows:
        key = normalize_date(row.get(date_key))
        if key is None:
            return None
        dated.append((key, row.get(date_key)))
    if not dated:
        return None
    dated.sort(key=lambda item: item[0])
    return dated[0][0], dated[-1][0], dated[0][1], dated[-1][1]


def records_date_range(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """返回记录列表的日期范围 ``{"start_date": .., "end_date": ..}``。"""
    span = records_date_span(rows)
    if span is None:
        return None
    return {"start_date": span[2], "end_date": span[3]}


def sort_payload_record_lists(payload: dict[str, Any]) -> dict[str, Any]:
    """返回 payload 浅拷贝，其中顶层记录列表按日期降序排列（不改原对象）。"""
    result = dict(payload)
    for key, value in payload.items():
        if (
            isinstance(value, list)
            and value
            and all(isinstance(item, dict) for item in value[:5])
        ):
            result[key] = sorted_records_desc(value)
    return result
