"""结构化数据引用与确定性校验。

分析师在 narrative 之外输出 ``data_refs``，每条引用记录一个关键数值及其
单位、期间、口径和证据来源。本模块只做可由代码稳定判断的检查：结构是否
合法、证据 ID 是否存在、数值是否能在引用的证据中找到。语义判断仍由角色
和 PM 审核负责。
"""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import yaml

from tradingagents.evidence.derived_refs import (
    REASON_BASIS_MISMATCH,
    REASON_DIMENSION_MISMATCH,
    REASON_FORMULA_INVALID,
    REASON_INPUT_MISSING,
    REASON_PERIOD_MISMATCH,
    REASON_PRECISION_UNVERIFIED,
    REASON_UNIT_MISMATCH,
    REASON_UNKNOWN_UNIT,
    REASON_VALUE_MISMATCH,
    evaluate_derived_ref,
    parse_derived_spec,
    period_key,
    unit_spec,
)
from tradingagents.evidence.record_dates import (
    RECORD_DATE_KEYS,
    date_precision,
    normalize_date,
    record_date_key,
    records_date_span,
    sort_payload_record_lists,
)
from tradingagents.utils import get_i18n

logger = logging.getLogger(__name__)

_NUMBER_PATTERN = re.compile(
    r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
)
_PATH_TOKEN_PATTERN = re.compile(
    r"([^.[\]]+)|\[\s*(?:'([^']*)'|\"([^\"]*)\"|([^\]]+))\s*\]"
)
_CSV_RECORDS_CACHE: dict[str, list[dict[str, Any]]] = {}
_MAPPING_QUOTE_PATTERN = re.compile(
    r"^\s*(?P<container>[A-Za-z_][A-Za-z0-9_.]*)?\s*"
    r"\[\s*['\"]?(?P<key>[^\]'\"]+)['\"]?\s*\]\s*[:=]\s*"
    r"(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)\s*$"
)
_DOTTED_MAPPING_QUOTE_PATTERN = re.compile(
    r"^\s*(?P<container>[A-Za-z_][A-Za-z0-9_.]*)\.(?P<key>[^.\[\]\s]+)\s*"
    r"[:=]\s*(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)\s*$"
)
_JSON_FIELD_QUOTE_PATTERN = re.compile(
    r"^\s*['\"]?(?P<key>[^'\"]+)['\"]?\s*[:=]\s*(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)\s*$"
)
_JSON_PAIR_QUOTE_PATTERN = re.compile(
    r'"([^"]+)"\s*:\s*("(?:[^"\\]|\\.)*"|[-+]?\d[\d,]*(?:\.\d+)?)'
)
_UNIT_MULTIPLIERS = {
    "元": 1.0,
    "cny": 1.0,
    "rmb": 1.0,
    "usd": 1.0,
    "usd million": 1e6,
    "million usd": 1e6,
    "usd mn": 1e6,
    "usd billion": 1e9,
    "billion usd": 1e9,
    "usd bn": 1e9,
    "billion cny": 1e9,
    "cny billion": 1e9,
    "billion rmb": 1e9,
    "rmb billion": 1e9,
    "10k tons": 1e4,
    "10k tonnes": 1e4,
    "万吨": 1e4,
    "ktons": 1e3,
    "tons": 1.0,
    "tonnes": 1.0,
    "吨": 1.0,
    "千元": 1e3,
    "万元": 1e4,
    "万": 1e4,
    "百万元": 1e6,
    "million cny": 1e6,
    "million rmb": 1e6,
    "cny million": 1e6,
    "cny mn": 1e6,
    "rmb million": 1e6,
    "rmb mn": 1e6,
    "亿元": 1e8,
    "亿": 1e8,
    "十亿元": 1e9,
    "十亿": 1e9,
    "shares": 1.0,
    "股": 1.0,
    "千股": 1e3,
    "万股": 1e4,
    "亿股": 1e8,
    "million shares": 1e6,
    "百万股": 1e6,
    "billion shares": 1e9,
    "十亿股": 1e9,
}
_NON_NUMERIC_UNITS = {
    "date",
    "month",
    "year",
    "quarter",
    "日期",
    "年月",
    "年月日",
    "年度",
    "月份",
    "年",
    "季度",
    "boolean",
    "bool",
    "yyyymmdd",
    "yyyymm",
    "yyyymmddhhmmss",
    "iso8601",
}


def _raw_unit_key(unit: Any) -> str:
    """Normalize a unit label, ignoring parenthetical hints and separators."""
    text = re.sub(r"[（(][^）)]*[）)]", "", str(unit or "")).strip().casefold()
    return re.sub(r"[\s_\-]+", "", text)


# 同一“百分点”单位的字面写法：中文 百分点 / 个百分点，英文 percentage points / pp。
_PERCENTAGE_POINT_UNIT_ALIASES = {"百分点", "个百分点", "percentagepoints", "pp"}


# Corrections and dimensions are populated from ``config/validation/units.yaml``.
# Missing or invalid config simply leaves the built-in constants in effect.
_UNIT_CORRECTIONS: dict[str, str] = {}
_UNIT_DIMENSIONS: dict[str, str] = {}
_METRIC_DIMENSION_HINTS: dict[str, tuple[str, ...]] = {}

_SUGGESTION_EXAMPLES = {
    "amount": "亿元 / 万元 / 元 / 亿美元 / USD million",
    "quantity": "shares / 股 / 万股 / 吨",
    "ratio": "% / 倍 / ratio",
    "period": "日期 / 年 / 季度 / quarter",
    "count": "条 / 个 / 笔 / count",
    "area": "平方米 / 万平方米 / 亿平方米 / 平方公里",
    "price": "price / 点 / index",
    "flag": "boolean",
}


def _unit_key(unit: Any) -> str:
    """Normalize a unit label and apply configured corrections."""
    key = _raw_unit_key(unit)
    # Currency prefix "$" is a label spelling, not a different unit:
    # "$ billion" == "USD billion" == "billion"; "$/share" == "USD/share" ==
    # "per share"; "$ million per quarter" == "USD million per quarter".
    # Only the currency marker is rewritten; the scale (million/billion) and
    # the rest of the label are preserved so a wrong scale is still rejected.
    # "US$" / "us$" is the same US-dollar marker; "HK$" stays its own currency.
    if key.startswith("us$"):
        key = "usd" + key[3:]
    elif key.startswith("$"):
        key = "usd" + key[1:]
    key = _UNIT_CORRECTIONS.get(key, key)
    # 百分点 / 个百分点 / percentage points / pp 描述同一“百分点”单位，
    # 仅做字面等价，不参与与 % 的比率换算。
    if key in _PERCENTAGE_POINT_UNIT_ALIASES:
        return "百分点"
    return key


def units_config_path() -> Path:
    """Return the package-relative path of the units configuration file."""
    return Path(__file__).resolve().parents[2] / "config" / "validation" / "units.yaml"


def _load_units_config(path: Path | None = None) -> None:
    """Merge ``units.yaml`` into the built-in unit tables.

    The loader is intentionally addition-only: an invalid or missing file must
    not change existing behavior, so failures only produce a warning.
    """
    config_path = Path(path) if path is not None else units_config_path()
    if not config_path.is_file():
        return
    try:
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001 - config problems must not break runs
        logger.warning(
            get_i18n().t(
                "evidence.logs.units_config_load_failed",
                path=config_path,
                error=exc,
            )
        )
        return
    if not isinstance(data, dict):
        logger.warning(
            get_i18n().t(
                "evidence.logs.units_config_mapping", path=config_path
            )
        )
        return

    corrections = data.get("corrections") or {}
    if isinstance(corrections, dict):
        for source, target in corrections.items():
            source_key = _raw_unit_key(source)
            target_key = _raw_unit_key(target)
            if source_key and target_key:
                _UNIT_CORRECTIONS[source_key] = target_key

    dimensions = data.get("dimensions") or {}
    if isinstance(dimensions, dict):
        for dimension, spec in dimensions.items():
            if not isinstance(spec, dict):
                continue
            units = spec.get("units") or []
            if isinstance(units, dict):
                items = list(units.items())
            elif isinstance(units, (list, tuple)):
                items = [(unit, None) for unit in units]
            else:
                continue
            for unit, multiplier in items:
                key = _raw_unit_key(unit)
                if not key:
                    continue
                _UNIT_DIMENSIONS.setdefault(key, str(dimension))
                if multiplier is None:
                    _UNITLESS_UNITS.add(str(unit))
                else:
                    try:
                        _UNIT_MULTIPLIERS[str(unit)] = float(multiplier)
                    except (TypeError, ValueError):
                        continue

    hints = data.get("metric_hints") or {}
    if isinstance(hints, dict):
        for dimension, values in hints.items():
            if not isinstance(values, (list, tuple)):
                continue
            _METRIC_DIMENSION_HINTS[str(dimension)] = tuple(
                str(value).casefold() for value in values
            )


def unit_dimension(unit: Any) -> str:
    """Return the configured dimension for a unit (empty when unknown)."""
    key = _unit_key(unit)
    return _UNIT_DIMENSIONS.get(key) or _BUILTIN_DIMENSIONS.get(key, "")


def _infer_metric_dimension(metric: Any, basis: Any = "") -> str:
    haystack = f"{metric or ''} {basis or ''}".casefold()
    for dimension, hints in _METRIC_DIMENSION_HINTS.items():
        if any(hint and hint in haystack for hint in hints):
            return dimension
    return ""


# Minimal fallback when config/validation/units.yaml is unavailable. Keys are
# already normalized by ``_unit_key``. The YAML file is the source of truth for
# the full unit list; do not mirror every configured unit here.
_BUILTIN_DIMENSIONS = {
    "元": "amount",
    "cny": "amount",
    "rmb": "amount",
    "usd": "amount",
    "千元": "amount",
    "万元": "amount",
    "万": "amount",
    "百万元": "amount",
    "millioncny": "amount",
    "cnymillion": "amount",
    "cnymn": "amount",
    "rmbmillion": "amount",
    "rmbmn": "amount",
    "usdmillion": "amount",
    "millionusd": "amount",
    "usdmn": "amount",
    "亿元": "amount",
    "亿": "amount",
    "十亿元": "amount",
    "十亿": "amount",
    "billioncny": "amount",
    "cnybillion": "amount",
    "billionrmb": "amount",
    "rmbbillion": "amount",
    "usdbillion": "amount",
    "billionusd": "amount",
    "usdbn": "amount",
}


_UNITLESS_UNITS = {
    "%",
    "％",
    "percent",
    "percentage",
    "pct",
    "倍",
    "x",
    "ratio",
    "ratios",
    "times",
    "multiple",
    "multiples",
    "dimensionless",
    "无量纲",
    "index",
    "price",
    "点",
    "bps",
    "count",
    "counts",
    "number",
    "items",
    "条",
    "个",
    "笔",
    "subreddits",
    "subreddit",
    "articles",
    "article",
    "posts",
    "post",
    "messages",
    "message",
    "records",
}
_UNITLESS_KEYS = {_unit_key(key) for key in _UNITLESS_UNITS}

# Merge config/validation/units.yaml once at import, then rebuild the derived
# lookup tables so configured units are recognized everywhere.
_load_units_config()
_UNIT_MULTIPLIER_KEYS = {
    _unit_key(key): value for key, value in _UNIT_MULTIPLIERS.items()
}
_NON_NUMERIC_KEYS = {_unit_key(key) for key in _NON_NUMERIC_UNITS}
_UNITLESS_KEYS = {_unit_key(key) for key in _UNITLESS_UNITS}


def _require_text(item: Mapping[str, Any], key: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            get_i18n().t("evidence.errors.missing_text", field=key)
        )
    return value.strip()


def _parse_number(value: Any) -> float:
    if isinstance(value, bool) or value is None:
        raise ValueError(get_i18n().t("evidence.errors.value_not_numeric"))
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("%", "")
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(
                get_i18n().t(
                    "evidence.errors.value_single_number", value=value
                )
            ) from exc
    raise ValueError(get_i18n().t("evidence.errors.value_not_numeric"))


def _coerce_optional_text(value: Any) -> str:
    """Coerce descriptive data_ref fields to text instead of failing the role."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return json.dumps(value, ensure_ascii=False, default=str)


def _coerce_inputs(value: Any) -> list[str]:
    """Accept strings, mappings or lists and normalise them to a string list."""
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, Mapping):
        return [json.dumps(value, ensure_ascii=False, default=str)]
    if isinstance(value, (list, tuple)):
        items: list[str] = []
        for item in value:
            text = _coerce_optional_text(item)
            if text:
                items.append(text)
        return items
    text = _coerce_optional_text(value)
    return [text] if text else []


def normalize_data_refs(
    raw_refs: Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Validate and normalize ``data_refs`` entries from an analyst output."""
    if raw_refs is None:
        return []
    if not isinstance(raw_refs, (list, tuple)):
        raise ValueError(get_i18n().t("evidence.errors.must_be_list"))

    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw_refs, start=1):
        if not isinstance(item, Mapping):
            raise ValueError(get_i18n().t("evidence.errors.entries_objects"))

        ref_id = str(item.get("ref_id") or f"dr-{index:04d}").strip()
        if not ref_id:
            raise ValueError(get_i18n().t("evidence.errors.ref_id_empty"))
        if ref_id in seen_ids:
            raise ValueError(
                get_i18n().t("evidence.errors.duplicate_ref_id", ref_id=ref_id)
            )
        seen_ids.add(ref_id)

        metric = _require_text(item, "metric")
        unit = _require_text(item, "unit")
        period = _require_text(item, "period")
        basis = _require_text(item, "basis")
        value = _parse_number(item.get("value"))

        evidence_ids = item.get("evidence_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids or not all(
            isinstance(evidence_id, str) and evidence_id.strip()
            for evidence_id in evidence_ids
        ):
            raise ValueError(
                get_i18n().t(
                    "evidence.errors.evidence_ids_required", ref_id=ref_id
                )
            )

        quote = item.get("quote")
        source_path = item.get("source_path")
        formula = item.get("formula")
        inputs = item.get("inputs")
        note = item.get("note")
        normalized_quote = _coerce_optional_text(quote)
        normalized_source_path = _coerce_optional_text(source_path)
        normalized_formula = _coerce_optional_text(formula)
        normalized_inputs = _coerce_inputs(inputs)
        normalized_note = _coerce_optional_text(note)

        normalized.append(
            {
                "ref_id": ref_id,
                "metric": metric,
                "value": value,
                "unit": unit,
                "period": period,
                "basis": basis,
                "evidence_ids": [evidence_id.strip() for evidence_id in evidence_ids],
                "quote": normalized_quote,
                "source_path": normalized_source_path,
                "formula": normalized_formula,
                "inputs": normalized_inputs,
                "note": normalized_note,
            }
        )

    return normalized


def _normalize_quote(text: str) -> str:
    return re.sub(r"[\s,，\"'“”‘’：:=（）()\[\]{}]+", "", text or "").casefold()


def _format_verbatim_number(value: float) -> str:
    """Format a number without truncating significant digits."""
    text = repr(float(value))
    if "e" in text or "E" in text:
        text = f"{value:.10f}".rstrip("0").rstrip(".")
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _value_verbatim_in_quote(value: float, quote: str) -> bool:
    """Whether ``value`` appears literally in the quote text.

    The number must be a standalone token: ``337`` must not match inside
    ``337.196`` or ``1337``; thousands separators in the quote (``3,600``)
    are tolerated.
    """
    if not quote:
        return False
    candidates = {
        _format_verbatim_number(value),
        _format_verbatim_number(abs(value)),
    }
    for candidate in candidates:
        if not candidate:
            continue
        chars = list(candidate)
        parts: list[str] = []
        for index, char in enumerate(chars):
            parts.append(re.escape(char))
            if (
                char.isdigit()
                and index + 1 < len(chars)
                and chars[index + 1].isdigit()
            ):
                parts.append(r",?")
        pattern = (
            r"(?<![\d.])(?<!\d,)"
            + "".join(parts)
            + r"(?![\d.])(?!,\d)"
        )
        if re.search(pattern, quote):
            return True
    return False


def _unit_label_in_texts(unit: str, texts: Sequence[str]) -> bool:
    """Whether the ref unit label can be located in the evidence text.

    Macro series carry their unit on a separate header line (``- Units: Index
    1982-1984=100``) rather than next to the quoted number. The label must be
    found in the evidence text (normalized comparison), so a fabricated unit
    such as ``Index 1990=100`` is still rejected.
    """
    unit_key = _unit_key(unit)
    if not unit_key or len(unit_key) < 3:
        return False
    for text in texts or ():
        normalized = _normalize_quote(text)
        if not normalized:
            continue
        if _normalize_quote(unit) in normalized:
            return True
        if unit_key in normalized:
            return True
    return False


def _period_matches_quote_dates(ref: Mapping[str, Any], quote: str) -> bool:
    """Whether a single-date ref period matches an explicit date in the quote.

    Used only by the macro unit-label fallback. Range/text/quarter periods and
    quotes without explicit dates are left unconstrained (returns True), while
    a clear conflict (ref period ``2026-10-01`` vs quote date ``2026-11-01``)
    blocks the fallback so a wrong period is still rejected.
    """
    period_text = str(ref.get("period") or "").strip()
    if not re.fullmatch(r"\d{4}[-/.]\d{1,2}(?:[-/.]\d{1,2})?", period_text):
        return True
    period_date = normalize_date(period_text)
    if not period_date:
        return True
    precision = date_precision(period_text) or 8
    quote_dates = [
        normalize_date(match.group(0))
        for match in re.finditer(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", quote or "")
    ]
    quote_dates = [item for item in quote_dates if item]
    if not quote_dates:
        return True
    compare_len = 6 if precision <= 6 else 8
    return any(
        item[:compare_len] == period_date[:compare_len] for item in quote_dates
    )


def _is_ticker_date_token(text: str, match: re.Match[str]) -> bool:
    """Ignore concatenated ticker+date tokens such as ``3007372026年``."""
    raw = match.group(0).replace(",", "")
    if not raw.isdigit() or len(raw) < 8:
        return False
    if not re.fullmatch(r"\d{6}\d{1,4}", raw):
        return False
    return text[match.end() : match.end() + 1] in {"年", "月", "日"}


def _iter_numbers(text: str) -> Iterable[float]:
    for match in _NUMBER_PATTERN.finditer(text or ""):
        if _is_ticker_date_token(text, match):
            continue
        raw = match.group(0).replace(",", "")
        try:
            yield float(raw)
        except ValueError:
            continue


# Literal units that are not registered in units.yaml but must still match
# adjacent number+unit tokens in text (for example 万手, 元/股). They take part
# only in literal matching and never in cross-unit conversion or dimension
# algebra.
_EXTRA_LITERAL_UNITS = (
    "十万手",
    "千万手",
    "亿手",
    "万手",
    "手",
    "元/股",
    "元／股",
    "万元/股",
    "万美元/股",
    "美元/股",
    "港元",
    "元人民币",
    "万港元",
    "个百分点",
    "百分点",
    "percentage points",
    "pp",
)


def _unit_suffixes() -> tuple[str, ...]:
    units = {key for key in _UNIT_MULTIPLIERS if key}
    units.update({"%", "％", "倍", "index", "price", "点", "bps"})
    units.update(_EXTRA_LITERAL_UNITS)
    return tuple(sorted(units, key=len, reverse=True))


_UNIT_SUFFIXES = _unit_suffixes()


def _match_unit_suffix(text: str, extra_units: Sequence[str] | None = None) -> str | None:
    # Only a short prefix can match a known unit; avoid copying the whole tail
    # for every number in large evidence payloads.
    index = 0
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    tail_folded = text[index : index + 32].casefold()
    candidates: Sequence[str] = _UNIT_SUFFIXES
    if extra_units:
        merged = set(_UNIT_SUFFIXES)
        merged.update(extra_units)
        candidates = tuple(sorted(merged, key=len, reverse=True))
    for unit in candidates:
        unit_folded = unit.casefold()
        matched = False
        if tail_folded.startswith(unit_folded):
            matched = True
        elif _unit_key(unit) == "百分点":
            # 同一“百分点”单位的中英文/量词写法互认：百分点、个百分点、
            # percentage points、pp（允许数词与单位之间出现“个”量词或空格）。
            matched = bool(
                re.match(
                    r"(?:个百分点|百分点|percentage\s*points?|pp)\b",
                    tail_folded,
                )
            )
        if not matched:
            continue
        # ASCII word units need a boundary: "$50b" matches, "5 big" does not.
        if unit.isascii() and unit[-1:].isalpha():
            end = len(unit_folded)
            if end < len(tail_folded) and tail_folded[end].isalnum():
                continue
        if _unit_key(unit) == "百分点":
            # 返回原文实际匹配到的写法（百分点/个百分点/percentage points/pp），
            # 而不是固定返回候选表里最长的 "percentage points"，保证展示贴合原文。
            match = re.match(
                r"(?:个百分点|百分点|percentage\s*points?|pp)\b",
                tail_folded,
            )
            if match:
                return text[index : index + match.end()]
        return unit
    return None


def _normalize_decimal_space(text: str) -> str:
    """Collapse a malformed decimal such as ``15. 2%`` into ``15.2%``.

    Some source feeds put a space after the decimal point. Only collapse when
    the fractional digits are immediately followed by a unit/percent symbol, so
    genuinely separate numbers (``15. 2`` without a unit, ``15 and 2``) stay
    split.
    """
    return re.sub(
        r"(?<=\d)\.\s+(?=\d+(?:%|％|x|倍|bps))",
        ".",
        text or "",
    )


def _iter_numbers_with_unit_labels(
    text: str,
    *,
    extra_units: Sequence[str] | None = None,
) -> Iterable[tuple[float, str | None, float | None]]:
    """Yield ``(number, matched_unit, multiplier)`` for numbers in text."""
    text = _normalize_decimal_space(text)
    for match in _NUMBER_PATTERN.finditer(text or ""):
        if _is_ticker_date_token(text, match):
            continue
        raw = match.group(0).replace(",", "")
        try:
            number = float(raw)
        except ValueError:
            continue
        tail = text[match.end() : match.end() + 64]
        unit = _match_unit_suffix(tail, extra_units=extra_units)
        multiplier = None
        if unit is not None:
            multiplier = _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit), 1.0)
        yield number, unit, multiplier


def _iter_numbers_with_units(text: str) -> Iterable[tuple[float, float | None]]:
    """Yield numbers with their trailing unit multiplier when one is present."""
    for number, _unit, multiplier in _iter_numbers_with_unit_labels(text):
        yield number, multiplier


