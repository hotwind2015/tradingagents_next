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
    "报告日",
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

_DATE_RE = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_CN_DATE_RE = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月(?:(\d{1,2})[日号]?)?")
_COMPACT_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_YEAR_MONTH_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})$")
_QUARTER_RE = re.compile(
    r"^(?<!\d)(\d{4})\s*(?:[Qq]\s*([1-4])|年第?([一二三四1-4])季度?)\s*$"
)
_COMPACT_QUARTER_RE = re.compile(r"^(\d{4})[Qq]([1-4])$")
_CN_DIGIT_QUARTER = {"一": 1, "二": 2, "三": 3, "四": 4}
_QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
# 累计季度（如「2026年第1-3季度」「2026年第1至3季度」「2026年1到3季度」）：
# 取结束季度 M 的期末日期，例如 第1-3季度 -> 2026-09-30。
_CUMULATIVE_QUARTER_RE = re.compile(
    r"^(?<!\d)(\d{4})\s*年?\s*第?\s*([一二三四1-4])\s*"
    r"[-~—–至到]\s*([一二三四1-4])\s*季度?\s*$"
)
_COMPACT_CUMULATIVE_QUARTER_RE = re.compile(
    r"^(\d{4})\s*[Qq]\s*([1-4])\s*[-~—–至到]\s*[Qq]?\s*([1-4])$"
)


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


# 截至/截止/截止到 等前缀只是描述性限定，不影响日期本身。
_DATE_PREFIX_RE = re.compile(r"^\s*(?:截至|截止到|截止至|截止)\s*")
# 累计后缀只是口径描述，不影响日期本身（如「2026年1-9月累计」）。
_DATE_SUFFIX_RE = re.compile(r"\s*(?:累计|合计|小计)\s*$")
_CN_MONTH_DIGIT = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
    "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12,
}
# 标准财报期标签：一季报 / 三季报 / 中报 / 半年报 / 年报 / 半年度。
_REPORT_PERIOD_RE = re.compile(
    r"^(?<!\d)(\d{4})\s*年?\s*(一季报|三季报|中报|半年报|年报|半年度|第三季度报告)\s*$"
)
_REPORT_PERIOD_END = {
    "一季报": (3, 31),
    "三季报": (9, 30),
    "中报": (6, 30),
    "半年报": (6, 30),
    "半年度": (6, 30),
    "年报": (12, 31),
    "第三季度报告": (9, 30),
}
# 跨月区间：1-9月 / 1至9月 / 1~9月（含中文数字）。
_CN_RANGE_MONTH_RE = re.compile(
    r"^(?<!\d)(\d{4})\s*年?\s*"
    r"([一二三四五六七八九十]{1,2}|\d{1,2})\s*[-~—–至到]\s*"
    r"([一二三四五六七八九十]{1,2}|\d{1,2})\s*月\s*$"
)
_CN_HALF_YEAR_RE = re.compile(
    r"^(?<!\d)(\d{4})\s*年\s*上半年\s*$"
)
# 季度口径的「前三季度」：2026年前三季度 -> 2026-09-30。
_CN_FIRST_N_QUARTERS_RE = re.compile(
    r"^(?<!\d)(\d{4})\s*年\s*前三季度\s*$"
)
# 年度 / 年份（单独）：2026年度 / 2026年 -> 年末（精度 6）。
_CN_YEAR_RE = re.compile(r"^(?<!\d)(\d{4})\s*年(?:度)?\s*$")


def _strip_date_prefix(value: Any) -> str:
    raw = str(value or "").strip()
    raw = _DATE_PREFIX_RE.sub("", raw).strip()
    raw = _DATE_SUFFIX_RE.sub("", raw).strip()
    return raw