def _iter_numbers_with_literal_units(
    text: str,
) -> Iterable[tuple[float, str | None, float | None]]:
    """Yield ``(number, unit, multiplier)`` including literal-only units.

    Registered units keep their configured multiplier; literal-only units such
    as 万手 are reported with multiplier ``None`` because they must not take
    part in cross-unit/base-unit conversions.
    """
    extra = tuple(
        unit for unit in _EXTRA_LITERAL_UNITS if _unit_key(unit) not in _UNIT_MULTIPLIER_KEYS
    )
    for number, unit, multiplier in _iter_numbers_with_unit_labels(text, extra_units=extra):
        if unit is not None and _unit_key(unit) not in _UNIT_MULTIPLIER_KEYS:
            multiplier = None
        yield number, unit, multiplier


_PERCENT_UNIT_KEYS = {
    _unit_key(unit) for unit in ("%", "％", "percent", "percentage", "pct")
}
# Chinese colloquial percentage unit: 九成 = 90%, 近九成 = about 90%.
_CHENG_PERCENT_KEYS = {_unit_key(unit) for unit in ("成",)}


def _is_percent_unit(unit: Any) -> bool:
    return _unit_key(unit) in _PERCENT_UNIT_KEYS


def _is_cheng_percent_unit(unit: Any) -> bool:
    return _unit_key(unit) in _CHENG_PERCENT_KEYS


def _percent_ratio_matches(number: float, value: float, unit: str) -> bool:
    """Match a provider decimal ratio against an analyst percentage value.

    Analysts normally report margins, yields and rates as percentages
    (``46.7 %``) while providers often store the same figure as a decimal
    ratio (``0.467``). Both forms describe one value, so the evidence number is
    scaled by 100 before comparison instead of forcing the analyst to rewrite
    ``46.7 %`` as ``0.467 ratio``. Scaling the evidence number (rather than
    dividing the reported value) keeps the tolerance proportional for small
    percentages such as ``0.78 %``.
    """
    if not _is_percent_unit(unit):
        return False
    return _numbers_match(
        number * 100.0,
        [value],
        relative_tolerance=1e-2,
    )


def _candidate_values(value: float, unit: str) -> list[float]:
    values = [value]
    multiplier = _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit))
    if multiplier:
        values.append(value * multiplier)
    return values


def _numbers_match(
    value: float,
    candidates: Sequence[float],
    *,
    relative_tolerance: float | None = None,
) -> bool:
    for candidate in candidates:
        if candidate == 0:
            if abs(value) <= 0.01:
                return True
            continue
        tolerance = _number_tolerance(value, candidate, relative_tolerance)
        if abs(value - candidate) <= tolerance:
            return True
    return False


def _number_tolerance(
    value: float,
    candidate: float,
    relative_tolerance: float | None = None,
) -> float:
    """Return an absolute tolerance based on magnitude.

    Large monetary amounts need a much tighter relative tolerance; the old
    flat 1% tolerance could match unrelated historical values in financial
    statement tables (for example 168302000000 against 168345000000).
    Values converted from display units (万/亿) keep a looser tolerance because
    the displayed number is rounded.
    """
    scale = max(abs(value), abs(candidate), 1.0)
    if relative_tolerance is not None:
        return max(scale * relative_tolerance, 0.01)
    if scale >= 1_000_000:
        relative = 1e-5
    elif scale >= 10_000:
        relative = 1e-4
    else:
        relative = 1e-2
    return max(scale * relative, 0.01)


def _quote_unit_amounts(quote: str) -> list[float]:
    return [
        number * multiplier
        for number, multiplier in _iter_numbers_with_units(quote)
        if multiplier is not None
    ]


# 带货币符号/代码但没有 million/billion/万/亿 后缀的金额（如 US$2.21）。
# 同句大额金额（US$3,287.3 million）由 _iter_numbers_with_unit_labels 捕获，
# 这里只补「裸金额」，避免被同句缩放金额吞掉导致 value_not_found。
_CURRENCY_AMOUNT_PATTERN = re.compile(
    r"(?P<sign>[-+])?\s*"
    r"(?:US\$|HK\$|A\$|USD|RMB|CNY|HKD|JPY|EUR|GBP|\$|¥|€|£)\s*"
    r"(?P<number>[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-+]?\d+(?:\.\d+)?)"
)


def _quote_amounts_for_dimension(quote: str, dimension: str) -> list[float]:
    """Return quote amounts whose unit belongs to ``dimension``."""
    if not dimension:
        return []
    amounts: list[float] = []
    for number, unit, multiplier in _iter_numbers_with_unit_labels(quote):
        if unit is None or unit_dimension(unit) != dimension:
            continue
        amounts.append(number * (multiplier if multiplier is not None else 1.0))
    if dimension == "amount":
        # 无单位后缀但有货币前缀的金额：按基础单位（1.0）计入，且跳过已带
        # 缩放单位后缀的数字，避免同一金额被重复/错误计入。
        for match in _CURRENCY_AMOUNT_PATTERN.finditer(quote):
            tail = quote[match.end() : match.end() + 64]
            unit = _match_unit_suffix(tail)
            if unit is not None and unit_dimension(unit) == dimension:
                continue
            raw = match.group("number").replace(",", "")
            try:
                amount = float(raw)
            except ValueError:
                continue
            if match.group("sign") == "-" and not raw.startswith("-"):
                amount = -amount
            amounts.append(amount)
    return amounts


def _value_in_text(value: float, unit: str, text: str) -> bool:
    multiplier = _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit), 1.0)
    base_value = value * multiplier
    candidates = _candidate_values(value, unit)
    # Values reported in display units (万/亿) are rounded; allow a looser
    # tolerance when comparing against raw base-unit numbers.
    plain_tolerance = 1e-2 if multiplier != 1.0 else None
    for number, text_multiplier in _iter_numbers_with_units(text):
        if text_multiplier is None:
            if _numbers_match(
                number,
                candidates,
                relative_tolerance=plain_tolerance,
            ) or _percent_ratio_matches(number, value, unit):
                return True
        elif _numbers_match(
            number * text_multiplier,
            [base_value],
            relative_tolerance=1e-2,
        ):
            return True
    return False


def _value_in_text_any_sign(value: float, unit: str, text: str) -> bool:
    """Whether value (or its sign-flipped form) literally appears in text.

    Used as a fallback before the amount-dimension hard rejection so a bare
    number in the quote (e.g. ``"交易均价": "41.1145"``) is not swallowed by a
    different scaled amount in the same sentence. The value must still appear
    literally in the text; a wrong value never passes this check.
    """
    if _value_in_text(value, unit, text):
        return True
    if value == 0:
        return False
    return _value_in_text(-value, unit, text)


_EVIDENCE_ENVELOPE_KEYS = {
    "error",
    "statement_type",
    "freq",
    "as_of_date",
    "source",
    "method",
    "report",
    "failed_indicators",
}


def _evidence_unavailable(evidence_view: Any, evidence_id: str) -> str:
    payload = evidence_view.get_raw(evidence_id)
    if not isinstance(payload, Mapping):
        return ""
    error = payload.get("error")
    if not error:
        return ""
    if any(key not in _EVIDENCE_ENVELOPE_KEYS for key in payload):
        return ""
    return str(error)


def _report_snapshot(ref: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "metric": ref.get("metric"),
        "value": ref.get("value"),
        "unit": ref.get("unit"),
        "period": ref.get("period"),
        "basis": ref.get("basis"),
    }


def _closest_number_matches(
    value: float,
    unit: str,
    evidence_ids: Sequence[str],
    evidence_view: Any,
    limit: int = 3,
) -> list[dict[str, Any]]:
    targets = _candidate_values(abs(value), unit)
    matches: list[dict[str, Any]] = []
    for evidence_id in evidence_ids:
        text = _evidence_text(evidence_view, evidence_id)
        for match in _NUMBER_PATTERN.finditer(text):
            if _is_ticker_date_token(text, match):
                continue
            raw = match.group(0).replace(",", "")
            try:
                number = float(raw)
            except ValueError:
                continue
            context = text[max(0, match.start() - 40) : match.end() + 40].replace(
                "\n", " "
            )
            relative = min(
                abs(number - target) / max(abs(target), 1e-9)
                for target in targets
            )
            # Stock codes, tickers, and unrelated table cells are often far
            # from the reported magnitude; keep only plausible candidates.
            if relative > 0.95:
                continue
            scale = None
            for target in targets:
                if _numbers_match(number, [target * 10]):
                    scale = 10
                    break
                if _numbers_match(number, [target / 10]):
                    scale = 0.1
                    break
            matches.append(
                {
                    "evidence_id": evidence_id,
                    "value": number,
                    "context": context,
                    "relative_diff": relative,
                    "scale": scale,
                }
            )
    matches.sort(
        key=lambda item: (item["relative_diff"], 0 if item.get("scale") else 1)
    )
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, float]] = set()
    for item in matches:
        key = (str(item.get("evidence_id")), float(item.get("value")))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= limit:
            break
    # Keep a possible 10x candidate visible for diagnostics even when several
    # nearby values occupy the top slots.
    if not any(item.get("scale") for item in deduped):
        scale_candidates = [item for item in matches if item.get("scale")]
        if scale_candidates:
            best_scale = min(
                scale_candidates,
                key=lambda item: _scaled_distance(item, value),
            )
            if len(deduped) >= limit:
                deduped[-1] = best_scale
            else:
                deduped.append(best_scale)
    return deduped


def _scaled_distance(item: dict[str, Any], value: float) -> float:
    try:
        scale = float(item.get("scale"))
        candidate = abs(float(item["value"]))
    except (TypeError, ValueError, KeyError):
        return float("inf")
    if scale <= 0:
        return float("inf")
    return abs(abs(value) - candidate / scale)


def _unit_supported(unit: str) -> bool:
    key = _unit_key(unit)
    return (
        key in _UNIT_MULTIPLIER_KEYS
        or key in _NON_NUMERIC_KEYS
        or key in _UNITLESS_KEYS
    )


def _quote_has_calculation(ref: Mapping[str, Any]) -> bool:
    """判断 quote 是否含派生计算式（derived_unverified 启发式）。

    日期标签、平台支持的映射型逐字引用（``holder_name=崔颖琦``、
    ``values["2026-12-08"]: 51.19``）以及多日逐项观察
    （``2026-12-15 low=4.41; 2026-12-16 low=4.41``）都不是计算式：
    前两者含 ``=`` 或日期数字，后者剥离日期后是重复的 ``key=number`` 条目。
    这里先剥离日期与结构化映射条目，排除整段仅由逐项观察组成的等式序列，
    再按「算术操作符 / 剩余数字个数」判断是否真为计算式。
    """
    quote = str(ref.get("quote") or "")
    if "=" not in quote:
        return False
    # 日期只是标签，含 ISO 时间后缀；不能拆成多个数字参与计数。
    stripped = _QUOTE_DATE_TOKEN_PATTERN.sub(" ", quote)
    # 结构化映射条目是平台支持的逐字引用写法，不算计算过程。
    # 只剥离带引号键或 values["key"] 形式，保留 a=1,b=2,total=6 这类等式。
    stripped = _QUOTED_KEY_MAPPING_PATTERN.sub(" ", stripped)
    if _CALCULATION_OPERATOR_PATTERN.search(stripped):
        return True
    if _quote_is_observation_entries(stripped):
        return False
    return len(list(_iter_numbers(stripped))) >= 3


def _quote_is_observation_entries(stripped_quote: str) -> bool:
    """整段仅由 ``key=number`` 逐项观察条目组成时视为逐字观察。

    同一键重复（如多日 ``low=4.41``）或不同字段的直接读数（如
    ``open=4.40; high=4.50; low=4.41``）都不含派生结果；若出现
    ``total`` / ``合计`` 等结果键，则 ``a=1; b=2; total=6`` 仍属计算式。
    """
    spans = list(_OBSERVATION_ENTRY_PATTERN.finditer(stripped_quote))
    if not spans:
        return False
    leftovers: list[str] = []
    keys: list[str] = []
    cursor = 0
    for match in spans:
        leftovers.append(stripped_quote[cursor : match.start()])
        cursor = match.end()
        keys.append(match.group(1).casefold())
    leftovers.append(stripped_quote[cursor:])
    residual = "".join(leftovers)
    if "=" in residual or next(_iter_numbers(residual), None) is not None:
        return False
    if any(_DERIVED_ENTRY_KEY_PATTERN.search(key) for key in keys):
        return False
    return len(keys) >= 2


# 无引号 label=value 逐项观察条目（含中文键名与常见金额/百分比后缀）。
_OBSERVATION_ENTRY_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"([A-Za-z_][A-Za-z0-9_.]*|[\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9_.]*)"
    r"\s*=\s*"
    r"([-+]?\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?:亿元|万元|千元|元|股|%|点|手|份|家|人次))?"
    r"(?![A-Za-z0-9_.])"
)
# 输入与结果并存的等式末尾常见结果键名。
_DERIVED_ENTRY_KEY_PATTERN = re.compile(
    r"(?:^|_)(?:total|sum|subtotal|result|average|avg|mean|net|delta|diff|change|ratio)$"
    r"|合计|总计|汇总|小计|平均|均值|净额|差额|变化|增幅|增减|占比|比例",
    re.IGNORECASE,
)


# YYYY-MM-DD / YYYY/MM/DD / YYYY.MM.DD / YYYY年M月D日 / 年月，含 ISO 时间。
_QUOTE_DATE_TOKEN_PATTERN = re.compile(
    r"(?:"
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{4}[-/.]\d{1,2}"
    r"|\d{4}年\d{1,2}月\d{1,2}日?"
    r"|\d{4}年\d{1,2}月"
    r")"
    r"(?:[T\s]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
)
# 平台支持的映射型逐字引用：values["2026-12-08"]: 51.19 / "2026-11-30": 0.7074。
_QUOTED_KEY_MAPPING_PATTERN = re.compile(
    r"(?:"
    r"[A-Za-z_][A-Za-z0-9_.]*\s*\[\s*['\"][^'\"]*['\"]\s*\]"
    r"|['\"][^'\"]*['\"]"
    r")"
    r"\s*[:=]\s*"
    r"[-+]?\d[\d,]*(?:\.\d+)?"
)
# 数字之间的算术操作符（含括号分组），是真实计算式的确定性信号。
_CALCULATION_OPERATOR_PATTERN = re.compile(r"\d\s*[+*/^]\s*\(?\s*\d")


# Chinese news often states a threshold ("超千万元", "至少 3 家") instead of an
# exact figure. _THRESHOLD_AMOUNT_PATTERN below parses the bound; ordinary words
# such as 超市 do not match because 超/逾 must be followed by a numeral or
# magnitude character.
def _threshold_claim_suggestion() -> str:
    """Explain how to express a threshold claim without inventing a value."""
    try:
        from tradingagents.utils import get_i18n

        return get_i18n().t("validation.data_refs.threshold_claim")
    except Exception:  # noqa: BLE001 - suggestion must never fail a role
        return (
            "the quote only states a threshold or approximate amount; use the "
            "stated bound as value (it will be marked partial) or provide a "
            "verbatim exact value"
        )


_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CN_SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
_CN_LARGE_UNITS = {"万": 10_000, "亿": 100_000_000}
# 万亿 = 万 × 亿 = 1e12，必须作为整体量级处理，否则会被拆成「万 + 亿」得到 1.01e8。
_CN_TRILLION_UNIT = "万亿"
_CN_TRILLION_VALUE = 1_000_000_000_000

_THRESHOLD_PREFIX = (
    r"(?:超过|超|逾|至少|不低于|不少于|不足|少于|不到|低于|多于|"
    r"高于|大于|小于|近|约|大约|接近|"
    r"\bover\b|\bat\s+least\b|\bmore\s+than\b|\bless\s+than\b|"
    r"\bunder\b|\bbelow\b|\babout\b|\baround\b|\bapproximately\b)"
)
_THRESHOLD_AMOUNT_PATTERN = re.compile(
    rf"(?P<prefix>{_THRESHOLD_PREFIX})?\s*"
    rf"(?P<number>\d[\d,]*(?:\.\d+)?|[零〇一二三四五六七八九十百千万亿两]+)\s*"
    rf"(?P<unit>"
    rf"万亿美元|万亿元|万亿|亿美元|十亿美元|百万美元|千美元|万美元|美元|"
    rf"亿元|亿|万元|万|千元|元/股|元／股|元|%|％|成|家|户|个|笔|条|次|"
    rf"十万手|千万手|亿手|万手|手|"
    rf"(?:trillion|billion|million|thousand|usd|rmb|cny|tn|bn|mn)\b"
    rf")?",
    re.IGNORECASE,
)