def _parse_date_parts(value: Any) -> tuple[int, int, int, int] | None:
    """Parse common Chinese/ISO date spellings.

    Returns ``(year, month, day, precision)`` where precision is 8 for a full
    date and 6 for a year-month value (day defaults to 1). Supports
    ``YYYY-MM-DD`` / ``YYYY/MM/DD`` / ``YYYY.MM.DD`` / ISO timestamps,
    ``YYYYMMDD``, ``YYYY年M月D日``, ``YYYY年M月`` / ``YYYY年M月份``,
    ``YYYY-MM`` / ``YYYY/M`` / ``YYYY.M`` and quarters (``2026Q3`` or
    ``2026年第三季度`` mapped to quarter end). Descriptive prefixes such as
    ``截至`` / ``截止到`` are ignored.
    """
    raw = _strip_date_prefix(value)
    if not raw:
        return None
    # 标准财报期标签：2026三季报 / 2026年一季报 / 2026中报 / 2026年报 / 2026年半年度
    report_period = _REPORT_PERIOD_RE.match(raw)
    if report_period:
        year = int(report_period.group(1))
        month, day = _REPORT_PERIOD_END[report_period.group(2)]
        return year, month, day, 8
    # 「前三季度」/「上半年」/「1-9月」/「1至9月」等跨月区间：取区间止月期末。
    first_n_quarters = _CN_FIRST_N_QUARTERS_RE.match(raw)
    if first_n_quarters:
        return int(first_n_quarters.group(1)), 9, 30, 8
    half_year = _CN_HALF_YEAR_RE.match(raw)
    if half_year:
        return int(half_year.group(1)), 6, 30, 8
    range_month = _CN_RANGE_MONTH_RE.match(raw)
    if range_month:
        end_text = range_month.group(3)
        end_month = _CN_MONTH_DIGIT.get(end_text) or int(end_text)
        if 1 <= end_month <= 12:
            day = 31 if end_month in (1, 3, 5, 7, 8, 10, 12) else (
                28 if end_month == 2 else 30
            )
            return int(range_month.group(1)), end_month, day, 8
    # 年度 / 年份（单独）：2026年度 / 2026年 -> 年末（精度 6）
    year_only = _CN_YEAR_RE.match(raw)
    if year_only:
        return int(year_only.group(1)), 12, 31, 6
    # 累计季度优先于单季度：如「2026年第1-3季度」「2026年第1至3季度」
    # 「2026年1到3季度」「2026Q1-Q3」，取结束季度 M 的期末日期。
    cumulative_match = _CUMULATIVE_QUARTER_RE.match(raw) or (
        _COMPACT_CUMULATIVE_QUARTER_RE.match(raw)
    )
    if cumulative_match:
        groups = cumulative_match.groups()
        year = int(groups[0])
        end_text = groups[2]
        end_quarter = int(_CN_DIGIT_QUARTER.get(end_text, end_text))
        month, day = _QUARTER_END[end_quarter]
        return year, month, day, 8
    quarter_match = _QUARTER_RE.match(raw) or _COMPACT_QUARTER_RE.match(raw)
    if quarter_match:
        groups = quarter_match.groups()
        year = int(groups[0])
        quarter_text = groups[1] if len(groups) > 1 and groups[1] else groups[-1]
        quarter = int(_CN_DIGIT_QUARTER.get(quarter_text, quarter_text))
        month, day = _QUARTER_END[quarter]
        return year, month, day, 8
    year_month = _YEAR_MONTH_RE.match(raw)
    if year_month:
        year, month = int(year_month.group(1)), int(year_month.group(2))
        if 1 <= month <= 12:
            return year, month, 1, 6
        return None
    compact = _COMPACT_DATE_RE.match(raw)
    if compact:
        year, month, day = (int(part) for part in compact.groups())
        if 1 <= month <= 12 and 1 <= day <= 31:
            return year, month, day, 8
        return None
    match = _DATE_RE.search(raw)
    if match:
        year, month, day = (int(part) for part in match.groups())
        if 1 <= month <= 12 and 1 <= day <= 31:
            return year, month, day, 8
        return None
    cn_match = _CN_DATE_RE.search(raw)
    if cn_match:
        year = int(cn_match.group(1))
        month = int(cn_match.group(2))
        day_text = cn_match.group(3)
        day = int(day_text) if day_text else 1
        if 1 <= month <= 12 and 1 <= day <= 31:
            return year, month, day, 8 if day_text else 6
        return None
    # 中文数字月份：2026年九月 / 2026年12月份（数字月份已由 _CN_DATE_RE 覆盖）
    cn_month = re.search(
        r"(?<!\d)(\d{4})\s*年\s*([一二三四五六七八九十]{1,2})\s*月",
        raw,
    )
    if cn_month:
        month_text = cn_month.group(2)
        month = _CN_MONTH_DIGIT.get(month_text)
        if month and 1 <= month <= 12:
            day_match = re.search(
                r"(?<!\d)\d{1,2}[日号]", raw[cn_month.end():]
            )
            day = int(re.match(r"\d{1,2}", day_match.group(0)).group(0)) if day_match else 1
            if 1 <= day <= 31:
                return int(cn_month.group(1)), month, day, 8 if day_match else 6
    return None


def normalize_date(value: Any) -> str | None:
    """把日期值归一为 ``YYYYMMDD`` 用于排序/比较；无法解析返回 ``None``。

    仅到年月精度的值把日补为 ``01``；季度映射到期末日期。
    """
    parts = _parse_date_parts(value)
    if parts is None:
        return None
    year, month, day, _precision = parts
    return f"{year:04d}{month:02d}{day:02d}"


def date_precision(value: Any) -> int | None:
    """Return 8 for day precision, 6 for year-month precision, else None."""
    parts = _parse_date_parts(value)
    return parts[3] if parts is not None else None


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