def _parse_chinese_number(text: str) -> float | None:
    """Parse a Chinese numeral or magnitude expression such as 千万 or 三千五百."""
    raw = str(text or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", raw):
        try:
            return float(raw.replace(",", ""))
        except ValueError:
            return None
    total = 0
    section = 0
    number = 0
    index = 0
    while index < len(raw):
        if raw.startswith(_CN_TRILLION_UNIT, index):
            if number:
                section += number
                number = 0
            if section == 0:
                section = 1
            total += section * _CN_TRILLION_VALUE
            section = 0
            index += len(_CN_TRILLION_UNIT)
            continue
        char = raw[index]
        if char in _CN_DIGITS:
            number = _CN_DIGITS[char]
        elif char in _CN_SMALL_UNITS:
            if number == 0:
                number = 1
            section += number * _CN_SMALL_UNITS[char]
            number = 0
        elif char in _CN_LARGE_UNITS:
            if number:
                section += number
                number = 0
            if section == 0:
                section = 1
            total += section * _CN_LARGE_UNITS[char]
            section = 0
        else:
            return None
        index += 1
    return float(total + section + number)


def _unit_currency(unit: str) -> str:
    key = _unit_key(unit)
    if any(token in key for token in ("usd", "美元")):
        return "USD"
    if any(token in key for token in ("cny", "rmb", "元", "人民币")):
        return "CNY"
    return ""


def _threshold_to_ref_unit(
    number: float,
    quote_unit: str,
    ref_unit: str,
) -> float | None:
    """Convert a threshold amount to the data_ref's unit."""
    if not quote_unit:
        return number
    quote_key = _unit_key(quote_unit)
    ref_key = _unit_key(ref_unit)
    if quote_key == ref_key:
        return number
    if _is_cheng_percent_unit(quote_unit) and _is_percent_unit(ref_unit):
        return number * 10.0
    if _is_percent_unit(quote_unit) and _is_cheng_percent_unit(ref_unit):
        return number / 10.0
    quote_dimension = unit_dimension(quote_unit)
    ref_dimension = unit_dimension(ref_unit)
    if (
        quote_dimension
        and quote_dimension == ref_dimension
        and quote_dimension == "amount"
    ):
        quote_currency = _unit_currency(quote_unit)
        ref_currency = _unit_currency(ref_unit)
        if quote_currency and ref_currency and quote_currency != ref_currency:
            return None
        quote_multiplier = _UNIT_MULTIPLIER_KEYS.get(quote_key)
        ref_multiplier = _UNIT_MULTIPLIER_KEYS.get(ref_key)
        if quote_multiplier and ref_multiplier:
            return number * quote_multiplier / ref_multiplier
    return None


def _threshold_semantics(prefix: str, unit: str = "") -> str:
    text = (prefix or "").casefold().strip()
    if not text:
        # 九成 / 八成 are colloquial approximate percentages even without a
        # threshold prefix.
        if _is_cheng_percent_unit(unit):
            return "approx"
        return "exact"
    if text in {"近", "约", "大约", "接近"} or text in {
        "about",
        "around",
        "approximately",
    }:
        return "approx"
    if text in {"不足", "少于", "不到", "低于", "小于"} or text in {
        "under",
        "below",
        "less than",
    }:
        return "upper"
    return "lower"


# --- 方向、近似、等效换算与缩放探测辅助（直接引用匹配器使用） ----------------

_GENERIC_APPROX_PREFIX = (
    r"(?:超过|超|逾|至少|不低于|不少于|不足|少于|不到|低于|多于|高于|大约|接近|约|近|"
    r"over|at\s+least|more\s+than|less\s+than|under|below|about|around|approximately|near)"
)
_NEGATIVE_DIRECTION_PATTERN = re.compile(
    r"(?:下跌|跌|下降|减少|下滑|回落|回撤|亏损|流出|负增长|低开|"
    r"\bdrop\w*\b|\bfall\w*\b|\bdeclin\w*\b|\boutflow\w*\b|\bdown\b|\bloss\w*\b)",
    re.IGNORECASE,
)
_POSITIVE_DIRECTION_PATTERN = re.compile(
    r"(?:上涨|涨|增长|上升|回升|流入|增加|盈利|高开|"
    r"\brise\w*\b|\bgain\w*\b|\bup\b|\binflow\w*\b|\bincreas\w*\b|\bpositive\b)",
    re.IGNORECASE,
)

# 只有“带符号的变化类指标”才用方向词推断/判定正负号；回撤/跌幅/下降幅度等
# 幅度类指标以及家数/天数/股数等非符号量不做方向冲突拒绝。
_SIGNED_CHANGE_METRIC_MARKERS = (
    "涨跌",
    "增长率",
    "增速",
    "同比",
    "环比",
    "变动率",
    "变化率",
    "变动",
    "变化",
    "净流入",
    "资金流向",
)
_POSITIVE_MAGNITUDE_METRIC_MARKERS = (
    "涨幅",
    "上涨幅度",
    "增长幅度",
    "升幅",
    "增加幅度",
    "上升幅度",
    "流入额",
    "净流入额",
)
_NEGATIVE_MAGNITUDE_METRIC_MARKERS = (
    "回撤",
    "下降幅度",
    "跌幅",
    "降幅",
    "减少幅度",
    "下滑幅度",
    "回落幅度",
    "亏损额",
    "流出额",
    "净流出额",
    "下跌天数",
    "连跌天数",
    "净流出",
)
_NON_SIGNED_DIMENSIONS = frozenset(
    {"count", "duration", "quantity", "area", "price", "flag"}
)
# 未注册字面单位（unit_dimension 为空）但语义上可带符号的比例类差异量。
# 这些单位不参与与 % 的换算，仅允许方向词推断符号。
_SIGN_INFERABLE_LITERAL_UNITS = frozenset({"百分点"})


def _unit_allows_sign_inference(unit: str) -> bool:
    """Whether a unit may carry an inferred sign from direction words.

    ``ratio`` / ``amount`` dimensions are signable, and the literal unit
    百分点 (percentage-point difference) is treated the same way as % for
    sign inference even though it has no registered dimension.
    """
    if unit_dimension(unit) in {"ratio", "amount"}:
        return True
    return _unit_key(unit) in _SIGN_INFERABLE_LITERAL_UNITS


def _direction_metric_class(metric: str, unit: str) -> str:
    """Classify how direction words relate to the metric sign.

    Returns ``signed`` (value may be positive or negative), ``positive_magnitude``
    (positive value describing an increase), ``negative_magnitude`` (positive
    value describing a decline/drawdown) or ``none`` (do not sign-check).
    """
    if unit_dimension(unit) in _NON_SIGNED_DIMENSIONS:
        return "none"
    raw = str(metric or "").casefold()
    if not raw:
        return "none"
    normalized = re.sub(r"[\s_\-/]+", " ", raw)
    # 「变动幅度/下跌幅度」等是幅度（magnitude）语义，不是带符号变化量：
    # 只排除显式的「幅度」形式，避免把「变动幅度」误判为 signed。
    # 注意不能用通用 magnitude marker 判断（「涨跌幅」同时含「涨跌」与「跌幅」，
    # 仍应是 signed）。
    is_magnitude_form = "幅度" in raw
    if not is_magnitude_form and (
        any(marker in raw for marker in _SIGNED_CHANGE_METRIC_MARKERS)
        or re.search(r"\b(?:change|return|growth|yoy|mom|pct|percent)\b", normalized)
    ):
        return "signed"
    if any(marker in raw for marker in _NEGATIVE_MAGNITUDE_METRIC_MARKERS):
        return "negative_magnitude"
    if any(marker in raw for marker in _POSITIVE_MAGNITUDE_METRIC_MARKERS):
        return "positive_magnitude"
    return "none"


def _direction_allows_sign_inference(metric: str, unit: str) -> bool:
    """Whether a direction word may infer the sign of a negative value."""
    metric_class = _direction_metric_class(metric, unit)
    if metric_class == "signed":
        return True
    if metric_class == "none":
        return _unit_allows_sign_inference(unit)
    return False

_APPROX_LEVEL_PATTERNS = (
    # (regex, ref_unit, multiplier) — 只用锚点值，非锚点值判 precision_unverified
    (re.compile(r"(?:千万元|千万)级"), "万元", 1000.0),
    (re.compile(r"(?:百万元|百万)级"), "万元", 100.0),
    (re.compile(r"(?:十万元|十万)级"), "万元", 10.0),
    (re.compile(r"(?:亿元|亿)级"), "万元", 10000.0),
    (re.compile(r"(?:万元|万)级"), "万元", 1.0),
)
_HAND_APPROX_PATTERN = re.compile(
    r"(?P<number>\d[\d,]*(?:\.\d+)?|[一二三四五六七八九十两]+)\s*(?P<unit>(?:亿|千万|百万|十万|万)?手)"
)
_HAND_LEVEL_PATTERN = re.compile(r"(?:亿|千万|百万|十万|万)?手级")
_CN_NUMERAL_CHARS = "零〇一二三四五六七八九十百千万亿两"


def _unit_known_spec(unit: Any) -> dict[str, Any]:
    spec = unit_spec(unit)
    if spec.get("known"):
        return spec
    key = _unit_key(unit)
    if key in _UNIT_MULTIPLIER_KEYS or key in _UNITLESS_KEYS:
        dimension = unit_dimension(unit) or ("ratio" if key in _UNITLESS_KEYS else "")
        return {
            "raw": str(unit or "").strip(),
            "key": key,
            "dimension": dimension,
            "known": bool(dimension) or key in _UNIT_MULTIPLIER_KEYS,
            "percent_like": key in _PERCENT_UNIT_KEYS,
            "multiplier": float(_UNIT_MULTIPLIER_KEYS.get(key, 1.0)),
        }
    return spec


def _unit_known(unit: Any) -> bool:
    spec = _unit_known_spec(unit)
    return bool(spec.get("known")) or _unit_key(unit) in _NON_NUMERIC_KEYS or _is_cheng_percent_unit(unit)


def _extra_unit_tokens(unit_text: str) -> tuple[str, ...]:
    tokens = set(_EXTRA_LITERAL_UNITS)
    if unit_text:
        tokens.add(unit_text)
    return tuple(sorted(tokens, key=len, reverse=True))


def _literal_number_unit_match(value: float, unit_text: str, text: str) -> bool:
    """Literal ``number + unit token`` scan (used for unknown/compound units)."""
    tokens = set(_EXTRA_LITERAL_UNITS)
    if unit_text:
        tokens.add(unit_text)
    for token in sorted(tokens, key=len, reverse=True):
        if not token:
            continue
        unit_pattern = re.escape(token)
        unit_pattern = unit_pattern.replace(r"\/", r"\s*[/／]\s*").replace(r"\ ", r"\s*")
        if _unit_key(token) == "百分点":
            # 同一“百分点”单位的字面写法：百分点 / 个百分点 / percentage points / pp，
            # 且容忍数词与单位之间出现“个”量词。
            unit_pattern = r"(?:个百分点|百分点|percentage\s*points?|pp)\b"
        pattern = re.compile(
            r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*" + unit_pattern,
            re.IGNORECASE,
        )
        for match in pattern.finditer(text or ""):
            number_match = re.match(
                r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", match.group(0)
            )
            if not number_match:
                continue
            try:
                number = float(number_match.group(0).replace(",", ""))
            except ValueError:
                continue
            if _numbers_match(number, [value], relative_tolerance=1e-2):
                return True
            if value == 0 and abs(number) <= 0.01:
                return True
    # Unregistered literal count nouns may be separated from the number by up
    # to three modifier words ("64 Straight Dividend Raises",
    # "roughly 3,600 U.S. restaurants"). Only unregistered count-like nouns
    # take this path; a wrong number, a wrong noun, or an intervening digit
    # still fails.
    if _is_unregistered_count_noun(unit_text):
        if _modifier_separated_count_match(value, unit_text, text):
            return True
        if _english_number_word_count_noun_match(value, unit_text, text):
            return True
    return False


def _is_unregistered_count_noun(unit_text: str) -> bool:
    """Whether the label is an unregistered literal count noun (e.g. ``raises``)."""
    if not unit_text:
        return False
    spec = _unit_known_spec(unit_text)
    if spec.get("known"):
        return False
    if _is_literal_extra_unit(_unit_key(unit_text)):
        return False
    if unit_dimension(unit_text):
        return False
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z\- ]{1,30}", unit_text.strip()))


def _modifier_separated_count_match(
    value: float,
    unit_text: str,
    text: str,
) -> bool:
    """Match ``<number> <0-3 modifier words> <unit noun>`` verbatim in text."""
    if not text:
        return False
    noun_pattern = re.escape(unit_text.strip())
    # Up to three whitespace-separated non-numeric modifier words (letters,
    # dots and hyphens such as "U.S." or "Straight Dividend").
    pattern = re.compile(
        r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s+"
        r"(?:(?:[A-Za-z][A-Za-z.\-]*\s+){0,3})"
        + noun_pattern
        + r"(?![A-Za-z])",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        number_match = re.match(
            r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", match.group(0)
        )
        if not number_match:
            continue
        try:
            number = float(number_match.group(0).replace(",", ""))
        except ValueError:
            continue
        try:
            expected = float(value)
        except (TypeError, ValueError):
            continue
        if math.isclose(number, expected, rel_tol=0.0, abs_tol=1e-9):
            return True
    return False


_ENGLISH_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
}
_ENGLISH_NUMBER_DURATION_UNITS = {
    "year": "year",
    "years": "year",
    "month": "month",
    "months": "month",
    "day": "day",
    "days": "day",
    "quarter": "quarter",
    "quarters": "quarter",
}


def _english_number_word_count_noun_match(
    value: float, unit_text: str, text: str
) -> bool:
    """Match an English number word + unregistered count noun.

    ``among six oil and fuel companies`` is a literal way to write ``6
    companies``; the number word must equal the reported positive integer
    value, the unit must be an unregistered count noun, and up to three
    modifier words may sit between the number word and the noun (same limit
    as the digit-based ``_modifier_separated_count_match``). A wrong number
    word, a wrong noun, an intervening digit, a non-integer value or a
    word-boundary false positive ("sixth") does not match.
    """
    if not text or not unit_text:
        return False
    if not _is_unregistered_count_noun(unit_text):
        return False
    try:
        number_value = float(value)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(number_value) or number_value != int(number_value):
        return False
    target = int(number_value)
    if target <= 0:
        return False
    noun_pattern = re.escape(unit_text.strip())
    for word, number in _ENGLISH_NUMBER_WORDS.items():
        if number != target:
            continue
        pattern = re.compile(
            r"\b"
            + re.escape(word)
            + r"\s+(?:(?:[A-Za-z][A-Za-z.\-]*\s+){0,3})"
            + noun_pattern
            + r"(?![A-Za-z])",
            re.IGNORECASE,
        )
        if pattern.search(text):
            return True
    return False


def _english_number_word_unit_match(value: float, unit_text: str, text: str) -> bool:
    """Match an English number word with a hyphenated/space duration unit.

    ``ten-year high`` is a literal way to write ``10 years``; the number word
    must equal the reported integer value and the unit must be one of
    year(s)/month(s)/day(s)/quarter(s). A wrong number word ("five-year" for
    10 years) does not match.
    """
    if not text or not unit_text:
        return False
    base = _ENGLISH_NUMBER_DURATION_UNITS.get(_unit_key(unit_text))
    if not base:
        return False
    try:
        number_value = float(value)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(number_value) or number_value != int(number_value):
        return False
    target = int(number_value)
    if target <= 0:
        return False
    for word, number in _ENGLISH_NUMBER_WORDS.items():
        if number != target:
            continue
        pattern = re.compile(
            rf"\b{word}[\s\-]+{base}s?\b",
            re.IGNORECASE,
        )
        if pattern.search(text):
            return True
    return False


_ROMAN_NUMERAL_UNIT_VALUES: dict[str, int] = {
    **{chr(0x2160 + index): index + 1 for index in range(12)},
    **{chr(0x2170 + index): index + 1 for index in range(12)},
}


def _roman_numeral_unit_match(value: float, unit_text: str, text: str) -> bool:
    """Match a Unicode Roman numeral (Ⅰ-Ⅻ / ⅰ-ⅻ) with a literal unit.

    Chinese clinical-phase wording writes "Ⅱ期临床试验" for 2期. Only the
    full-width Roman numeral code points are recognised (ASCII I/V/X are not),
    the reported value must be the exact positive integer 1-12, and the unit
    must be an unregistered literal/extra unit (e.g. 期). A wrong value or a
    different unit still fails.
    """
    if not text or not unit_text:
        return False
    if _unit_known_spec(unit_text).get("known") and not _is_literal_extra_unit(
        _unit_key(unit_text)
    ):
        return False
    try:
        number_value = float(value)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(number_value) or number_value != int(number_value):
        return False
    target = int(number_value)
    if target < 1 or target > 12:
        return False
    for numeral, number in _ROMAN_NUMERAL_UNIT_VALUES.items():
        if number != target:
            continue
        pattern = rf"{re.escape(numeral)}\s*{re.escape(unit_text)}"
        if re.search(pattern, text):
            return True
    return False


def _iter_numbers_with_currency_prefix(
    text: str,
) -> Iterable[tuple[float, str | None, float | None]]:
    for match in _CURRENCY_AMOUNT_PATTERN.finditer(text or ""):
        tail = (text or "")[match.end() : match.end() + 64]
        unit = _match_unit_suffix(tail)
        raw = match.group("number").replace(",", "")
        try:
            number = float(raw)
        except ValueError:
            continue
        if match.group("sign") == "-" and number >= 0:
            number = -number
        yield number, unit, (
            _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit)) if unit is not None else None
        )


def _unit_equivalent(
    value: float,
    unit: str,
    number: float,
    text_unit: str | None,
    *,
    allow_ratio_scale: bool = True,
) -> bool:
    """Whether ``number [text_unit]`` equals the reported ``value unit``.

    Unknown units only match literally with the same unit token; cross-unit
    conversion requires both units to be known and share a dimension (or the
    deterministic ``0.123 <-> 12.3%`` ratio convention).
    """
    ref_spec = _unit_known_spec(unit)
    text_spec = _unit_known_spec(text_unit) if text_unit else None
    unit_key = _unit_key(unit)
    if text_unit is not None and _unit_key(text_unit) == unit_key:
        return _numbers_match(number, _candidate_values(value, unit), relative_tolerance=1e-2)
    if text_unit is not None:
        # Per-share literal units such as 元/股 carry the same magnitude as
        # their base unit (元) for direct quotations; they are not registered
        # for cross-dimension conversion, only this literal equivalence.
        _per_share_base = _per_share_unit_base

        ref_base = _per_share_base(unit_key)
        text_base = _per_share_base(_unit_key(text_unit))
        if ref_base and ref_base == _unit_key(text_unit):
            return _numbers_match(number, _candidate_values(value, unit), relative_tolerance=1e-2)
        if text_base and text_base == unit_key:
            return _numbers_match(number, _candidate_values(value, unit), relative_tolerance=1e-2)
        if ref_base and text_base and ref_base == text_base:
            return _numbers_match(number, _candidate_values(value, unit), relative_tolerance=1e-2)
    if _is_cheng_percent_unit(unit) and text_unit is not None and _is_percent_unit(text_unit):
        return _numbers_match(number, [value * 10.0], relative_tolerance=1e-2)
    if _is_percent_unit(unit) and text_unit is not None and _is_cheng_percent_unit(text_unit):
        return _numbers_match(number * 10.0, [value], relative_tolerance=1e-2)
    if not ref_spec.get("known"):
        # Unknown unit: a different/unknown unit token or bare number never matches.
        return False
    if text_unit is None:
        # Display units (万/亿) are rounded; comparing against their base-unit
        # candidate keeps the looser display tolerance used by _value_in_text.
        multiplier = float(ref_spec.get("multiplier") or 1.0)
        tolerance = 1e-2 if multiplier != 1.0 else None
        if _numbers_match(
            number,
            _candidate_values(value, unit),
            relative_tolerance=tolerance,
        ):
            return True
        return bool(allow_ratio_scale and _percent_ratio_matches(number, value, unit))
    if text_spec is None or not text_spec.get("known"):
        return False
    if ref_spec.get("dimension") != text_spec.get("dimension"):
        # Bare magnitude suffixes such as 万/亿 after share counts (4265.53万
        # shares) are registered as amount units; allow them as magnitude
        # suffixes for quantity/count refs without letting 万元 match 股.
        bare_suffix = _unit_key(text_unit) in {"万", "亿"}
        if (
            bare_suffix
            and ref_spec.get("dimension") in {"quantity", "count"}
            and text_spec.get("dimension") == "amount"
        ):
            ref_multiplier = float(ref_spec.get("multiplier") or 1.0)
            text_multiplier = float(text_spec.get("multiplier") or 0.0)
            if text_multiplier > 0 and _numbers_match(
                number * text_multiplier,
                [value * ref_multiplier],
                relative_tolerance=1e-2,
            ):
                return True
        return False
    ref_multiplier = float(ref_spec.get("multiplier") or 0.0)
    text_multiplier = float(text_spec.get("multiplier") or 0.0)
    if ref_multiplier <= 0 or text_multiplier <= 0:
        return False
    if _numbers_match(
        number * text_multiplier, [value * ref_multiplier], relative_tolerance=1e-2
    ):
        return True
    if allow_ratio_scale and ref_spec.get("dimension") == text_spec.get("dimension"):
        if ref_spec.get("percent_like") and not text_spec.get("percent_like"):
            return _numbers_match(number * 100.0, [value], relative_tolerance=1e-2)
        if text_spec.get("percent_like") and not ref_spec.get("percent_like"):
            return _numbers_match(number, [value * 100.0], relative_tolerance=1e-2)
    return False


def _scan_value_with_unit(
    value: float,
    unit: str,
    text: str,
    *,
    require_unit: bool = False,
) -> bool:
    """Scan free text for the reported value with a literal/equivalent unit."""
    if not text:
        return False
    unit_text = str(unit or "").strip()
    unit_key = _unit_key(unit_text)
    ref_spec = _unit_known_spec(unit)
    if not ref_spec.get("known"):
        # Compound labels that add a period qualifier ("$ million per quarter",
        # "USD million a quarter") are not registered units. Strip the
        # qualifier and compare against the base label so the same amount is
        # recognised; a wrong scale ("$ billion per quarter") is still rejected
        # because the base label differs.
        base_unit = _strip_period_qualifier(unit_text)
        if base_unit and base_unit != unit_text:
            base_spec = _unit_known_spec(base_unit)
            if base_spec.get("known"):
                return _scan_value_with_unit(
                    value, base_unit, text, require_unit=require_unit
                )
        # Compound count/duration labels such as "report days" /
        # "trading days" add a descriptive qualifier to a registered unit.
        # Strip the qualifier word and retry with the base unit; a wrong
        # unit ("report shares") still does not match.
        base_unit = _strip_count_qualifier(unit_text)
        if base_unit and base_unit != unit_text:
            base_spec = _unit_known_spec(base_unit)
            if base_spec.get("known") and base_spec.get("dimension") in {
                "count",
                "duration",
            }:
                return _scan_value_with_unit(
                    value, base_unit, text, require_unit=require_unit
                )
    if unit_key in {_unit_key(token) for token in _EXTRA_LITERAL_UNITS} or (
        unit_text and not ref_spec.get("known")
    ):
        if _literal_number_unit_match(value, unit_text, text):
            return True
    extra_units = _extra_unit_tokens(unit_text)
    for number, text_unit, _multiplier in _iter_numbers_with_unit_labels(
        text, extra_units=extra_units
    ):
        if text_unit is None:
            if require_unit:
                continue
            if ref_spec.get("known") or unit_key in _NON_NUMERIC_KEYS:
                if _unit_equivalent(value, unit, number, None):
                    return True
            continue
        if _unit_equivalent(value, unit, number, text_unit):
            return True
    if ref_spec.get("known") and ref_spec.get("dimension") == "amount":
        for number, text_unit, _multiplier in _iter_numbers_with_currency_prefix(text):
            if text_unit is None and unit_dimension(unit) == "amount":
                if _unit_equivalent(value, unit, number, None):
                    return True
    # A currency-prefixed amount ("$147 price target") already carries its
    # unit in the prefix. A trailing descriptive noun such as "price" /
    # "target" / "index" must not override the currency for a currency ref,
    # while a `price` ref keeps matching the trailing noun (pre-existing
    # behavior). The prefix currency must match the ref currency.
    if ref_spec.get("known") and ref_spec.get("dimension") in {"amount", "price"}:
        normalized_text = _normalize_decimal_space(text)
        for match in _NUMBER_PATTERN.finditer(normalized_text):
            if _is_ticker_date_token(normalized_text, match):
                continue
            tail = normalized_text[match.end() : match.end() + 64]
            text_unit = _match_unit_suffix(tail, extra_units=extra_units)
            if text_unit is None or unit_dimension(text_unit) != "price":
                continue
            currency = _currency_prefix_before(text, match)
            if not currency:
                continue
            raw = match.group(0).replace(",", "")
            try:
                number = float(raw)
            except ValueError:
                continue
            if _unit_equivalent(value, unit, number, currency):
                return True
    # Per-share labels such as "$/share" / "USD/share" / "per share" are not
    # registered units, but their base currency is: the text "$311.50" carries
    # the currency as a PREFIX, so the suffix scan above sees text_unit=None.
    # Only per-share labels take this path; a plain "$ million" or "%" label
    # must still go through the normal known-unit comparison.
    if (
        unit_text
        and not ref_spec.get("known")
        and not _is_literal_extra_unit(unit_key)
        and _per_share_unit_base(unit_key)
    ):
        for match in _CURRENCY_AMOUNT_PATTERN.finditer(text or ""):
            # A per-share quote is a bare currency amount: "$311.50" /
            # "$262 target". If a scale suffix follows ("$311.50 million"),
            # this is not a per-share figure and must not match.
            tail = (text or "")[match.end() : match.end() + 64]
            if _match_unit_suffix(tail) is not None:
                continue
            number_text = match.group("number").replace(",", "")
            try:
                number = float(number_text)
            except ValueError:
                continue
            if match.group("sign") == "-" and number >= 0:
                number = -number
            if _unit_equivalent(value, unit, number, _currency_token(match.group(0))):
                return True
    if _english_number_word_unit_match(value, unit_text, text):
        return True
    if _roman_numeral_unit_match(value, unit_text, text):
        return True
    return False


def _currency_token(matched: str) -> str:
    """Extract the currency marker from a ``_CURRENCY_AMOUNT_PATTERN`` match."""
    marker = re.match(
        r"[-+]?\s*(US\$|HK\$|A\$|USD|RMB|CNY|HKD|JPY|EUR|GBP|\$|¥|€|£)",
        matched or "",
        re.IGNORECASE,
    )
    return marker.group(1) if marker else ""


def _currency_prefix_before(text: str, match: re.Match[str]) -> str:
    """Return the currency marker immediately before a number match, if any."""
    start = match.start()
    prefix = text[max(0, start - 8) : start]
    marker = re.search(
        r"(US\$|HK\$|A\$|USD|RMB|CNY|HKD|JPY|EUR|GBP|\$|¥|€|£)\s*$",
        prefix,
        re.IGNORECASE,
    )
    return marker.group(1) if marker else ""


def _is_literal_extra_unit(unit_key: str) -> bool:
    return unit_key in {_unit_key(token) for token in _EXTRA_LITERAL_UNITS}


def _per_share_unit_base(key: str) -> str:
    """Return the base unit key of a per-share label (``元/股`` -> ``元``)."""
    for suffix in ("/股", "／股", "/share", " per share"):
        if key.endswith(suffix):
            return key[: -len(suffix)].strip()
    return ""


# Period qualifiers that describe a cadence, not a different unit:
# "$ million per quarter" / "$ million a quarter" / "$ million/quarter".
_PERIOD_QUALIFIER_RE = re.compile(
    r"\s*(?:/\s*|per\s+|a\s+|an\s+|each\s+)\s*(?:quarter|year|month|week|day|annum)s?\s*$",
    re.IGNORECASE,
)


def _strip_period_qualifier(unit_text: str) -> str:
    """Strip a trailing cadence qualifier (``per quarter`` / ``a year``)."""
    text = str(unit_text or "").strip()
    stripped = _PERIOD_QUALIFIER_RE.sub("", text).strip()
    return stripped if stripped and stripped != text else ""


# Descriptive qualifiers that prefix a registered count/duration unit:
# "report days" / "trading days" / "business days" / "calendar days".
_COUNT_QUALIFIER_PREFIXES = (
    "report ",
    "trading ",
    "business ",
    "calendar ",
    "consecutive ",
    "report_",
    "trading_",
)


def _strip_count_qualifier(unit_text: str) -> str:
    """Strip a leading qualifier word from a count/duration label."""
    text = str(unit_text or "").strip()
    lowered = text.casefold()
    for prefix in _COUNT_QUALIFIER_PREFIXES:
        if lowered.startswith(prefix):
            stripped = text[len(prefix) :].strip()
            if stripped:
                return stripped
    return ""


def _direction_infers_sign(quote: str, start: int, end: int) -> bool:
    """Check the local clause around a magnitude match for a direction word."""
    text = quote or ""
    left = max(
        (text.rfind(sep, 0, start) for sep in "，,。；;！!？?\n"),
        default=-1,
    )
    clause_start = 0 if left < 0 else left + 1
    rights = [text.find(sep, end) for sep in "，,。；;！!？?\n"]
    rights = [index for index in rights if index >= 0]
    clause_end = min(rights) if rights else len(text)
    clause = text[clause_start:clause_end]
    negative = bool(_NEGATIVE_DIRECTION_PATTERN.search(clause))
    positive = bool(_POSITIVE_DIRECTION_PATTERN.search(clause))
    return negative and not positive


def _clause_for_span(text: str, start: int, end: int) -> str:
    left = max((text.rfind(sep, 0, start) for sep in "，,。；;！!？?\n"), default=-1)
    clause_start = 0 if left < 0 else left + 1
    rights = [text.find(sep, end) for sep in "，,。；;！!？?\n"]
    rights = [index for index in rights if index >= 0]
    clause_end = min(rights) if rights else len(text)
    return text[clause_start:clause_end]


def _match_negative_direction(
    value: float,
    unit: str,
    quote: str,
    *,
    require_unit: bool = False,
    metric: str = "",
) -> dict[str, Any] | None:
    """Negative value whose magnitude appears in quote with a dropping word."""
    if not quote or value >= 0:
        return None
    if not _direction_allows_sign_inference(metric, unit):
        return None
    magnitude = abs(value)
    extra_units = _extra_unit_tokens(str(unit or ""))
    for match in _NUMBER_PATTERN.finditer(quote):
        if _is_ticker_date_token(quote, match):
            continue
        raw = match.group(0).replace(",", "")
        try:
            number = float(raw)
        except ValueError:
            continue
        if number < 0:
            continue
        tail = quote[match.end() : match.end() + 64]
        text_unit = _match_unit_suffix(tail, extra_units=extra_units)
        if require_unit and text_unit is None:
            continue
        if not _unit_equivalent(magnitude, unit, number, text_unit):
            continue
        if not _direction_infers_sign(quote, match.start(), match.end()):
            continue
        clause = quote[max(0, match.start() - 40) : min(len(quote), match.end() + 12)]
        return {"magnitude": magnitude, "context": clause, "number": number}
    return None


def _opposite_direction_mentions(
    value: float, unit: str, quote: str, *, metric: str = ""
) -> list[dict[str, Any]]:
    """Return magnitude matches whose clause has an explicit opposite direction.

    Direction words only infer/conflict sign for signed change metrics
    (涨跌幅/change/return/同比...) or direction-bearing magnitude metrics
    (涨幅/回撤...). Non-signed counts/durations/quantities and generic
    magnitude metrics are never rejected as opposite_direction. A quoted
    number that already carries the same sign as the ref (for example
    ``-26.436`` vs ``-26.44``) also wins over an adjacent direction word.
    """
    if not quote or value == 0:
        return []
    metric_class = _direction_metric_class(metric, unit)
    if metric_class == "none" and not _unit_allows_sign_inference(unit):
        return []
    magnitude = abs(value)
    extra_units = _extra_unit_tokens(str(unit or ""))
    dim = unit_dimension(unit)
    skip_unsigned_amount = dim == "amount" and value > 0
    hits: list[dict[str, Any]] = []
    for match in _NUMBER_PATTERN.finditer(quote):
        if _is_ticker_date_token(quote, match):
            continue
        raw = match.group(0).replace(",", "")
        try:
            number = float(raw)
        except ValueError:
            continue
        tail = quote[match.end() : match.end() + 64]
        text_unit = _match_unit_suffix(tail, extra_units=extra_units)
        if not _unit_equivalent(magnitude, unit, abs(number), text_unit, allow_ratio_scale=False):
            continue
        if number < 0 and value < 0:
            # The quote itself is signed negative and agrees with the ref;
            # a nearby positive word (e.g. "增长 -26.4") is not a conflict.
            continue
        if number < 0 and value > 0 and metric_class in {
            "signed",
            "positive_magnitude",
        }:
            clause = _clause_for_span(quote, match.start(), match.end())
            hits.append({"number": number, "clause": clause})
            continue
        clause = _clause_for_span(quote, match.start(), match.end())
        negative = bool(_NEGATIVE_DIRECTION_PATTERN.search(clause))
        positive = bool(_POSITIVE_DIRECTION_PATTERN.search(clause))
        if value < 0:
            if not (positive and not negative):
                continue
            if metric_class in {"signed", "positive_magnitude"} or (
                metric_class == "none" and _unit_allows_sign_inference(unit)
            ):
                hits.append({"number": number, "clause": clause})
        else:
            if not (negative and not positive):
                continue
            if skip_unsigned_amount:
                continue
            if metric_class in {"signed", "positive_magnitude"}:
                hits.append({"number": number, "clause": clause})
    return hits


def _approximation_claims_in_text(
    value: float,
    unit: str,
    text: str,
) -> list[dict[str, Any]]:
    """Parse approximation anchors (千万级/近九成/近52万手/近千万) in text."""
    if not text:
        return []
    unit_key = _unit_key(unit)
    claims: list[dict[str, Any]] = []

    def _add(expression: str, bound_raw: float, bound_unit: str, semantics: str) -> None:
        bound = _threshold_to_ref_unit(bound_raw, bound_unit, unit)
        if bound is None:
            return
        if not _numbers_match(abs(value), [abs(bound)], relative_tolerance=1e-4):
            return
        claims.append(
            {
                "expression": expression,
                "semantics": semantics,
                "bound": bound,
                "quote_unit": bound_unit,
                "ref_unit": unit,
            }
        )

    amount_unit = unit_dimension(unit) == "amount"
    for pattern, target_unit, multiplier in _APPROX_LEVEL_PATTERNS:
        if not amount_unit:
            continue
        for match in pattern.finditer(text):
            _add(match.group(0), multiplier, target_unit, "approx")
    if unit_key == _unit_key("万手"):
        for match in _HAND_LEVEL_PATTERN.finditer(text):
            if _unit_key(match.group(0)) == unit_key:
                _add(match.group(0), 1.0, "万手", "approx")
    for match in _HAND_APPROX_PATTERN.finditer(text):
        prefix = text[max(0, match.start() - 6) : match.start()]
        prefix_match = re.search(_GENERIC_APPROX_PREFIX, prefix, re.IGNORECASE)
        if not prefix_match:
            continue
        number = _parse_chinese_number(match.group("number"))
        if number is None:
            continue
        hand_unit = match.group("unit")
        if unit_key != _unit_key(hand_unit):
            continue
        _add(
            match.group(0).lstrip(),
            number,
            hand_unit,
            _threshold_semantics(prefix_match.group(0), hand_unit),
        )
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")?\s*"
        r"(?P<number>[零〇一二三四五六七八九十百千万亿两]+)\s*"
        r"(?P<unit>亿元|亿|万元|万|元)?",
        text,
        re.IGNORECASE,
    ):
        number_text = match.group("number")
        if not any(char in number_text for char in "百千万亿"):
            continue
        prefix = match.group("prefix") or ""
        if not prefix and not match.group("unit"):
            continue
        # A bare magnitude token such as ``万元`` / ``万`` (no numeral or
        # threshold prefix) is a unit label, not an approximation claim:
        # ``万`` + ``元`` would otherwise parse as an exact 1 元 claim.
        has_digit_or_leading_numeral = bool(
            re.match(r"[一二三四五六七八九十两]|零", number_text)
        ) or bool(prefix)
        if not has_digit_or_leading_numeral:
            continue
        if not prefix and number_text in {"万", "亿"}:
            continue
        parsed = _parse_chinese_number(number_text)
        if parsed is None or parsed == 0:
            continue
        quote_unit = match.group("unit") or "元"
        if _threshold_to_ref_unit(parsed, quote_unit, unit) is None:
            continue
        _add(match.group(0).strip(), parsed, quote_unit, _threshold_semantics(prefix, quote_unit))
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")?\s*"
        r"(?P<number>[一二三四五六七八九十两\d]+)\s*(?P<unit>成)",
        text,
    ):
        prefix = match.group("prefix") or ""
        parsed = _parse_chinese_number(match.group("number"))
        if parsed is None or not (0 < parsed <= 10):
            continue
        _add(match.group(0).strip(), parsed, "成", _threshold_semantics(prefix, "成"))
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")\s*"
        r"(?P<number>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>%|％)",
        text,
        re.IGNORECASE,
    ):
        try:
            number = float(match.group("number").replace(",", ""))
        except ValueError:
            continue
        _add(
            match.group(0).strip(),
            number,
            match.group("unit"),
            _threshold_semantics(match.group("prefix"), match.group("unit")),
        )
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")\s*"
        r"(?P<number>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>亿元|万元|元|亿美元|美元)",
        text,
        re.IGNORECASE,
    ):
        try:
            number = float(match.group("number").replace(",", ""))
        except ValueError:
            continue
        _add(
            match.group(0).strip(),
            number,
            match.group("unit"),
            _threshold_semantics(match.group("prefix"), match.group("unit")),
        )
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")?\s*"
        r"(?P<number>\d[\d,]*(?:\.\d+)?|[零〇一二三四五六七八九十百千万亿两]+)\s*"
        r"(?P<unit>家|户|个|笔|条|次)",
        text,
        re.IGNORECASE,
    ):
        prefix = match.group("prefix") or ""
        number_text = match.group("number")
        if not prefix and not any(char in number_text for char in "百千万亿"):
            continue
        if not prefix and not any(
            char.isdigit() or char in "零〇一二三四五六七八九两"
            for char in number_text
        ):
            continue
        parsed = _parse_chinese_number(number_text)
        if parsed is None or parsed == 0:
            continue
        quote_unit = match.group("unit")
        if _threshold_to_ref_unit(parsed, quote_unit, unit) is None:
            continue
        _add(
            match.group(0).strip(),
            parsed,
            quote_unit,
            _threshold_semantics(prefix, quote_unit),
        )
    seen: set[tuple[float, str]] = set()
    unique: list[dict[str, Any]] = []
    for claim in claims:
        key = (round(float(claim["bound"]), 6), str(claim["semantics"]))
        if key in seen:
            continue
        seen.add(key)
        unique.append(claim)
    return unique


def _approximation_claims(ref: Mapping[str, Any]) -> list[dict[str, Any]]:
    quote = str(ref.get("quote") or "").strip()
    if not quote:
        return []
    try:
        value = _parse_number(ref.get("value"))
    except (TypeError, ValueError):
        return []
    return _approximation_claims_in_text(value, str(ref.get("unit") or ""), quote)


def _approximation_anchors_in_text(
    value: float,
    unit: str,
    text: str,
) -> list[dict[str, Any]]:
    """All approximation anchors in text regardless of whether they equal value."""
    if not text:
        return []
    unit_key = _unit_key(unit)
    anchors: list[dict[str, Any]] = []
    amount_unit = unit_dimension(unit) == "amount"

    def _add(expression: str, bound: float) -> None:
        anchors.append({"expression": expression, "anchor_value": bound})

    for pattern, target_unit, multiplier in _APPROX_LEVEL_PATTERNS:
        if not amount_unit:
            continue
        for match in pattern.finditer(text):
            bound = _threshold_to_ref_unit(multiplier, target_unit, unit)
            if bound is not None:
                _add(match.group(0), bound)
    if unit_key == _unit_key("万手"):
        for match in _HAND_LEVEL_PATTERN.finditer(text):
            if _unit_key(match.group(0)) == unit_key:
                _add(match.group(0), 1.0)
    for match in _HAND_APPROX_PATTERN.finditer(text):
        prefix = text[max(0, match.start() - 6) : match.start()]
        if not re.search(_GENERIC_APPROX_PREFIX, prefix, re.IGNORECASE):
            continue
        hand_unit = match.group("unit")
        if unit_key != _unit_key(hand_unit):
            continue
        parsed = _parse_chinese_number(match.group("number"))
        if parsed is not None and parsed > 0:
            _add(match.group(0).lstrip(), parsed)
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")?\s*"
        r"(?P<number>[一二三四五六七八九十两\d]+)\s*(?P<unit>成)",
        text,
    ):
        parsed = _parse_chinese_number(match.group("number"))
        if parsed is not None and 0 < parsed <= 10:
            bound = _threshold_to_ref_unit(parsed, "成", unit)
            if bound is not None:
                _add(match.group(0).strip(), bound)
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")\s*"
        r"(?P<number>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>%|％)",
        text,
        re.IGNORECASE,
    ):
        try:
            number = float(match.group("number").replace(",", ""))
        except ValueError:
            continue
        bound = _threshold_to_ref_unit(number, match.group("unit"), unit)
        if bound is not None:
            _add(match.group(0).strip(), bound)
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")\s*"
        r"(?P<number>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>亿元|万元|元|亿美元|美元)",
        text,
        re.IGNORECASE,
    ):
        try:
            number = float(match.group("number").replace(",", ""))
        except ValueError:
            continue
        bound = _threshold_to_ref_unit(number, match.group("unit"), unit)
        if bound is not None:
            _add(match.group(0).strip(), bound)
    for match in re.finditer(
        r"(?P<prefix>" + _GENERIC_APPROX_PREFIX + r")?\s*"
        r"(?P<number>[零〇一二三四五六七八九十百千万亿两]+)\s*"
        r"(?P<unit>亿元|亿|万元|万|元)?",
        text,
        re.IGNORECASE,
    ):
        number_text = match.group("number")
        if not any(char in number_text for char in "百千万亿"):
            continue
        prefix = match.group("prefix") or ""
        if not prefix and not match.group("unit"):
            continue
        # Bare unit/magnitude tokens ("万元", "亿", "万") are labels, not
        # approximation anchors; skip them to avoid bogus 1-元/1-万元 anchors.
        has_digit_or_leading_numeral = bool(
            re.match(r"[一二三四五六七八九十两零]", number_text)
        ) or bool(prefix)
        if not has_digit_or_leading_numeral or number_text in {"万", "亿"}:
            continue
        parsed = _parse_chinese_number(number_text)
        if parsed is None or parsed == 0:
            continue
        quote_unit = match.group("unit") or "元"
        bound = _threshold_to_ref_unit(parsed, quote_unit, unit)
        if bound is not None:
            _add(match.group(0).strip(), bound)
    unique: list[dict[str, Any]] = []
    seen: set[tuple[float, str]] = set()
    for anchor in anchors:
        key = (round(abs(float(anchor["anchor_value"])), 6), str(anchor["expression"]))
        if key in seen:
            continue
        seen.add(key)
        unique.append(anchor)
    return unique


def _precision_failure_detail(value: float, unit: str, quote: str) -> dict[str, Any] | None:
    """Detect a precise reported value derived from an approximate concept."""
    if not quote:
        return None
    if _strict_literal_present(value, unit, quote):
        return None
    candidates: list[dict[str, Any]] = []
    for anchor in _approximation_anchors_in_text(value, unit, quote):
        bound = abs(float(anchor["anchor_value"]))
        if bound <= 0:
            continue
        magnitude = abs(value)
        if _numbers_match(magnitude, [bound], relative_tolerance=1e-4):
            continue
        if magnitude <= 0:
            continue
        relative = abs(magnitude - bound) / max(magnitude, 1e-9)
        # Only a near-miss of the anchor counts as "concept turned into a
        # precise figure" (89.3 vs 近九成, 1050 vs 千万级). A 10x error such as
        # 63.8 vs 超70% is handled by the scale probe instead.
        if relative <= 0.06:
            candidates.append(
                {"expression": anchor["expression"], "anchor_value": bound}
            )
    if not candidates:
        return None
    return {"approximate_anchors": candidates}


def _anchor_scale_candidate(
    value: float,
    unit: str,
    quote: str,
) -> dict[str, Any] | None:
    """Detect 10x/0.1x of an approximation anchor (10000 vs 千万级, 520 vs 近52万手)."""
    magnitude = abs(value)
    if magnitude <= 0:
        return None
    for anchor in _approximation_anchors_in_text(value, unit, quote):
        bound = abs(float(anchor["anchor_value"]))
        if bound <= 0:
            continue
        for scaled in (bound * 10.0, bound / 10.0):
            if _numbers_match(magnitude, [scaled], relative_tolerance=1e-2):
                suggested = bound if value >= 0 else -bound
                return {
                    "expression": anchor["expression"],
                    "anchor_value": bound,
                    "suggested_value": suggested,
                }
    return None


def _cross_dimension_conflict_in_text(
    value: float,
    unit: str,
    text: str,
    *,
    max_matches: int | None = None,
) -> dict[str, Any] | None:
    """Same magnitude present with a known unit of a different dimension."""
    ref_spec = _unit_known_spec(unit)
    dimension = ref_spec.get("dimension")
    if not ref_spec.get("known") or not dimension or not text:
        return None
    unit_key = _unit_key(unit)
    magnitude = abs(value)
    extra_units = _extra_unit_tokens(str(unit or ""))
    seen = 0
    for match in _NUMBER_PATTERN.finditer(text):
        seen += 1
        if max_matches is not None and seen > max_matches:
            break
        if _is_ticker_date_token(text, match):
            continue
        raw = match.group(0).replace(",", "")
        try:
            number = float(raw)
        except ValueError:
            continue
        tail = text[match.end() : match.end() + 64]
        text_unit = _match_unit_suffix(tail, extra_units=extra_units)
        if text_unit is None or _unit_key(text_unit) == unit_key:
            continue
        text_spec = _unit_known_spec(text_unit)
        if not text_spec.get("known"):
            continue
        if text_spec.get("dimension") == dimension:
            continue
        if not _numbers_match(abs(number), [magnitude], relative_tolerance=1e-2):
            continue
        return {
            "value": abs(number),
            "text_unit": text_unit,
            "text_dimension": text_spec.get("dimension"),
            "context": text[max(0, match.start() - 30) : match.end() + 30].replace("\n", " "),
        }
    return None


def _strict_literal_present(value: float, unit: str, text: str) -> bool:
    """Whether ``value unit`` appears in text at sub-0.01% precision."""
    if not text:
        return False
    extra_units = _extra_unit_tokens(str(unit or ""))
    unit_key = _unit_key(unit)
    tolerance = max(abs(value) * 1e-4, 0.005)
    for number, text_unit, _multiplier in _iter_numbers_with_unit_labels(
        text, extra_units=extra_units
    ):
        if text_unit is None or _unit_key(text_unit) != unit_key:
            continue
        if abs(abs(number) - abs(value)) <= tolerance:
            return True
    return False


def _match_direct_in_text(
    value: float,
    unit: str,
    text: str,
    *,
    require_unit: bool = False,
    detect_conflicts: bool = True,
    metric: str = "",
) -> dict[str, Any]:
    """Analyze one text blob for a direct quotation of ``value unit``."""
    result: dict[str, Any] = {
        "matched": False,
        "exact": False,
        "sign_inferred": False,
        "negative_magnitude": False,
        "approximate": None,
        "opposite": None,
        "precision": None,
        "anchor_scale": None,
        "cross": None,
    }
    if not text:
        return result
    if detect_conflicts:
        opposite = _opposite_direction_mentions(value, unit, text, metric=metric)
        if opposite:
            result["opposite"] = opposite[0]
            return result
    claims = _approximation_claims_in_text(value, unit, text)
    if claims:
        result["matched"] = True
        result["approximate"] = claims[0]
        return result
    if detect_conflicts:
        precision = _precision_failure_detail(value, unit, text)
        if precision is not None:
            result["precision"] = precision
            return result
    exact = _scan_value_with_unit(value, unit, text, require_unit=require_unit)
    sign_inferred = False
    negative_magnitude = False
    if not exact and value < 0:
        negative = _match_negative_direction(
            value, unit, text, require_unit=require_unit, metric=metric
        )
        if negative is not None:
            exact = True
            sign_inferred = True
    if not exact and value > 0:
        if _scan_value_with_unit(-value, unit, text, require_unit=require_unit):
            exact = True
            negative_magnitude = True
    if exact:
        result["matched"] = True
        result["exact"] = True
        result["sign_inferred"] = sign_inferred
        result["negative_magnitude"] = negative_magnitude
        return result
    if not detect_conflicts:
        return result
    anchor_scale = _anchor_scale_candidate(value, unit, text)
    if anchor_scale is not None:
        result["anchor_scale"] = anchor_scale
        return result
    cross = _cross_dimension_conflict_in_text(value, unit, text)
    if cross is not None:
        result["cross"] = cross
        return result
    return result


def _probe_scale_candidates(
    ref: Mapping[str, Any],
    value: float,
    unit: str,
    texts: Sequence[str],
    quote: str,
    evidence_view: Any,
    evidence_ids: Sequence[str],
) -> dict[str, Any] | None:
    """Probe same-dimension known-unit 10x / 0.1x candidates."""
    spec = _unit_known_spec(unit)
    if not spec.get("known") or not spec.get("dimension"):
        return None
    dimension = spec["dimension"]
    targets = _candidate_values(abs(value), unit)
    candidates: list[dict[str, Any]] = []
    extra_units = _extra_unit_tokens(str(unit or ""))

    def _consider(
        number: float, text_unit: str | None, source: str, context: str, evidence_id: str
    ) -> None:
        if number == 0:
            return
        if text_unit is None and source == "quote" and dimension != "amount":
            return
        text_spec = _unit_known_spec(text_unit) if text_unit else None
        if text_unit is not None:
            if not text_spec or not text_spec.get("known"):
                return
            if text_spec.get("dimension") != dimension:
                return
            base_number = number * float(text_spec.get("multiplier") or 1.0)
        else:
            base_number = number * (spec.get("multiplier") or 1.0)
        for target in targets:
            if target == 0:
                continue
            for scaled, label in ((target * 10, 10), (target / 10, 0.1)):
                if not _numbers_match(abs(base_number), [abs(scaled)], relative_tolerance=1e-2):
                    continue
                expected = abs(base_number) / (spec.get("multiplier") or 1.0)
                if value < 0:
                    expected = -expected
                diff = abs(abs(base_number) - abs(scaled)) / max(abs(scaled), 1e-9)
                candidates.append(
                    {
                        "evidence_id": evidence_id,
                        "value": expected,
                        "raw_value": abs(base_number),
                        "context": context[:240],
                        "relative_diff": diff,
                        "scale": label,
                        "source": source,
                    }
                )

    if quote:
        for number, text_unit, _multiplier in _iter_numbers_with_unit_labels(
            quote, extra_units=extra_units
        ):
            if text_unit is None:
                if dimension == "amount":
                    _consider(number, None, "quote", quote, "")
            else:
                _consider(number, text_unit, "quote", quote, "")
        if dimension == "amount":
            for number, text_unit, _mult in _iter_numbers_with_currency_prefix(quote):
                if text_unit is None:
                    _consider(number, None, "quote", quote, "")
    for index, evidence_id in enumerate(evidence_ids):
        text = texts[index] if index < len(texts) else _evidence_text(evidence_view, evidence_id)
        scanned = 0
        for number, text_unit, _mult in _iter_numbers_with_unit_labels(
            text, extra_units=extra_units
        ):
            scanned += 1
            if scanned > 4000:
                break
            if text_unit is None:
                continue
            _consider(number, text_unit, "evidence", text[:240], evidence_id)
    if not candidates:
        return None
    unique: list[dict[str, Any]] = []
    seen: set[tuple[str, float, str]] = set()
    for item in candidates:
        key = (
            str(item.get("source")),
            round(float(item.get("value") or 0.0), 6),
            str(item.get("evidence_id") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    unique.sort(key=lambda item: item["relative_diff"])
    best = unique[0]
    distinct_values = {round(abs(float(item["value"])), 6) for item in unique}
    return {
        "best": best,
        "candidates": unique,
        "ambiguous": len(distinct_values) > 1,
    }


def _threshold_claims(ref: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return parsed threshold expressions from a ref's quote.

    The ref value is compared with the bound in the ref's own unit, so
    ``超千万元`` + ``unit=万元`` yields a bound of 1000. Only the bound itself
    is accepted; this is a bound claim, not an exact observed value.
    """
    quote = str(ref.get("quote") or "")
    ref_unit = str(ref.get("unit") or "")
    claims: list[dict[str, Any]] = []
    for match in _THRESHOLD_AMOUNT_PATTERN.finditer(quote):
        prefix = match.group("prefix") or ""
        number_text = match.group("number") or ""
        quote_unit = match.group("unit") or ""
        if (
            not prefix
            and not _is_cheng_percent_unit(quote_unit)
            and not any(char in number_text for char in "百千万亿")
        ):
            continue
        if not prefix and not any(
            char.isdigit() or char in "零〇一二三四五六七八九两"
            for char in number_text
        ):
            # A bare unit label such as "（万元）" is not a threshold claim.
            continue
        if not quote_unit and any(
            char in number_text for char in "百千万亿"
        ):
            # A bare magnitude such as 千万 means 元 in an amount context.
            quote_unit = "元"
        number = _parse_chinese_number(number_text)
        if number is None or number == 0:
            continue
        bound = _threshold_to_ref_unit(number, quote_unit, ref_unit)
        if bound is None:
            continue
        claims.append(
            {
                "expression": match.group(0).strip(),
                "semantics": _threshold_semantics(prefix, quote_unit),
                "bound": bound,
                "quote_unit": quote_unit,
                "ref_unit": ref_unit,
            }
        )
    return claims


def _matching_threshold_claim(ref: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return a threshold claim whose bound matches the ref value."""
    value = _parse_number(ref.get("value"))
    if value is None:
        return None
    for claim in _threshold_claims(ref):
        bound = float(claim["bound"])
        tolerance = 0.1 if claim["semantics"] == "approx" else 1e-2
        if _numbers_match(
            abs(value), [abs(bound)], relative_tolerance=tolerance
        ):
            return claim
    return None


_DERIVED_METRIC_PATTERN = re.compile(
    r"(?:"
    r"\b(?:ratio|rate|margin|turnover|coverage|percent|pct)\b"
    r"|debt[-\s]?to"
    r"|to[-\s]?(?:assets|equity|liabilities)"
    r"|per[-\s]?share"
    r"|%"
    r")",
    re.I,
)


def _quote_has_derived_marker(quote: Any) -> bool:
    folded = str(quote or "").casefold()
    if any(m in folded for m in ("derived", "derived:", "derived：", "计算公式", "计算过程", "计算式", "公式:", "公式：", "计算结果")):
        return True
    if any(m in folded for m in ("计算", "公式", "推算", "推导")):
        if re.search(r"按.*计算", folded) or re.search(r"根据.*计算", folded) or re.search(r"用.*计算", folded):
            return False
        # A source-side parenthetical annotation such as "（计算值）" is part of
        # the evidence text (the provider already computed the value), not the
        # model's own derivation. Only an inline "计算方式/计算值" marker outside
        # a parenthetical routes the ref to the derived path.
        stripped = re.sub(r"[（(][^）)]*[）)]", "", folded)
        if any(m in stripped for m in ("计算", "公式", "推算", "推导")):
            return True
        return False
    return False


def _looks_derived(ref: Mapping[str, Any]) -> bool:
    metric = str(ref.get("metric") or "").casefold()
    if any(
        marker in metric
        for marker in (
            "sum",
            "total",
            "count",
            "concentration",
            "合计",
            "汇总",
        )
    ):
        return True
    if _DERIVED_METRIC_PATTERN.search(metric):
        return True
    # 模型常把计算过程写在 quote 里（例如 "Derived: A / B"），但漏填 formula。
    if _quote_has_derived_marker(ref.get("quote")):
        return True
    return _quote_has_calculation(ref)


def _quote_scale_candidate(
    ref: Mapping[str, Any],
    value: float,
) -> dict[str, Any] | None:
    quote = str(ref.get("quote") or "")
    if not quote:
        return None
    unit = str(ref.get("unit") or "")
    unit_multiplier = _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit), 1.0) or 1.0
    targets = _candidate_values(abs(value), unit)
    best = None
    for amount in _quote_amounts_for_dimension(quote, unit_dimension(unit)):
        magnitude = abs(amount)
        for target in targets:
            for scaled, label in ((target * 10, 10), (target / 10, 0.1)):
                if not _numbers_match(magnitude, [scaled]):
                    continue
                expected = magnitude / unit_multiplier
                if value < 0:
                    expected = -expected
                diff = abs(magnitude - scaled) / max(abs(scaled), 1e-9)
                if best is None or diff < best["relative_diff"]:
                    best = {
                        "evidence_id": "",
                        "value": expected,
                        "context": quote[:240],
                        "relative_diff": diff,
                        "scale": label,
                        "source": "quote",
                    }
    return best


def _safe_scale_candidate(
    scale_matches: list[dict[str, Any]],
    closest_matches: list[dict[str, Any]],
    value: float,
) -> dict[str, Any] | None:
    """Return a 10x candidate only when it is essentially exact and unambiguous."""
    if len(scale_matches) != 1:
        return None
    candidate = scale_matches[0]
    scale = candidate.get("scale")
    try:
        scale = float(scale)
        candidate_value = abs(float(candidate["value"]))
    except (TypeError, ValueError, KeyError):
        return None
    if scale <= 0:
        return None
    # scale=0.1 means the evidence value is 1/10 of the reported value.
    expected_report = candidate_value / scale
    scaled_diff = abs(abs(value) - expected_report) / max(abs(value), 1e-9)
    if scaled_diff > 1e-3:
        return None
    non_scale_diffs = [
        float(item["relative_diff"])
        for item in closest_matches
        if not item.get("scale") and item.get("source") != "quote"
    ]
    if non_scale_diffs and min(non_scale_diffs) <= max(scaled_diff * 3, 1e-3):
        return None
    return candidate


_DIMENSION_LABEL_KEYS = {
    "amount": "validation.data_refs.dimension_amount",
    "quantity": "validation.data_refs.dimension_quantity",
    "ratio": "validation.data_refs.dimension_ratio",
    "period": "validation.data_refs.dimension_period",
    "count": "validation.data_refs.dimension_count",
    "area": "validation.data_refs.dimension_area",
    "price": "validation.data_refs.dimension_price",
    "flag": "validation.data_refs.dimension_flag",
}


def _unsupported_unit_suggestion(
    ref: Mapping[str, Any],
    details: Mapping[str, Any],
) -> str:
    """Build a dimension-aware suggestion for an unrecognized unit.

    The wording must not promise that a verbatim quote alone verifies the
    value: for numeric refs the value still has to be located in the evidence.
    """
    unit = str(ref.get("unit") or "")
    dimension = unit_dimension(unit) or _infer_metric_dimension(
        ref.get("metric"), ref.get("basis")
    )
    examples = _SUGGESTION_EXAMPLES.get(dimension, "亿元 / 万元 / % / 日期")
    try:
        value_text = f"{_parse_number(ref.get('value')):g}"
    except (TypeError, ValueError):
        value_text = str(ref.get("value"))
    try:
        from tradingagents.utils import get_i18n

        i18n = get_i18n()
        label = i18n.t(
            _DIMENSION_LABEL_KEYS.get(
                dimension, "validation.data_refs.dimension_unknown"
            )
        )
        message = i18n.t(
            "validation.data_refs.unsupported_unit",
            unit=unit,
            dimension_label=label,
            examples=examples,
            value=value_text,
        )
        closest = (details.get("closest_matches") or [])[:1]
        if closest:
            nearest = closest[0]
            try:
                nearest_value = f"{float(nearest.get('value')):g}"
            except (TypeError, ValueError):
                nearest_value = str(nearest.get("value"))
            message += " " + i18n.t(
                "validation.data_refs.unsupported_unit_closest",
                value=nearest_value,
                evidence_id=nearest.get("evidence_id") or "-",
            )
        return message
    except Exception:  # noqa: BLE001 - suggestion must never fail a role
        return (
            f"unit {unit!r} is not recognized; use a recognized unit "
            f"({examples}); a quote cannot replace locating the value "
            f"({value_text}) in the evidence"
        )


def _build_rejection(
    ref: Mapping[str, Any],
    failure_kind: str,
    reason: str,
    evidence_view: Any,
    *,
    evidence_ids: Sequence[str] | None = None,
    source_path_value: Any = None,
    reason_code: str = "",
    suggestion_adjustment: Mapping[str, Any] | None = None,
    suggestion: str = "",
    extra: Mapping[str, Any] | None = None,
    include_closest: bool = True,
) -> dict[str, Any]:
    try:
        value = _parse_number(ref.get("value"))
    except (TypeError, ValueError):
        value = 0.0
    unit = str(ref.get("unit") or "")
    cited = list(evidence_ids or ref.get("evidence_ids") or [])
    details: dict[str, Any] = {
        "ref_id": str(ref.get("ref_id") or ""),
        "failure_kind": failure_kind,
        "reason_code": reason_code or failure_kind,
        "reason": reason,
        "report": _report_snapshot(ref),
        "quote": ref.get("quote") or "",
        "evidence_ids": cited,
        "closest_matches": [],
        "suggestion": suggestion,
        "suggestion_adjustment": dict(suggestion_adjustment) if suggestion_adjustment else None,
    }
    if details["suggestion_adjustment"] is not None:
        details["suggestion_adjustment"].setdefault("evidence_ids", cited)
    if source_path_value is not None:
        details["source_path_value"] = source_path_value
    if extra:
        for key, item in extra.items():
            if key not in details:
                details[key] = item
    if include_closest and evidence_view is not None and cited:
        details["closest_matches"] = _closest_number_matches(
            value, unit, cited, evidence_view, limit=5
        )

    if failure_kind == "value_not_found":
        claim = _matching_threshold_claim(ref)
        if claim is None:
            # Keep threshold diagnostics useful for a wrong bound (e.g. a
            # single "超千万元" claim when the ref wrote 1 万元), but never
            # attach an unrelated claim from a multi-claim quote: prefer a
            # same-unit claim whose bound is closest to the reported value.
            claims = _threshold_claims(ref)
            if len(claims) == 1:
                claim = claims[0]
            elif claims:
                ref_unit_key = _unit_key(str(ref.get("unit") or ""))
                same_unit = [
                    item
                    for item in claims
                    if _unit_key(str(item.get("quote_unit") or "")) == ref_unit_key
                ]
                pool = same_unit or claims
                try:
                    reported = abs(float(ref.get("value")))
                except (TypeError, ValueError):
                    reported = None
                if reported is not None:
                    claim = min(
                        pool,
                        key=lambda item: abs(abs(float(item["bound"])) - reported),
                    )
                else:
                    claim = pool[0]
        if claim:
            details["threshold_claim"] = True
            details["threshold_expression"] = claim["expression"]
            details["threshold_bound"] = claim["bound"]
            details["threshold_semantics"] = claim["semantics"]
            if not details["suggestion"]:
                details["suggestion"] = _threshold_claim_suggestion()
        elif not details["suggestion"] and details["suggestion_adjustment"] is None:
            quote_candidate = (
                _quote_scale_candidate(ref, value)
                if unit_dimension(unit) == "amount"
                else None
            )
            if quote_candidate is not None:
                details["closest_matches"].insert(0, quote_candidate)
                details["failure_kind"] = "value_scale_mismatch"
                details["suggestion"] = get_i18n().t(
                    "validation.data_refs.suggestion_10x_quote",
                    value=value,
                    unit=unit,
                    quoted=quote_candidate["value"],
                )
                details["suggestion_adjustment"] = {
                    "field": "value",
                    "new_value": quote_candidate["value"],
                    "reason": details["suggestion"],
                    "evidence_ids": cited,
                }
            else:
                scale_matches = [
                    item
                    for item in details["closest_matches"]
                    if item.get("scale") and item.get("source") != "quote"
                ]
                safe_scale = _safe_scale_candidate(
                    scale_matches,
                    details["closest_matches"],
                    value,
                )
                if safe_scale is not None:
                    nearest = safe_scale
                    expected = abs(float(nearest["value"]))
                    if value < 0:
                        expected = -expected
                    details["failure_kind"] = "value_scale_mismatch"
                    details["suggestion"] = get_i18n().t(
                        "validation.data_refs.suggestion_10x_evidence",
                        value=value,
                        unit=unit,
                        closest=nearest["value"],
                    )
                    details["suggestion_adjustment"] = {
                        "field": "value",
                        "new_value": expected,
                        "reason": details["suggestion"],
                        "evidence_ids": cited,
                    }
                elif len(scale_matches) > 1:
                    candidates = ", ".join(
                        f"{item['value']:g} ({item.get('evidence_id')})"
                        for item in scale_matches
                    )
                    details["failure_kind"] = "value_scale_ambiguous"
                    details["suggestion"] = get_i18n().t(
                        "validation.data_refs.suggestion_10x_ambiguous",
                        value=value,
                        unit=unit,
                        candidates=candidates,
                    )
                elif scale_matches:
                    details["suggestion"] = get_i18n().t(
                        "validation.data_refs.suggestion_10x_uncertain",
                        value=value,
                        unit=unit,
                    )
                else:
                    details["suggestion"] = get_i18n().t(
                        "validation.data_refs.suggestion_value_not_found"
                    )
        elif not details["suggestion"]:
            details["suggestion"] = get_i18n().t(
                "validation.data_refs.suggestion_value_not_found"
            )
    elif failure_kind == "evidence_unavailable":
        details["suggestion"] = details["suggestion"] or get_i18n().t(
            "validation.data_refs.suggestion_evidence_unavailable"
        )
    elif failure_kind == "unknown_evidence":
        details["suggestion"] = details["suggestion"] or get_i18n().t(
            "validation.data_refs.suggestion_unknown_evidence"
        )
    elif failure_kind == "source_path_mismatch":
        details["suggestion"] = details["suggestion"] or get_i18n().t(
            "validation.data_refs.suggestion_source_path_mismatch"
        )
    elif failure_kind == "basis_mismatch":
        details["suggestion"] = details["suggestion"] or get_i18n().t(
            "validation.data_refs.suggestion_basis_mismatch"
        )
    elif failure_kind == "unsupported_unit":
        details["suggestion"] = details["suggestion"] or _unsupported_unit_suggestion(ref, details)
    elif failure_kind == "derived_unverified":
        details["suggestion"] = details["suggestion"] or get_i18n().t(
            "validation.data_refs.suggestion_derived_unverified"
        )
    elif failure_kind == "precision_unverified":
        anchors = list((extra or {}).get("approximate_anchors") or [])
        expression = anchors[0]["expression"] if anchors else ""
        anchor_value = anchors[0]["anchor_value"] if anchors else value
        if not details["suggestion"]:
            details["suggestion"] = get_i18n().t(
                "validation.data_refs.suggestion_precision_unverified",
                value=value,
                unit=unit,
                expression=expression,
                anchor=anchor_value,
            )
        if details["suggestion_adjustment"] is None:
            details["suggestion_adjustment"] = {
                "field": "value",
                "new_value": anchor_value,
                "reason": details["suggestion"],
                "evidence_ids": cited,
            }
    elif failure_kind == "unit_dimension_mismatch":
        conflict = (extra or {}).get("dimension_conflict") or {}
        text_unit = conflict.get("text_unit") or ""
        if not details["suggestion"]:
            details["suggestion"] = get_i18n().t(
                "validation.data_refs.suggestion_unit_dimension_mismatch",
                value=value,
                unit=unit,
                text_unit=text_unit or "-",
            )
        if details["suggestion_adjustment"] is None:
            details["suggestion_adjustment"] = {
                "field": "unit",
                "new_value": text_unit,
                "reason": details["suggestion"],
                "evidence_ids": cited,
            }

    return details


def evidence_texts(
    evidence_ids: Sequence[str],
    evidence_view: Any,
) -> list[str]:
    """Return the text blobs of multiple evidence records, read once each."""
    return [_evidence_text(evidence_view, evidence_id) for evidence_id in evidence_ids]


def value_in_texts(value: float, unit: str, texts: Sequence[str]) -> bool:
    """Return True when a value appears in any of the prepared evidence texts."""
    return any(_value_in_text(value, unit, text) for text in texts)


def value_in_evidence(
    value: float,
    unit: str,
    evidence_ids: Sequence[str],
    evidence_view: Any,
) -> bool:
    """Return True when a value appears in any of the cited evidence records."""
    return value_in_texts(value, unit, evidence_texts(evidence_ids, evidence_view))


def build_number_index(
    evidence_ids: Sequence[str],
    evidence_view: Any,
) -> tuple[list[float], list[float]]:
    """Parse cited evidence once into plain and unit-scaled number lists."""
    plain: list[float] = []
    scaled: list[float] = []
    for text in evidence_texts(evidence_ids, evidence_view):
        for number, multiplier in _iter_numbers_with_units(text):
            if multiplier is None:
                plain.append(number)
            else:
                scaled.append(number * multiplier)
    return plain, scaled


def amount_unit_multiplier(unit: str) -> float:
    """Return the base-unit multiplier for a declared amount unit."""
    return _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit), 1.0)


def amount_in_number_index(
    value: float,
    unit: str,
    index: tuple[list[float], list[float]],
) -> bool:
    """Check a value as a base-unit amount against a prebuilt number index.

    Unit-bearing evidence numbers are normalised to base units (for example
    CNY), so a reported ``1674.4 亿元`` is compared as ``1.6744e11`` rather than
    as the literal ``1674.4``. Provider payloads often store macro amounts as
    bare numbers and declare the unit once at the indicator level (for example
    ``"当月": -5846.0`` for social financing in 亿元). Those bare numbers are
    compared at face value and by absolute magnitude, which deliberately favours
    avoiding false 10x rejections over matching unrelated unitless counts.

    Raw provider tables (for example AKShare financial statements) instead store
    base-unit amounts as bare numbers (``64530063000.0`` for ``645.3 亿元``), so
    the base-unit value is also compared against the plain index at a tight
    tolerance. Accepting such a value only suppresses a false warning; it never
    turns a matching amount into a reported error.

    For large statement-sized indexes the plain-index tolerances are tightened
    further: with tens of thousands of numbers, a 1% (or even 0.1%) window
    around a 1e10-magnitude value matches unrelated financial figures by chance
    and can silence a genuine 10x warning.
    """
    plain, scaled = index
    multiplier = amount_unit_multiplier(unit)
    raw_magnitude = abs(value)
    base_value = abs(value * multiplier)
    large_index = len(plain) >= 200
    plain_raw_tolerance = 1e-5 if large_index else 1e-2
    plain_base_tolerance = 1e-5 if large_index else 1e-3
    return (
        any(
            _numbers_match(
                abs(number), [raw_magnitude], relative_tolerance=plain_raw_tolerance
            )
            for number in plain
        )
        or any(
            _numbers_match(abs(number), [base_value], relative_tolerance=1e-2)
            for number in scaled
        )
        or any(
            _numbers_match(
                abs(number), [base_value], relative_tolerance=plain_base_tolerance
            )
            for number in plain
        )
    )


def amount_scale_probe(
    value: float,
    unit: str,
    index: tuple[list[float], list[float]],
) -> float | None:
    """Return a matching base-unit 10x / 0.1x candidate for a reported amount.

    The probe compares base units only and uses a very tight tolerance for the
    plain index. A statement-sized index contains tens of thousands of numbers,
    so a 1% window around a 1e10 magnitude matches roughly 40% of random values
    by coincidence, while 1e-6 is below the rounding noise of reported amounts.
    Unit-bearing (``scaled``) numbers are few and keep the looser tolerance that
    text rounding requires.
    """
    plain, scaled = index
    base_value = abs(value * amount_unit_multiplier(unit))
    for candidate in (base_value / 10, base_value * 10):
        if candidate == 0:
            continue
        if any(
            _numbers_match(abs(number), [candidate], relative_tolerance=1e-6)
            for number in plain
        ):
            return candidate
        if any(
            _numbers_match(abs(number), [candidate], relative_tolerance=1e-2)
            for number in scaled
        ):
            return candidate
    return None


def evidence_numbers(
    evidence_ids: Sequence[str],
    evidence_view: Any,
) -> list[float]:
    """Return numeric tokens from the cited evidence records."""
    numbers: list[float] = []
    for evidence_id in evidence_ids:
        numbers.extend(_iter_numbers(_evidence_text(evidence_view, evidence_id)))
    return numbers


def _read_view_payload(payload: Any) -> Any:
    """Return the payload in the read-time order exposed by evidence tools.

    Evidence tools sort top-level dated record lists newest-first on read
    (``sort_payload_record_lists``) without mutating raw files or the cached
    payload. Validation must resolve ``source_path`` indices against the same
    view the model was shown, otherwise ``data[0].close``-style paths written
    from tool output are checked against the raw ascending record order.
    """
    if isinstance(payload, dict):
        return sort_payload_record_lists(payload)
    return payload


def _read_view_for(
    evidence_view: Any,
    evidence_id: str,
) -> Any:
    """Read one raw payload in the same order the evidence tools expose."""
    if evidence_view is None or not evidence_id:
        return None
    getter = getattr(evidence_view, "get_read_view_raw", None)
    if callable(getter):
        return getter(evidence_id)
    return _read_view_payload(evidence_view.get_raw(evidence_id))


def _evidence_text(evidence_view: Any, evidence_id: str) -> str:
    item = evidence_view.get(evidence_id)
    payload = _read_view_for(evidence_view, evidence_id)
    parts: list[str] = []
    if item is not None:
        parts.append(str(getattr(item, "summary", "") or ""))
    if payload is not None:
        parts.append(json.dumps(payload, ensure_ascii=False, default=str))
    return "\n".join(parts)


def _parse_csv_records(text: str) -> list[dict[str, Any]]:
    """Parse a CSV string payload into row dicts (cached by content)."""
    import csv as _csv
    import hashlib
    import io

    digest = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
    cached = _CSV_RECORDS_CACHE.get(digest)
    if cached is not None:
        return cached
    lines = [
        line
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    records: list[dict[str, Any]] = []
    if lines:
        try:
            reader = _csv.DictReader(io.StringIO("\n".join(lines)))
            for row in reader:
                records.append(dict(row))
        except Exception:  # noqa: BLE001 - malformed CSV stays unparseable
            records = []
    _CSV_RECORDS_CACHE[digest] = records
    return records


def _source_path_payload(payload: Any, path: str) -> Any:
    """Materialise embedded CSV strings when a path indexes into CSV rows."""
    if not isinstance(payload, Mapping):
        return payload
    csv_text = payload.get("csv")
    if not isinstance(csv_text, str) or not csv_text.strip():
        return payload
    lowered = (path or "").casefold()
    if "csv" not in lowered:
        return payload
    records = _parse_csv_records(csv_text)
    if not records:
        return payload
    prepared = dict(payload)
    prepared["csv"] = records
    prepared["csv_records"] = records
    return prepared


def _resolve_source_path(payload: Any, path: str) -> tuple[Any, Any] | None:
    prepared = _source_path_payload(payload, path)
    current = prepared
    parent = None
    for token, single_quote, double_quote, bracketed in _PATH_TOKEN_PATTERN.findall(
        path or ""
    ):
        if token:
            if token == "raw_payload":
                current = prepared
                parent = None
                continue
            if isinstance(current, Mapping):
                if token == "fields" and "fields" not in current:
                    # Tolerate a redundant `fields.` prefix (e.g. holder rows
                    # whose payload exposes `holders` at top level).
                    continue
                parent = current
                current = current.get(token)
            elif isinstance(current, list):
                try:
                    parent = current
                    current = current[int(token)]
                except (IndexError, ValueError):
                    return None
            else:
                return None
            if current is None:
                return None
        else:
            key = (
                single_quote
                if single_quote
                else (double_quote if double_quote else (bracketed or "").strip())
            )
            if isinstance(current, list):
                try:
                    parent = current
                    current = current[int(key)]
                except (IndexError, ValueError):
                    return None
            elif isinstance(current, Mapping):
                parent = current
                current = current.get(key)
            else:
                return None
            if current is None:
                return None
    return current, parent


_SINGLE_DATE_PATTERN = re.compile(
    r"\d{4}[-/.]\d{1,2}(?:[-/.]\d{1,2})?|\d{4}年\d{1,2}月(?:份)?(?:\d{1,2}[日号]?)?"
)

_DATE_TOKEN_PATTERN = re.compile(
    r"(?<!\d)\d{4}[-/.]\d{1,2}(?:[-/.]\d{1,2})?(?!\d)"
    r"|(?<!\d)\d{4}年\d{1,2}月(?:份)?(?:\d{1,2}[日号]?)?"
    r"|(?<!\d)\d{8}(?!\d)"
    r"|(?<!\d)\d{4}\s*[Qq]\s*[1-4](?!\d)"
    r"|(?<!\d)\d{4}年\s*第?\s*[一二三四1-4]\s*季度?"
)
_DATE_RANGE_SEPARATOR_PATTERN = re.compile(r"[-~～至]|\.\.|\bto\b", re.IGNORECASE)
_DATE_FIELD_MARKERS = ("日期", "期间", "date", "period")
_RECORD_DATE_FIELD_NAMES = {str(key).strip().casefold() for key in RECORD_DATE_KEYS}


def _is_record_date_field(key: Any) -> bool:
    """Return True when a record field name denotes a date or date range."""
    name = str(key).strip().casefold()
    if not name:
        return False
    if name in _RECORD_DATE_FIELD_NAMES:
        return True
    if any(marker in name for marker in _DATE_FIELD_MARKERS):
        return True
    return name.endswith("日")


def _extract_record_date_tokens(
    value: Any,
) -> tuple[list[tuple[str, int]], list[tuple[str, str]]]:
    """Extract normalized dates and date-range intervals from one field value.

    Returns ``(tokens, intervals)`` where each token is ``(YYYYMMDD, precision)``
    and each interval is ``(start_yyyymmdd, end_yyyymmdd)``.
    """
    if value is None or isinstance(value, bool):
        return [], []
    if isinstance(value, (Mapping, list, tuple)):
        return [], []
    text = str(value).strip()
    if not text:
        return [], []
    matches = list(_DATE_TOKEN_PATTERN.finditer(text))
    tokens: list[tuple[str, int]] = []
    seen: set[str] = set()
    for match in matches:
        raw = match.group(0)
        normalized = normalize_date(raw)
        if not normalized:
            continue
        precision = date_precision(raw) or 8
        token_key = f"{normalized}:{precision}"
        if token_key in seen:
            continue
        seen.add(token_key)
        tokens.append((normalized, precision))
    if not tokens:
        # Fall back to direct parsing for spellings the token regex does not
        # cover (for example bare ``YYYY-MM`` handled by normalize_date).
        normalized = normalize_date(text)
        if normalized:
            tokens.append((normalized, date_precision(text) or 8))
    intervals: list[tuple[str, str]] = []
    if len(matches) >= 2:
        for left, right in zip(matches, matches[1:]):
            between = text[left.end() : right.start()]
            if not _DATE_RANGE_SEPARATOR_PATTERN.search(between):
                continue
            start = normalize_date(left.group(0))
            end = normalize_date(right.group(0))
            if not start or not end:
                continue
            intervals.append((start, end) if start <= end else (end, start))
    return tokens, intervals


def _period_matches_record_dates(
    parent: Mapping[str, Any],
    period_text: str,
) -> bool | None:
    """Check a period against all date/date-range fields in a record.

    Returns ``None`` when the period or record dates are not parseable, so the
    caller can skip the constraint instead of falsely rejecting.
    """
    period_date = normalize_date(period_text)
    if not period_date:
        return None
    period_precision = date_precision(period_text) or 8
    tokens: list[tuple[str, int]] = []
    intervals: list[tuple[str, str]] = []
    for key, value in parent.items():
        if not _is_record_date_field(key):
            continue
        field_tokens, field_intervals = _extract_record_date_tokens(value)
        tokens.extend(field_tokens)
        intervals.extend(field_intervals)
    if not tokens and not intervals:
        return None
    for token, token_precision in tokens:
        compare_len = 6 if min(period_precision, token_precision) == 6 else 8
        if token[:compare_len] == period_date[:compare_len]:
            return True
    for start, end in intervals:
        if period_precision == 6:
            if start[:6] <= period_date[:6] <= end[:6]:
                return True
        elif start <= period_date <= end:
            return True
    return False


def _source_path_date_mismatch(
    parent: Any,
    ref: Mapping[str, Any],
) -> tuple[str, str] | None:
    """Detect a resolved dated record whose dates conflict with ``ref.period``.

    Numeric comparison has a small tolerance (for prices up to 1%), so a wrong
    record with a nearby value could still pass. When the resolved parent is a
    dated record and ``period`` is a single explicit date (or year-month), require
    the period to match at least one date/date-range field in the record (for
    example both 公告日期 and 变动期间 are accepted). Range or textual periods are
    left unconstrained.
    """
    if not isinstance(parent, Mapping):
        return None
    date_key = record_date_key([dict(parent)])
    if not date_key:
        return None
    primary_date_str = str(parent.get(date_key) or "")
    period_text = str(ref.get("period") or "").strip()
    if len(_SINGLE_DATE_PATTERN.findall(period_text)) != 1:
        return None
    if re.search(r"[~～至]|\bto\b", period_text):
        return None
    matched = _period_matches_record_dates(parent, period_text)
    if matched is None or matched:
        return None
    return primary_date_str, period_text


def _iter_payload_records(node: Any, depth: int = 0) -> Iterable[Mapping[str, Any]]:
    """Yield dict records inside a JSON payload (bounded depth)."""
    if depth > 8:
        return
    if isinstance(node, Mapping):
        yield node
        for value in node.values():
            if isinstance(value, (Mapping, list, tuple)):
                yield from _iter_payload_records(value, depth + 1)
    elif isinstance(node, (list, tuple)):
        for item in node:
            if isinstance(item, (Mapping, list, tuple)):
                yield from _iter_payload_records(item, depth + 1)


def _mapping_quote_matches(
    quote: str,
    ref: Mapping[str, Any],
    evidence_view: Any,
    evidence_ids: Sequence[str],
) -> bool:
    """Verify mapping/JSON field quotes against the evidence payload.

    Supports ``values["2026-12-08"]: 3.8``, ``data.20260930: 19.78``,
    ``"20260930": 19.78`` and multi-field JSON snippets such as
    ``"指标": "基本每股收益", "20260930": 19.78``.
    """
    quote = str(quote or "").strip()
    if not quote:
        return False
    try:
        ref_value = _parse_number(ref.get("value"))
    except ValueError:
        return False
    unit = str(ref.get("unit") or "")

    def _value_matches(number: float) -> bool:
        return bool(
            _numbers_match(number, _candidate_values(ref_value, unit))
            or _percent_ratio_matches(number, ref_value, unit)
        )

    def _record_matches(
        record: Mapping[str, Any], pairs: Sequence[tuple[str, Any]]
    ) -> bool:
        for key, expected in pairs:
            if key not in record:
                return False
            actual = record.get(key)
            if isinstance(expected, str):
                if str(actual).strip() != expected:
                    return False
            elif _resolved_value_matches(actual, ref_value, unit) is not True:
                return False
        return True

    def _search_records(pairs: Sequence[tuple[str, Any]]) -> bool:
        for evidence_id in evidence_ids:
            payload = _read_view_for(evidence_view, evidence_id)
            for record in _iter_payload_records(payload):
                if _record_matches(record, pairs):
                    return True
        return False

    for pattern in (_MAPPING_QUOTE_PATTERN, _DOTTED_MAPPING_QUOTE_PATTERN):
        match = pattern.match(quote)
        if not match:
            continue
        container = (match.group("container") or "").strip()
        key = match.group("key").strip()
        try:
            quote_value = _parse_number(match.group("value"))
        except ValueError:
            return False
        if not _value_matches(quote_value):
            return False
        path = f"{container}.{key}" if container else key
        for evidence_id in evidence_ids:
            payload = _read_view_for(evidence_view, evidence_id)
            resolved_result = _resolve_source_path(payload, path)
            if resolved_result and _resolved_value_matches(
                resolved_result[0], ref_value, unit
            ):
                return True
        return _search_records([(key, quote_value)])

    match = _JSON_FIELD_QUOTE_PATTERN.match(quote)
    if match:
        key = match.group("key").strip()
        try:
            quote_value = _parse_number(match.group("value"))
        except ValueError:
            return False
        if not _value_matches(quote_value):
            return False
        return _search_records([(key, quote_value)])

    pairs: list[tuple[str, Any]] = []
    numeric_matched = False
    for pair_match in _JSON_PAIR_QUOTE_PATTERN.finditer(quote):
        key = pair_match.group(1).strip()
        raw_value = pair_match.group(2)
        if raw_value.startswith('"'):
            pairs.append((key, raw_value[1:-1]))
            continue
        try:
            number = _parse_number(raw_value)
        except ValueError:
            continue
        if not _value_matches(number):
            continue
        numeric_matched = True
        pairs.append((key, number))
    if not numeric_matched or not pairs:
        return False
    return _search_records(pairs)


def _field_label(parent: Any) -> str:
    if not isinstance(parent, Mapping):
        return ""
    for key in ("指标", "metric", "name", "label", "field"):
        value = parent.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _label_matches_basis(label: str, metric: str, basis: str) -> bool:
    if not label:
        return True
    normalized = label.casefold()
    basis_key = str(basis or "").strip().casefold()
    if basis_key == "attributable":
        if any(
            marker in normalized
            for marker in (
                "归母",
                "归属于母公司",
                "attributable",
                "扣非",
                "扣除非经常性损益",
                "每股收益",
                "每股净资产",
                "eps",
                "bvps",
                "基本每股收益",
                "稀释每股收益",
            )
        ):
            return True
        return False
    if basis_key == "consolidated":
        # Consolidated basis applies to all items unless explicitly attributable (归母).
        # It must not reject non-net-profit fields like 营业总收入, 毛利率, ROE, 资产负债率, etc.
        if any(
            marker in normalized
            for marker in ("归母", "归属于母公司", "attributable")
        ):
            return False
        return True
    return True


_YOY_PATTERN = re.compile(r"(?:同比|yoy|year[_\s-]?on[_\s-]?year)", re.IGNORECASE)
_MOM_PATTERN = re.compile(r"(?:环比|mom|month[_\s-]?on[_\s-]?month)", re.IGNORECASE)
_CUMULATIVE_PATTERN = re.compile(r"(?:累计|ytd|cumulative)", re.IGNORECASE)
_CURRENT_PERIOD_PATTERN = re.compile(r"(?:当月|单月|monthly)", re.IGNORECASE)
_ATTRIBUTABLE_PATTERN = re.compile(r"(?:归母|归属|attributable)", re.IGNORECASE)
_CONSOLIDATED_PATTERN = re.compile(r"(?:合并|consolidated)", re.IGNORECASE)


def _path_leaf_key(source_path: str) -> str:
    tokens = [
        (token or single or double or bracketed or "").strip()
        for token, single, double, bracketed in _PATH_TOKEN_PATTERN.findall(source_path or "")
    ]
    tokens = [token for token in tokens if token]
    return tokens[-1] if tokens else ""


def _path_semantic_conflict(source_path: str, ref: Mapping[str, Any]) -> str:
    """Return a label when source_path field semantics conflict with ref metric/basis."""
    leaf = _path_leaf_key(source_path)
    if not leaf:
        return ""
    ref_text = f"{ref.get('metric') or ''} {ref.get('basis') or ''}"
    pairs = (
        (_YOY_PATTERN, _MOM_PATTERN, "同比", "环比"),
        (_MOM_PATTERN, _YOY_PATTERN, "环比", "同比"),
        (_CUMULATIVE_PATTERN, _CURRENT_PERIOD_PATTERN, "累计", "当月"),
        (_CURRENT_PERIOD_PATTERN, _CUMULATIVE_PATTERN, "当月", "累计"),
        (_ATTRIBUTABLE_PATTERN, _CONSOLIDATED_PATTERN, "归母", "合并"),
    )
    for path_pattern, ref_pattern, path_label, ref_label in pairs:
        if not path_pattern.search(leaf):
            continue
        # A path label containing both sides (e.g. 当月同比增长) is not conflicting.
        if ref_pattern.search(leaf):
            continue
        if ref_pattern.search(ref_text) and not path_pattern.search(ref_text):
            return f"{leaf} ({path_label} vs {ref_label})"
    basis = str(ref.get("basis") or "").strip().casefold()
    normalized_leaf = leaf.casefold()
    if basis == "attributable" and (
        _CONSOLIDATED_PATTERN.search(normalized_leaf)
        and not _ATTRIBUTABLE_PATTERN.search(normalized_leaf)
    ):
        return leaf
    if basis == "consolidated" and _ATTRIBUTABLE_PATTERN.search(normalized_leaf):
        return leaf
    return ""


def _period_matches_record_date(record: Mapping[str, Any], date_key: str, ref: Mapping[str, Any]) -> bool:
    period_text = str(ref.get("period") or "").strip()
    if not period_text:
        return False
    if len(_SINGLE_DATE_PATTERN.findall(period_text)) != 1:
        return False
    if re.search(r"[~～至]|\bto\b", period_text):
        return False
    # Recovery uses the same multi-field date/range semantics as source_path
    # validation so a record whose 变动期间 matches ref.period can be recovered
    # even when its primary 公告日期 differs.
    return bool(_period_matches_record_dates(record, period_text))


def _iter_dated_records(payload: Any, path: str = "") -> Iterable[tuple[str, int, Mapping[str, Any], str]]:
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            child = f"{path}.{key}" if path else str(key)
            if (
                isinstance(value, list)
                and value
                and all(isinstance(item, Mapping) for item in value[:5])
            ):
                date_key = record_date_key([dict(value[0])])
                if date_key:
                    for index, record in enumerate(value):
                        if isinstance(record, Mapping):
                            yield child, index, record, date_key
            elif isinstance(value, (Mapping, list)):
                yield from _iter_dated_records(value, child)
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            if isinstance(value, (Mapping, list)):
                yield from _iter_dated_records(value, f"{path}[{index}]")


def _recover_source_path(
    payload: Any,
    ref: Mapping[str, Any],
    value: float,
    unit: str,
    source_path: str,
) -> dict[str, Any] | None:
    """Find the unique current-view record matching period + field + value."""
    if payload is None:
        return None
    leaf = _path_leaf_key(source_path)
    if not leaf:
        return None
    matches: list[dict[str, Any]] = []
    for base, index, record, date_key in _iter_dated_records(payload):
        if not _period_matches_record_date(record, date_key, ref):
            continue
        if leaf not in record:
            continue
        resolved = record.get(leaf)
        if _resolved_value_matches(resolved, value, unit) is True:
            matches.append(
                {
                    "path": f"{base}[{index}].{leaf}",
                    "value": resolved,
                }
            )
    if len(matches) != 1:
        return None
    return matches[0]


def _resolved_value_matches(resolved: Any, value: float, unit: str) -> bool | None:
    if resolved is None:
        return None
    if isinstance(resolved, bool):
        return None
    if isinstance(resolved, (int, float)):
        number = float(resolved)
    elif isinstance(resolved, str):
        try:
            number = _parse_number(resolved)
        except ValueError:
            return None
    else:
        return None
    multiplier = _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit))
    relative_tolerance = 1e-2 if multiplier else None
    if _numbers_match(
        number,
        _candidate_values(value, unit),
        relative_tolerance=relative_tolerance,
    ) or _percent_ratio_matches(number, value, unit):
        return True
    spec = _unit_known_spec(unit)
    if spec.get("known") and spec.get("dimension") == "ratio" and not spec.get("percent_like"):
        # ratio convention: 0.1031 ratio == 10.31 percentage points in a source field.
        if _numbers_match(number, [value * 100.0], relative_tolerance=1e-2):
            return True
    return False


# 情景假设类 data_ref：面向未来的假设/预测值按定义不可能在历史证据里逐字命中，
# 不应被当成事实值做 value_not_found 拒绝。basis 归一化（大小写/空格/连字符/下划线）
# 后匹配下列标记之一，或 note 显式声明“非证据事实 / scenario assumption”即视为情景假设。
_SCENARIO_BASIS_VALUES = {
    "scenarioassumption",
    "scenario",
    "scenarioanalysis",
    "hypothetical",
    "assumption",
    "assumed",
    "情景假设",
    "情景",
    "假设",
}
_SCENARIO_NOTE_MARKERS = (
    "非证据事实",
    "情景假设",
    "scenario assumption",
    "hypothetical",
    "not an evidence fact",
)


def _is_scenario_assumption(ref: Mapping[str, Any]) -> bool:
    """Return True when a ref is an explicit scenario/hypothetical assumption.

    This is deliberately narrow: only an explicit ``basis`` marker or an explicit
    note disclaimer qualifies. Normal factual refs (including ``derived``) are
    never treated as scenario assumptions.
    """
    basis = re.sub(r"[\s_\-]+", "", str(ref.get("basis") or "").strip().casefold())
    if basis in _SCENARIO_BASIS_VALUES:
        return True
    note = str(ref.get("note") or "").casefold()
    return any(marker in note for marker in _SCENARIO_NOTE_MARKERS)


# count 维度允许两类「非逐字计数」语义匹配：数组长度与中文数词。两者都要求
# 明确锚点（source_path 指向数组、quote 显式 count 表达式或「数词+量词」且
# 逐字命中证据），并统一判 partial + warning，绝不伪造 verified。
_COUNT_QUOTE_LABEL_PATTERN = re.compile(
    r"(?P<label>[A-Za-z_][A-Za-z0-9_ ]*|[零〇一二三四五六七八九十百千万亿两]{1,4})"
    r"[\"'\u201d]?\s*[:：]\s*[\"'\u201c]?(?P<number>\d[\d,]*(?:\.\d+)?)"
)
_CN_COUNT_NOUN_PATTERN = re.compile(
    r"(?P<num>[零〇一二三四五六七八九十百千万亿两]{1,6})"
    r"\s*(?P<noun>荣誉|项|个|条|笔|件|家|次|位|名|种|批|届|款|所|座|台)"
)
_COUNT_QUOTE_LABELS = {
    _raw_unit_key(label)
    for label in (
        "record",
        "records",
        "transaction",
        "transactions",
        "item",
        "items",
        "count",
        "counts",
        "number",
        "条",
        "个",
        "笔",
        "项",
        "件",
        "家",
        "次",
        "位",
        "名",
        "荣誉",
        "笔数",
        "笔交易",
        "项荣誉",
    )
}


def _count_text_tokens(*texts: Any) -> set[str]:
    """Split labels/field paths into comparable word tokens."""
    tokens: set[str] = set()
    for text in texts:
        for token in re.findall(r"[a-z]+|[\u4e00-\u9fff]+", str(text or "").casefold()):
            if len(token) < 2:
                continue
            tokens.add(token)
            if token.endswith("s"):
                tokens.add(token[:-1])
    return tokens


def _iter_arrays(payload: Any, path: str = "") -> Iterable[tuple[str, list[Any]]]:
    """Yield ``(field path, items)`` for arrays anywhere in an evidence payload."""
    if isinstance(payload, (list, tuple)):
        yield path or "root", list(payload)
        return
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            child = f"{path}.{key}" if path else str(key)
            yield from _iter_arrays(value, child)


def _array_length_count_match(
    ref: Mapping[str, Any],
    evidence_view: Any,
    evidence_ids: Sequence[str],
    value: float,
) -> bool | None:
    """确认计数值来自数组长度（仅接受明确锚点）。

    ``source_path`` 指向列表时按 ``len`` 比较；否则要求 quote 含显式
    ``<计数标签>: <数字>`` 且与 value 一致，并在证据中找到字段名语义相关、
    长度等于 value 的数组。错误值或缺少锚点均返回 None/False。
    """
    source_path = str(ref.get("source_path") or "").strip()
    if source_path:
        payload = (
            _read_view_for(evidence_view, evidence_ids[0])
            if evidence_ids
            else None
        )
        resolved_result = _resolve_source_path(payload, source_path)
        if not resolved_result or not isinstance(resolved_result[0], (list, tuple)):
            return None
        return len(resolved_result[0]) == value

    quote = str(ref.get("quote") or "")
    # The quote may contain ISO date/time strings (``T00:00:00``) whose
    # ``:00`` looks like a label:number pair. Scan every match and use the
    # one whose label is a known count label (e.g. ``"records": 104``).
    match = None
    for candidate in _COUNT_QUOTE_LABEL_PATTERN.finditer(quote):
        candidate_label = candidate.group("label").strip().casefold()
        if _raw_unit_key(candidate_label) in _COUNT_QUOTE_LABELS:
            match = candidate
            break
    if not match:
        return None
    label = match.group("label").strip().casefold()
    try:
        anchor = float(match.group("number").replace(",", ""))
    except ValueError:
        return None
    if not _numbers_match(anchor, [value]):
        return None

    tokens = _count_text_tokens(
        ref.get("unit"), ref.get("metric"), ref.get("basis"), label
    )
    if not tokens:
        return None
    quote_start, quote_end = _coverage_quote_dates(quote)
    for evidence_id in evidence_ids:
        payload = _read_view_for(evidence_view, evidence_id)
        if payload is None:
            continue
        for field_path, items in _iter_arrays(payload):
            if len(items) != value or not (tokens & _count_text_tokens(field_path)):
                continue
            if (quote_start or quote_end) and not _array_span_matches(
                items, quote_start, quote_end
            ):
                continue
            return True
    return None


def _coverage_quote_dates(quote: str) -> tuple[str | None, str | None]:
    """Extract ``start_date`` / ``end_date`` dates from a coverage quote."""
    text = quote or ""
    start = None
    end = None
    start_match = re.search(
        r"(?:start_date|from_date|start)\s*[\"']?\s*[:=]\s*[\"']?"
        r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
        text,
        re.IGNORECASE,
    )
    end_match = re.search(
        r"(?:end_date|to_date|end)\s*[\"']?\s*[:=]\s*[\"']?"
        r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",
        text,
        re.IGNORECASE,
    )
    if start_match:
        start = normalize_date(start_match.group(1))
    if end_match:
        end = normalize_date(end_match.group(1))
    return start, end


def _array_span_matches(
    items: Sequence[Any],
    quote_start: str | None,
    quote_end: str | None,
) -> bool:
    """Whether the array's record date span matches quote coverage dates."""
    rows = [item for item in items if isinstance(item, Mapping)]
    if not rows:
        return False
    span = records_date_span(rows)
    if span is None:
        return False
    span_start, span_end = span[0], span[1]
    if quote_start and (not span_start or span_start[:8] != quote_start[:8]):
        return False
    if quote_end and (not span_end or span_end[:8] != quote_end[:8]):
        return False
    return True


def _chinese_count_phrase_match(
    ref: Mapping[str, Any],
    evidence_view: Any,
    evidence_ids: Sequence[str],
    value: float,
) -> bool:
    """确认 quote 中的「中文数词 + 量词」短语等于 value 且逐字出现在证据中。"""
    quote = str(ref.get("quote") or "")
    if not quote:
        return False
    texts = [_evidence_text(evidence_view, evidence_id) for evidence_id in evidence_ids]
    for match in _CN_COUNT_NOUN_PATTERN.finditer(quote):
        parsed = _parse_chinese_number(match.group("num"))
        if parsed is None or not _numbers_match(parsed, [value]):
            continue
        phrase = _normalize_quote(match.group(0))
        if phrase and any(phrase in _normalize_quote(text) for text in texts):
            return True
    return False


def _derived_reason_text(ref: Mapping[str, Any], reason_code: str, ev: Mapping[str, Any]) -> str:
    context = ev.get("context") or {}
    i18n = get_i18n()
    detail = str(ev.get("detail") or "")
    try:
        value = _parse_number(ref.get("value"))
    except (TypeError, ValueError):
        value = 0.0
    unit = str(ref.get("unit") or "")

    def _joined(key: str, default: str = "-") -> str:
        items = context.get(key)
        if isinstance(items, (list, tuple)):
            return ", ".join(str(item) for item in items) if items else default
        return str(items) if items else default

    if reason_code == REASON_FORMULA_INVALID:
        return i18n.t(
            "validation.data_refs.reason_derived_formula_invalid",
            formula=str(ref.get("formula") or "-"),
            detail=detail or "-",
        )
    if reason_code == REASON_INPUT_MISSING:
        missing = _joined("missing_refs") or _joined("rejected_inputs") or detail or "-"
        return i18n.t(
            "validation.data_refs.reason_derived_input_missing",
            missing=missing,
        )
    if reason_code == REASON_DIMENSION_MISMATCH:
        return i18n.t(
            "validation.data_refs.reason_derived_dimension_mismatch",
            dimensions=_joined("result_dimensions") or detail or "-",
            unit=str(context.get("unit") or unit),
        )
    if reason_code == REASON_PERIOD_MISMATCH:
        return i18n.t(
            "validation.data_refs.reason_derived_period_mismatch",
            output_period=str(context.get("output_period") or ref.get("period") or "-"),
            input_period=_joined("input_periods"),
        )
    if reason_code == REASON_BASIS_MISMATCH:
        return i18n.t(
            "validation.data_refs.reason_derived_basis_mismatch",
            input_bases=_joined("input_bases"),
            output_basis=str(context.get("output_basis") or ref.get("basis") or "-"),
        )
    if reason_code == REASON_VALUE_MISMATCH:
        try:
            computed = float(context.get("computed"))
            computed_text = f"{computed:g}"
        except (TypeError, ValueError):
            computed_text = "-"
        return i18n.t(
            "validation.data_refs.reason_derived_value_mismatch",
            computed=computed_text,
            unit=unit,
            value=f"{value:g}",
        )
    if reason_code in {REASON_UNIT_MISMATCH, REASON_UNKNOWN_UNIT}:
        display_unit = str(context.get("unit") or unit)
        if detail == "unknown_input_unit":
            unknown_units = [
                str(item).removeprefix("unknown:").strip()
                for item in (context.get("unknown_units") or [])
                if str(item).strip()
            ]
            if unknown_units:
                display_unit = ", ".join(unknown_units)
        return i18n.t(
            "validation.data_refs.reason_derived_unit_mismatch",
            unit=display_unit,
        )
    if reason_code == REASON_PRECISION_UNVERIFIED:
        return i18n.t(
            "validation.data_refs.reason_derived_precision_unverified",
            inputs=_joined("approximate_inputs") or "-",
        )
    return i18n.t("validation.data_refs.reason_derived_unverified", reason_code=reason_code)


def _derived_suggestion_adjustment(
    ref: Mapping[str, Any],
    reason_code: str,
    ev: Mapping[str, Any],
    reason_text: str,
) -> dict[str, Any] | None:
    """Return an actionable adjustment only when a concrete replacement exists.

    Empty/placeholder values (formula="", inputs=[], placeholder unit, no-op
    basis) are intentionally omitted so ``--suggest-corrections`` routes those
    cases to manual_review instead of emitting an adjustment that fails adjust.
    """
    context = ev.get("context") or {}
    evidence_ids = list(ref.get("evidence_ids") or [])
    current_period = str(ref.get("period") or "").strip()
    current_basis = str(ref.get("basis") or "").strip()
    current_unit = str(ref.get("unit") or "").strip()
    try:
        current_value = float(ref.get("value"))
    except (TypeError, ValueError):
        current_value = float("nan")
    field = ""
    new_value: Any = None
    if reason_code == REASON_PERIOD_MISMATCH:
        expected = str(context.get("expected_period") or "").strip()
        if expected and expected != current_period:
            field, new_value = "period", expected
    elif reason_code == REASON_BASIS_MISMATCH:
        expected = str(context.get("expected_basis") or "").strip()
        input_bases = [
            str(item).strip()
            for item in (context.get("input_bases") or [])
            if str(item).strip()
        ]
        if not expected and len(set(input_bases)) == 1:
            expected = input_bases[0]
        if (
            expected
            and expected != current_basis
            and (not input_bases or all(item == expected for item in input_bases))
        ):
            field, new_value = "basis", expected
    elif reason_code in {REASON_VALUE_MISMATCH, REASON_PRECISION_UNVERIFIED}:
        try:
            computed = float(context.get("computed"))
        except (TypeError, ValueError):
            computed = float("nan")
        if math.isfinite(computed) and not (
            math.isfinite(current_value) and _numbers_match(computed, [current_value], relative_tolerance=1e-9)
        ):
            field, new_value = "value", round(computed, 6)
    elif reason_code == REASON_UNIT_MISMATCH:
        expected = str(
            context.get("expected_unit") or context.get("unit") or ""
        ).strip()
        if expected and expected != current_unit:
            field, new_value = "unit", expected
    # formula_invalid / input_missing / dimension_mismatch / unknown_unit /
    # cycles have no single concrete replacement -> manual_review.
    if not field or new_value is None or new_value == "":
        return None
    return {
        "field": field,
        "new_value": new_value,
        "reason": reason_text,
        "evidence_ids": evidence_ids,
    }


def validate_data_refs(
    refs: Sequence[Mapping[str, Any]],
    evidence_view: Any,
) -> dict[str, Any]:
    """Return deterministic validation results for normalized data refs.

    Single entry pipeline:
    - scenario assumptions -> partial + warning;
    - refs with formula/inputs or calculation markers -> strict derived check;
    - all other refs -> direct quotation check (literal/equivalent unit,
      approximation anchors, direction-inferred sign, source_path recovery),
      and only direct failures fall back to scale/dimension/precision rejection.
    """
    valid_evidence_ids = set(getattr(evidence_view, "evidence_ids", set()))
    verified: list[str] = []
    partial: list[str] = []
    rejected: list[dict[str, Any]] = []
    warnings: list[str] = []
    threshold_claims: list[dict[str, Any]] = []
    scenario_claims: list[dict[str, Any]] = []

    ref_map: dict[str, Mapping[str, Any]] = {}
    for index, ref in enumerate(refs):
        rid = str(ref.get("ref_id") or f"__ref_{index}")
        if rid not in ref_map:
            ref_map[rid] = ref
    outcomes: dict[str, dict[str, Any]] = {}

    def _warn(ref_id: str, key: str, **params: Any) -> str:
        return get_i18n().t(key, ref_id=ref_id, **params)

    def _meta(ref: Mapping[str, Any], status: str, approximate: bool = False) -> dict[str, Any]:
        try:
            value = _parse_number(ref.get("value"))
        except (TypeError, ValueError):
            value = 0.0
        return {
            "value": value,
            "unit": str(ref.get("unit") or ""),
            "period": str(ref.get("period") or ""),
            "basis": str(ref.get("basis") or ""),
            "status": status,
            "approximate": approximate,
        }

    def _outcome(
        ref: Mapping[str, Any],
        status: str,
        *,
        rejection: dict[str, Any] | None = None,
        local_warnings: list[str] | None = None,
        local_thresholds: list[dict[str, Any]] | None = None,
        approximate: bool = False,
        scenario_claim: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "ref_id": str(ref.get("ref_id") or ""),
            "status": status,
            "rejection": rejection,
            "warnings": list(local_warnings or []),
            "threshold_claims": list(local_thresholds or []),
            "approximate": approximate,
            "meta": _meta(ref, status, approximate),
        }
        if scenario_claim is not None:
            result["scenario_claim"] = scenario_claim
        return result

    def _direct_evaluate(ref: Mapping[str, Any]) -> dict[str, Any]:
        ref_id = str(ref.get("ref_id") or "")
        evidence_ids = list(ref.get("evidence_ids") or [])
        local_warnings: list[str] = []
        local_thresholds: list[dict[str, Any]] = []

        def _reject(
            failure_kind: str,
            reason: str,
            *,
            reason_code: str = "",
            suggestion: str = "",
            suggestion_adjustment: Mapping[str, Any] | None = None,
            extra: Mapping[str, Any] | None = None,
            source_path_value: Any = None,
        ) -> dict[str, Any]:
            details = _build_rejection(
                ref,
                failure_kind,
                reason,
                evidence_view,
                evidence_ids=evidence_ids,
                source_path_value=source_path_value,
                reason_code=reason_code or failure_kind,
                suggestion=suggestion,
                suggestion_adjustment=suggestion_adjustment,
                extra=extra,
            )
            return _outcome(ref, "rejected", rejection=details)

        unit = str(ref.get("unit") or "")
        if _unit_key(unit) in _NON_NUMERIC_KEYS:
            quote = str(ref.get("quote") or "").strip()
            if quote:
                normalized_quote = _normalize_quote(quote)
                if any(
                    normalized_quote in _normalize_quote(_evidence_text(evidence_view, evidence_id))
                    for evidence_id in evidence_ids
                ):
                    return _outcome(ref, "verified")
            local_warnings.append(_warn(ref_id, "validation.data_refs.warn_nondate_not_verified"))
            return _outcome(ref, "partial", local_warnings=local_warnings)

        value = _parse_number(ref.get("value"))
        texts = [
            _evidence_text(evidence_view, evidence_id) for evidence_id in evidence_ids
        ]

        if unit_dimension(unit) == "count":
            array_result = _array_length_count_match(
                ref, evidence_view, evidence_ids, value
            )
            if array_result is True:
                local_warnings.append(
                    _warn(ref_id, "validation.data_refs.warn_count_array_length")
                )
                return _outcome(ref, "partial", local_warnings=local_warnings)
            if array_result is False:
                return _reject(
                    "source_path_mismatch",
                    get_i18n().t("validation.data_refs.reason_source_path_mismatch"),
                    reason_code="source_path_mismatch",
                )

        quote = str(ref.get("quote") or "").strip()
        quote_verbatim = False
        mapping_matched = False
        if quote:
            normalized_quote = _normalize_quote(quote)
            quote_verbatim = bool(normalized_quote) and any(
                normalized_quote in _normalize_quote(text) for text in texts
            )
            mapping_matched = _mapping_quote_matches(
                quote, ref, evidence_view, evidence_ids
            )
            if not quote_verbatim:
                quote_verbatim = mapping_matched
            if not quote_verbatim:
                local_warnings.append(
                    _warn(ref_id, "validation.data_refs.warn_quote_not_verbatim")
                )
            qres = _match_direct_in_text(
                value, unit, quote, metric=str(ref.get("metric") or "")
            )
            if qres["opposite"]:
                reason = get_i18n().t(
                    "validation.data_refs.reason_opposite_direction",
                    value=value,
                    unit=unit,
                    clause=str(qres["opposite"].get("clause") or ""),
                )
                suggested = -value if value else value
                return _reject(
                    "value_not_found",
                    reason,
                    reason_code="opposite_direction",
                    suggestion=reason,
                    suggestion_adjustment={
                        "field": "value",
                        "new_value": suggested,
                        "reason": reason,
                        "evidence_ids": evidence_ids,
                    },
                )
            if qres["precision"] is not None:
                anchors = list(qres["precision"].get("approximate_anchors") or [])
                expression = anchors[0]["expression"] if anchors else ""
                anchor_value = anchors[0]["anchor_value"] if anchors else value
                reason = get_i18n().t(
                    "validation.data_refs.reason_precision_unverified",
                    value=f"{value:g}",
                    unit=unit,
                    expression=expression,
                    anchor=f"{anchor_value:g}",
                )
                return _reject(
                    "precision_unverified",
                    reason,
                    reason_code="precision_unverified",
                    extra={"approximate_anchors": anchors},
                )
            if qres["anchor_scale"] is not None:
                scale = qres["anchor_scale"]
                suggested = scale["suggested_value"]
                suggestion = get_i18n().t(
                    "validation.data_refs.suggestion_10x_quote",
                    value=value,
                    unit=unit,
                    quoted=suggested,
                )
                return _reject(
                    "value_scale_mismatch",
                    suggestion,
                    reason_code="value_scale_mismatch",
                    suggestion=suggestion,
                    suggestion_adjustment={
                        "field": "value",
                        "new_value": suggested,
                        "reason": suggestion,
                        "evidence_ids": evidence_ids,
                    },
                )
            if qres["cross"] is not None:
                conflict = qres["cross"]
                reason = get_i18n().t(
                    "validation.data_refs.reason_unit_dimension_mismatch",
                    value=f"{value:g}",
                    unit=unit,
                    text_unit=str(conflict.get("text_unit") or ""),
                )
                return _reject(
                    "unit_dimension_mismatch",
                    reason,
                    reason_code="unit_dimension_mismatch",
                    extra={"dimension_conflict": conflict},
                )
            if mapping_matched:
                # The quote is a mapping/JSON field entry already verified
                # against the evidence payload (key + value match).
                return _outcome(ref, "verified", local_warnings=local_warnings)
            if (
                not qres["matched"]
                and quote_verbatim
                and not _unit_known_spec(unit).get("known")
                and _unit_label_in_texts(unit, texts)
                and _value_verbatim_in_quote(value, quote)
                and _period_matches_quote_dates(ref, quote)
            ):
                # Macro series carry their unit on a separate header line
                # ("- Units: Index 1982-1984=100"), not next to the quoted
                # number. The value is verbatim in the quote and the unit label
                # is locatable in the evidence text, so the direct reference is
                # consistent. A fabricated unit or wrong value is still rejected.
                return _outcome(ref, "verified", local_warnings=local_warnings)
            # Approximate/threshold quotes are qualitative claims anchored at
            # the stated bound; they are partial even when the quote wording is
            # not verbatim in the evidence. Exact matches still require a
            # verbatim quote before they can verify.
            if qres["matched"] and (quote_verbatim or qres["approximate"] is not None):
                approximate = bool(qres["approximate"])
                if qres["sign_inferred"]:
                    local_warnings.append(
                        _warn(
                            ref_id,
                            "validation.data_refs.warn_sign_inferred",
                            value=value,
                            unit=unit,
                        )
                    )
                if qres.get("negative_magnitude"):
                    local_warnings.append(
                        _warn(ref_id, "validation.data_refs.warn_negative_magnitude")
                    )
                if qres["approximate"] is not None:
                    claim = qres["approximate"]
                    local_thresholds.append(
                        {
                            "ref_id": ref_id,
                            "expression": claim["expression"],
                            "semantics": claim["semantics"],
                            "bound": claim["bound"],
                            "value": value,
                            "unit": unit,
                            "evidence_ids": evidence_ids,
                        }
                    )
                    local_warnings.append(
                        _warn(
                            ref_id,
                            "validation.data_refs.warn_approximate_claim",
                            expression=claim["expression"],
                            value=value,
                            unit=unit,
                        )
                    )
                if (
                    qres["exact"]
                    and quote_verbatim
                    and not qres["sign_inferred"]
                    and not approximate
                ):
                    return _outcome(ref, "verified", local_warnings=local_warnings)
                return _outcome(
                    ref,
                    "partial",
                    local_warnings=local_warnings,
                    local_thresholds=local_thresholds,
                    approximate=approximate,
                )

        source_path = str(ref.get("source_path") or "").strip()
        if source_path:
            payload = (
                _read_view_for(evidence_view, evidence_ids[0]) if evidence_ids else None
            )
            resolved_result = _resolve_source_path(payload, source_path)
            resolved, parent = resolved_result if resolved_result else (None, None)
            path_ok = _resolved_value_matches(resolved, value, unit)
            conflict = _path_semantic_conflict(source_path, ref)
            if not conflict:
                label = _field_label(parent)
                if label and not _label_matches_basis(
                    label,
                    str(ref.get("metric") or ""),
                    str(ref.get("basis") or ""),
                ):
                    conflict = label
            if path_ok is True:
                if conflict:
                    reason = get_i18n().t(
                        "validation.data_refs.reason_basis_mismatch", label=conflict
                    )
                    return _reject(
                        "basis_mismatch",
                        reason,
                        reason_code="basis_mismatch",
                        source_path_value=resolved,
                    )
                date_mismatch = _source_path_date_mismatch(parent, ref)
                if date_mismatch is None:
                    return _outcome(ref, "verified")
                recovered = _recover_source_path(payload, ref, value, unit, source_path)
                if recovered is not None:
                    local_warnings.append(
                        _warn(
                            ref_id,
                            "validation.data_refs.warn_source_path_recovered",
                            path=recovered["path"],
                        )
                    )
                    return _outcome(ref, "partial", local_warnings=local_warnings)
                record_date, period = date_mismatch
                reason = get_i18n().t(
                    "validation.data_refs.reason_source_path_date_mismatch",
                    record_date=record_date,
                    period=period,
                )
                return _reject(
                    "source_path_mismatch",
                    reason,
                    reason_code="source_path_mismatch",
                    source_path_value=resolved,
                )
            if isinstance(resolved, str) and path_ok is None:
                sres = _match_direct_in_text(
                    value, unit, resolved, metric=str(ref.get("metric") or "")
                )
                if sres["opposite"]:
                    reason = get_i18n().t(
                        "validation.data_refs.reason_opposite_direction",
                        value=value,
                        unit=unit,
                        clause=str(sres["opposite"].get("clause") or ""),
                    )
                    suggested = -value if value else value
                    return _reject(
                        "value_not_found",
                        reason,
                        reason_code="opposite_direction",
                        suggestion=reason,
                        suggestion_adjustment={
                            "field": "value",
                            "new_value": suggested,
                            "reason": reason,
                            "evidence_ids": evidence_ids,
                        },
                    )
                if sres["matched"]:
                    if conflict:
                        reason = get_i18n().t(
                            "validation.data_refs.reason_basis_mismatch", label=conflict
                        )
                        return _reject(
                            "basis_mismatch",
                            reason,
                            reason_code="basis_mismatch",
                            source_path_value=resolved,
                        )
                    date_mismatch = _source_path_date_mismatch(parent, ref)
                    if date_mismatch is not None:
                        record_date, period = date_mismatch
                        reason = get_i18n().t(
                            "validation.data_refs.reason_source_path_date_mismatch",
                            record_date=record_date,
                            period=period,
                        )
                        return _reject(
                            "source_path_mismatch",
                            reason,
                            reason_code="source_path_mismatch",
                            source_path_value=resolved,
                        )
                    if sres["approximate"] is not None:
                        claim = sres["approximate"]
                        local_thresholds.append(
                            {
                                "ref_id": ref_id,
                                "expression": claim["expression"],
                                "semantics": claim["semantics"],
                                "bound": claim["bound"],
                                "value": value,
                                "unit": unit,
                                "evidence_ids": evidence_ids,
                            }
                        )
                        local_warnings.append(
                            _warn(
                                ref_id,
                                "validation.data_refs.warn_approximate_claim",
                                expression=claim["expression"],
                                value=value,
                                unit=unit,
                            )
                        )
                        return _outcome(
                            ref,
                            "partial",
                            local_warnings=local_warnings,
                            local_thresholds=local_thresholds,
                            approximate=True,
                        )
                    if sres["sign_inferred"]:
                        local_warnings.append(
                            _warn(
                                ref_id,
                                "validation.data_refs.warn_sign_inferred",
                                value=value,
                                unit=unit,
                            )
                        )
                        return _outcome(
                            ref, "partial", local_warnings=local_warnings
                        )
                    if sres.get("negative_magnitude"):
                        local_warnings.append(
                            _warn(ref_id, "validation.data_refs.warn_negative_magnitude")
                        )
                        return _outcome(
                            ref, "partial", local_warnings=local_warnings
                        )
                    return _outcome(ref, "verified")
            if conflict:
                reason = get_i18n().t(
                    "validation.data_refs.reason_basis_mismatch", label=conflict
                )
                return _reject(
                    "basis_mismatch",
                    reason,
                    reason_code="basis_mismatch",
                    source_path_value=resolved,
                )
            recovered_count = 0
            recovered: dict[str, Any] | None = None
            for evidence_id in evidence_ids:
                candidate_payload = _read_view_for(evidence_view, evidence_id)
                candidate = _recover_source_path(
                    candidate_payload, ref, value, unit, source_path
                )
                if candidate is not None:
                    recovered_count += 1
                    recovered = {**candidate, "evidence_id": evidence_id}
            if recovered_count == 1 and recovered is not None:
                local_warnings.append(
                    _warn(
                        ref_id,
                        "validation.data_refs.warn_source_path_recovered",
                        path=recovered["path"],
                    )
                )
                return _outcome(ref, "partial", local_warnings=local_warnings)
            if resolved_result is not None and resolved is not None and path_ok is False:
                reason = get_i18n().t(
                    "validation.data_refs.reason_source_path_mismatch"
                )
                return _reject(
                    "source_path_mismatch",
                    reason,
                    reason_code="source_path_mismatch",
                    source_path_value=resolved,
                )

        for text in texts:
            # Evidence fallback intentionally accepts a bare numeric field
            # (for example an embedded CSV column or JSON numeric value)
            # because JSON payloads rarely repeat the unit next to each number.
            # The result is only partial + warning, never verified.
            eres = _match_direct_in_text(
                value,
                unit,
                text,
                require_unit=False,
                detect_conflicts=False,
                metric=str(ref.get("metric") or ""),
            )
            if not eres["matched"]:
                continue
            approximate = bool(eres["approximate"])
            if eres.get("negative_magnitude"):
                local_warnings.append(
                    _warn(ref_id, "validation.data_refs.warn_negative_magnitude")
                )
            if eres["approximate"] is not None:
                claim = eres["approximate"]
                local_thresholds.append(
                    {
                        "ref_id": ref_id,
                        "expression": claim["expression"],
                        "semantics": claim["semantics"],
                        "bound": claim["bound"],
                        "value": value,
                        "unit": unit,
                        "evidence_ids": evidence_ids,
                    }
                )
                local_warnings.append(
                    _warn(
                        ref_id,
                        "validation.data_refs.warn_approximate_claim",
                        expression=claim["expression"],
                        value=value,
                        unit=unit,
                    )
                )
            if eres["sign_inferred"]:
                local_warnings.append(
                    _warn(
                        ref_id,
                        "validation.data_refs.warn_sign_inferred",
                        value=value,
                        unit=unit,
                    )
                )
            local_warnings.append(
                _warn(ref_id, "validation.data_refs.warn_period_basis")
            )
            return _outcome(
                ref,
                "partial",
                local_warnings=local_warnings,
                local_thresholds=local_thresholds,
                approximate=approximate,
            )

        if unit_dimension(unit) == "count" and _chinese_count_phrase_match(
            ref, evidence_view, evidence_ids, value
        ):
            local_warnings.append(
                _warn(ref_id, "validation.data_refs.warn_count_chinese_numeral")
            )
            return _outcome(ref, "partial", local_warnings=local_warnings)

        probe = _probe_scale_candidates(
            ref, value, unit, texts, quote, evidence_view, evidence_ids
        )
        if probe is not None:
            best = probe["best"]
            suggestion = get_i18n().t(
                "validation.data_refs.suggestion_10x_ambiguous"
                if probe["ambiguous"]
                else (
                    "validation.data_refs.suggestion_10x_quote"
                    if best.get("source") == "quote"
                    else "validation.data_refs.suggestion_10x_evidence"
                ),
                value=value,
                unit=unit,
                candidates=", ".join(
                    f"{item['value']:g} ({item.get('evidence_id') or 'quote'})"
                    for item in probe["candidates"]
                ),
                quoted=best["value"],
                closest=best["value"],
            )
            failure_kind = (
                "value_scale_ambiguous" if probe["ambiguous"] else "value_scale_mismatch"
            )
            adjustment: dict[str, Any] | None = None
            if failure_kind == "value_scale_mismatch":
                adjustment = {
                    "field": "value",
                    "new_value": round(float(best["value"]), 6),
                    "reason": suggestion,
                    "evidence_ids": evidence_ids,
                }
            return _reject(
                failure_kind,
                suggestion,
                reason_code=failure_kind,
                suggestion=suggestion,
                suggestion_adjustment=adjustment,
                extra={"scale_probe_candidates": probe["candidates"]},
            )

        for text in texts:
            cross = _cross_dimension_conflict_in_text(
                value, unit, text, max_matches=4000
            )
            if cross is not None:
                reason = get_i18n().t(
                    "validation.data_refs.reason_unit_dimension_mismatch",
                    value=f"{value:g}",
                    unit=unit,
                    text_unit=str(cross.get("text_unit") or ""),
                )
                return _reject(
                    "unit_dimension_mismatch",
                    reason,
                    reason_code="unit_dimension_mismatch",
                    extra={"dimension_conflict": cross},
                )

        return _reject(
            "value_not_found",
            get_i18n().t("validation.data_refs.reason_value_not_found"),
            reason_code="value_not_found",
        )

    def _evaluate(ref_id: str, stack: list[str]) -> dict[str, Any]:
        if ref_id in outcomes:
            return outcomes[ref_id]
        ref = ref_map.get(ref_id)
        if ref is None:
            return {
                "ref_id": ref_id,
                "status": "rejected",
                "rejection": None,
                "warnings": [],
                "threshold_claims": [],
                "approximate": False,
                "meta": {"value": 0.0, "unit": "", "period": "", "basis": "", "status": "rejected", "approximate": False},
            }
        if ref_id in stack:
            reason = get_i18n().t(
                "validation.data_refs.reason_derived_cycle", ref_id=ref_id
            )
            details = _build_rejection(
                ref,
                "derived_unverified",
                reason,
                evidence_view,
                reason_code=REASON_INPUT_MISSING,
                suggestion=reason,
                suggestion_adjustment=None,
                extra={"derived_detail": "cycle"},
                include_closest=False,
            )
            outcome = _outcome(ref, "rejected", rejection=details)
            return outcome

        evidence_ids = list(ref.get("evidence_ids") or [])
        missing = [
            evidence_id
            for evidence_id in evidence_ids
            if evidence_id not in valid_evidence_ids
        ]
        if missing:
            details = _build_rejection(
                ref,
                "unknown_evidence",
                get_i18n().t(
                    "validation.data_refs.reason_unknown_evidence",
                    ids=", ".join(missing),
                ),
                evidence_view,
                evidence_ids=evidence_ids,
                reason_code="unknown_evidence",
            )
            outcome = _outcome(ref, "rejected", rejection=details)
            outcomes[ref_id] = outcome
            return outcome

        unavailable = [
            (evidence_id, _evidence_unavailable(evidence_view, evidence_id))
            for evidence_id in evidence_ids
        ]
        unavailable = [(evidence_id, error) for evidence_id, error in unavailable if error]
        if unavailable:
            evidence_id, error = unavailable[0]
            details = _build_rejection(
                ref,
                "evidence_unavailable",
                get_i18n().t(
                    "validation.data_refs.reason_evidence_unavailable",
                    evidence_id=evidence_id,
                    error=error,
                ),
                evidence_view,
                evidence_ids=evidence_ids,
                reason_code="evidence_unavailable",
            )
            outcome = _outcome(ref, "rejected", rejection=details)
            outcomes[ref_id] = outcome
            return outcome

        if _is_scenario_assumption(ref):
            claim = {
                "ref_id": ref_id,
                "metric": str(ref.get("metric") or ""),
                "value": _parse_number(ref.get("value")),
                "unit": str(ref.get("unit") or ""),
                "period": str(ref.get("period") or ""),
                "basis": str(ref.get("basis") or ""),
                "note": str(ref.get("note") or ""),
                "evidence_ids": evidence_ids,
                "has_formula": bool(ref.get("formula")),
            }
            outcome = _outcome(
                ref,
                "partial",
                local_warnings=[
                    _warn(ref_id, "validation.data_refs.warn_scenario_assumption")
                ],
                scenario_claim=claim,
            )
            outcomes[ref_id] = outcome
            return outcome

        formula = str(ref.get("formula") or "").strip()
        inputs = list(ref.get("inputs") or [])
        quote_derived_marker = _quote_has_derived_marker(ref.get("quote"))
        is_derived = bool(
            formula or inputs or quote_derived_marker or _quote_has_calculation(ref)
        )
        if not is_derived:
            outcome = _direct_evaluate(ref)
            outcomes[ref_id] = outcome
            return outcome

        next_stack = stack + [ref_id]
        spec = parse_derived_spec(ref)
        input_names = list(spec.get("input_ref_names") or [])
        resolved_inputs: dict[str, dict[str, Any]] = {}
        for name in input_names:
            if name not in ref_map:
                continue
            child = _evaluate(name, next_stack)
            meta = child.get("meta") or {}
            resolved_inputs[name] = {
                "value": meta.get("value", 0.0),
                "unit": meta.get("unit", ""),
                "period": meta.get("period", ""),
                "basis": meta.get("basis", ""),
                "status": child.get("status"),
                "approximate": bool(child.get("approximate")),
            }
        ev = evaluate_derived_ref(ref, spec, resolved_inputs)
        if not ev.get("ok"):
            reason_code = str(ev.get("reason_code") or REASON_FORMULA_INVALID)
            reason = _derived_reason_text(ref, reason_code, ev)
            suggestion_adjustment = _derived_suggestion_adjustment(
                ref, reason_code, ev, reason
            )
            suggestion_map = {
                REASON_FORMULA_INVALID: "validation.data_refs.suggestion_derived_formula_invalid",
                REASON_INPUT_MISSING: "validation.data_refs.suggestion_derived_input_missing",
                REASON_DIMENSION_MISMATCH: "validation.data_refs.suggestion_derived_dimension_mismatch",
                REASON_PERIOD_MISMATCH: "validation.data_refs.suggestion_derived_period_mismatch",
                REASON_BASIS_MISMATCH: "validation.data_refs.suggestion_derived_basis_mismatch",
                REASON_VALUE_MISMATCH: "validation.data_refs.suggestion_derived_value_mismatch",
                REASON_UNIT_MISMATCH: "validation.data_refs.suggestion_derived_unit_mismatch",
                REASON_UNKNOWN_UNIT: "validation.data_refs.suggestion_derived_unit_mismatch",
                REASON_PRECISION_UNVERIFIED: "validation.data_refs.suggestion_derived_precision_unverified",
            }
            suggestion_key = suggestion_map.get(
                reason_code, "validation.data_refs.suggestion_derived_unverified"
            )
            suggestion_kwargs: dict[str, Any] = {}
            if reason_code == REASON_VALUE_MISMATCH:
                try:
                    computed_value = float((ev.get("context") or {}).get("computed"))
                    suggestion_kwargs["computed"] = f"{computed_value:g}"
                except (TypeError, ValueError):
                    suggestion_kwargs["computed"] = "-"
            suggestion = get_i18n().t(suggestion_key, **suggestion_kwargs)
            if suggestion_adjustment is not None:
                suggestion_adjustment["reason"] = suggestion
            details = _build_rejection(
                ref,
                "derived_unverified",
                reason,
                evidence_view,
                evidence_ids=evidence_ids,
                reason_code=reason_code,
                suggestion=suggestion,
                suggestion_adjustment=suggestion_adjustment,
                extra={
                    "derived_detail": ev.get("detail"),
                    "derived_context": ev.get("context") or {},
                },
                include_closest=False,
            )
            outcome = _outcome(ref, "rejected", rejection=details)
            outcomes[ref_id] = outcome
            return outcome

        local_warnings: list[str] = []
        for warning in ev.get("warnings") or []:
            if warning == "approximate_input":
                local_warnings.append(
                    _warn(ref_id, "validation.data_refs.warn_derived_approximate_input")
                )
            elif warning == "partial_input":
                local_warnings.append(
                    _warn(ref_id, "validation.data_refs.warn_derived_partial_input")
                )
        approximate = "approximate_input" in (ev.get("warnings") or [])
        status = str(ev.get("status") or "verified")
        outcome = _outcome(
            ref,
            status if status in {"verified", "partial"} else "verified",
            local_warnings=local_warnings,
            approximate=approximate,
        )
        outcomes[ref_id] = outcome
        return outcome

    for index, ref in enumerate(refs):
        rid = str(ref.get("ref_id") or f"__ref_{index}")
        outcome = _evaluate(rid, [])
        warnings.extend(outcome.get("warnings") or [])
        threshold_claims.extend(outcome.get("threshold_claims") or [])
        if outcome.get("scenario_claim"):
            scenario_claims.append(outcome["scenario_claim"])
        status = outcome.get("status")
        if status == "rejected":
            rejection = outcome.get("rejection")
            if rejection is not None:
                rejected.append(rejection)
            else:
                rejected.append(
                    {
                        "ref_id": rid,
                        "failure_kind": "derived_unverified",
                        "reason_code": REASON_INPUT_MISSING,
                        "reason": get_i18n().t(
                            "validation.data_refs.reason_derived_input_missing",
                            missing=rid,
                        ),
                    }
                )
        elif status == "partial":
            partial.append(rid)
        else:
            verified.append(rid)

    if rejected:
        status = "rejected"
    elif partial:
        status = "partial"
    else:
        status = "verified"
    return {
        "status": status,
        "verified": verified,
        "partial": partial,
        "rejected": rejected,
        "warnings": warnings,
        "threshold_claims": threshold_claims,
        "scenario_claims": scenario_claims,
        "checked_count": len(refs),
    }


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "on"}
    return bool(value)


def _ref_snapshot_key(ref: Mapping[str, Any]) -> str:
    return json.dumps(dict(ref), ensure_ascii=False, sort_keys=True, default=str)


def _manual_exemptions_by_ref(
    fields: Mapping[str, Any],
    refs: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    """Return the latest valid manual exemption per ``ref_id``.

    An exemption only applies when it was explicitly confirmed, saved as a
    ``manual_override``, and the current normalized ref still matches the
    adjustment's ``ref_after`` snapshot. Any later edit to the ref invalidates
    the old exemption and requires a fresh human confirmation.
    """
    current = {
        str(ref.get("ref_id") or ""): _ref_snapshot_key(ref) for ref in refs
    }
    exemptions: dict[str, Mapping[str, Any]] = {}
    for adjustment in fields.get("manual_adjustments") or []:
        if not isinstance(adjustment, Mapping):
            continue
        if str(adjustment.get("status") or "") != "manual_override":
            continue
        if not _as_bool(adjustment.get("allow_unverified")):
            continue
        if not _as_bool(adjustment.get("confirmed")):
            continue
        ref_id = str(adjustment.get("ref_id") or "")
        if not ref_id or ref_id not in current:
            continue
        ref_after = adjustment.get("ref_after")
        if not isinstance(ref_after, Mapping):
            continue
        if _ref_snapshot_key(ref_after) != current[ref_id]:
            continue
        exemptions[ref_id] = adjustment
    return exemptions


def validate_output_data_refs(
    output: Any,
    evidence_view: Any,
    role_id: str | None = None,
    *,
    log: bool = True,
) -> dict[str, Any] | None:
    """Validate ``data_refs`` on a RoleOutput and store the result in fields."""
    fields = getattr(output, "fields", None)
    if not isinstance(fields, dict):
        return None
    raw_refs = fields.get("data_refs")
    if raw_refs is None:
        return None
    if not raw_refs:
        validation = {
            "status": "missing",
            "verified": [],
            "partial": [],
            "rejected": [],
            "exempted": [],
            "warnings": ["data_refs is empty"],
            "checked_count": 0,
            "role_id": role_id or getattr(output, "role_id", "role"),
            "checked_at": datetime.now().isoformat(timespec="seconds"),
        }
        fields["data_ref_validation"] = validation
        logger.warning(
            get_i18n().t(
                "evidence.logs.no_data_refs",
                role_id=role_id or getattr(output, "role_id", "role"),
            )
        )
        return validation
    refs: list[dict[str, Any]] = []
    try:
        refs = normalize_data_refs(raw_refs)
    except ValueError as exc:
        validation = {
            "status": "rejected",
            "verified": [],
            "partial": [],
            "rejected": [{"ref_id": "", "reason": str(exc)}],
            "exempted": [],
            "warnings": [],
            "checked_count": 0,
        }
    else:
        fields["data_refs"] = refs
        validation = validate_data_refs(refs, evidence_view)
    exemptions = _manual_exemptions_by_ref(fields, refs)
    remaining_rejected: list[dict[str, Any]] = []
    exempted: list[dict[str, Any]] = []
    for item in validation.get("rejected", []):
        ref_id = str(item.get("ref_id") or "")
        failure_kind = item.get("failure_kind")
        adjustment = exemptions.get(ref_id)
        if adjustment is not None and failure_kind != "unknown_evidence":
            exempted.append(
                {
                    "ref_id": ref_id,
                    "failure_kind": failure_kind,
                    "reason_code": item.get("reason_code") or failure_kind,
                    "reason": item.get("reason"),
                    "report": item.get("report"),
                    "quote": item.get("quote"),
                    "evidence_ids": item.get("evidence_ids"),
                    "adjustment_id": adjustment.get("adjustment_id"),
                    "confirmed": True,
                    "source": adjustment.get("source"),
                    "author": adjustment.get("author"),
                    "exemption_reason": adjustment.get("reason"),
                    "adjusted_at": adjustment.get("created_at"),
                }
            )
            continue
        remaining_rejected.append(item)
    validation["rejected"] = remaining_rejected
    validation["exempted"] = exempted
    if exempted and not remaining_rejected and validation.get("status") == "rejected":
        # Exempted refs were accepted by a human, not verified by the machine.
        validation["status"] = "partial"
    validation.setdefault("role_id", role_id or getattr(output, "role_id", "role"))
    validation.setdefault("checked_at", datetime.now().isoformat(timespec="seconds"))
    narrative = str(getattr(output, "narrative", "") or "")
    narrative_conflicts: list[str] = []
    for item in validation.get("rejected", []):
        ref_id = str(item.get("ref_id") or "")
        ref = next(
            (
                candidate
                for candidate in refs
                if str(candidate.get("ref_id") or "") == ref_id
            ),
            None,
        )
        if ref is None:
            continue
        try:
            value = float(ref.get("value"))
        except (TypeError, ValueError):
            continue
        unit = str(ref.get("unit") or "")
        if _value_in_text(value, unit, narrative) or (
            value < 0 and _value_in_text(abs(value), unit, narrative)
        ):
            narrative_conflicts.append(ref_id)
    validation["narrative_conflicts"] = narrative_conflicts
    validation["downstream_allowed"] = validation["status"] != "rejected"
    fields["data_ref_validation"] = validation
    label = validation["role_id"]
    if log:
        if validation["status"] != "verified":
            logger.warning(
                get_i18n().t(
                    "evidence.logs.validation_summary",
                    role_id=label,
                    status=validation["status"],
                    verified=len(validation["verified"]),
                    partial=len(validation["partial"]),
                    rejected=len(validation["rejected"]),
                    exempted=len(validation.get("exempted", [])),
                )
            )
        if validation.get("exempted"):
            logger.warning(
                get_i18n().t(
                    "evidence.logs.validation_exempted",
                    role_id=label,
                    count=len(validation["exempted"]),
                    items="; ".join(
                        f"{item.get('ref_id')}: {item.get('failure_kind')} "
                        f"({item.get('adjustment_id')})"
                        for item in validation["exempted"]
                    ),
                )
            )
        if validation["status"] == "rejected":
            logger.warning(
                get_i18n().t(
                    "evidence.logs.validation_rejected",
                    role_id=label,
                    count=len(validation["rejected"]),
                    items="; ".join(
                        f"{item.get('ref_id')}: {item.get('reason')}"
                        for item in validation["rejected"]
                    ),
                )
            )
        if narrative_conflicts:
            logger.warning(
                get_i18n().t(
                    "evidence.logs.narrative_conflicts",
                    role_id=label,
                    values=", ".join(narrative_conflicts),
                )
            )
        elif validation["warnings"]:
            logger.warning(
                get_i18n().t(
                    "evidence.logs.validation_warnings",
                    role_id=label,
                    warnings="; ".join(validation["warnings"]),
                )
            )
    return validation
