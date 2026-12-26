"""结构化数据引用与确定性校验。

分析师在 narrative 之外输出 ``data_refs``，每条引用记录一个关键数值及其
单位、期间、口径和证据来源。本模块只做可由代码稳定判断的检查：结构是否
合法、证据 ID 是否存在、数值是否能在引用的证据中找到。语义判断仍由角色
和 PM 审核负责。
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import yaml

from tradingagents.evidence.record_dates import (
    normalize_date,
    record_date_key,
    sort_payload_record_lists,
)
from tradingagents.utils import get_i18n

logger = logging.getLogger(__name__)

_NUMBER_PATTERN = re.compile(
    r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
)
_PATH_TOKEN_PATTERN = re.compile(r"([^.[\]]+)(?:\[(\d+)\])?")
_MAPPING_QUOTE_PATTERN = re.compile(
    r"^\s*(?P<container>[A-Za-z_][A-Za-z0-9_.]*)?\s*"
    r"\[\s*['\"]?(?P<key>[^\]'\"]+)['\"]?\s*\]\s*[:=]\s*"
    r"(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)\s*$"
)
_DOTTED_MAPPING_QUOTE_PATTERN = re.compile(
    r"^\s*(?P<container>[A-Za-z_][A-Za-z0-9_.]*)\.(?P<key>[^.\[\]\s]+)\s*"
    r"[:=]\s*(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)\s*$"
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
    return _UNIT_CORRECTIONS.get(key, key)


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


def _unit_suffixes() -> tuple[str, ...]:
    units = {key for key in _UNIT_MULTIPLIERS if key}
    units.update({"%", "％", "倍", "index", "price", "点", "bps"})
    return tuple(sorted(units, key=len, reverse=True))


_UNIT_SUFFIXES = _unit_suffixes()


def _match_unit_suffix(text: str) -> str | None:
    # Only a short prefix can match a known unit; avoid copying the whole tail
    # for every number in large evidence payloads.
    index = 0
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    tail_folded = text[index : index + 32].casefold()
    for unit in _UNIT_SUFFIXES:
        unit_folded = unit.casefold()
        if not tail_folded.startswith(unit_folded):
            continue
        # ASCII word units need a boundary: "$50b" matches, "5 big" does not.
        if unit.isascii() and unit[-1:].isalpha():
            end = len(unit_folded)
            if end < len(tail_folded) and tail_folded[end].isalnum():
                continue
        return unit
    return None


def _iter_numbers_with_unit_labels(
    text: str,
) -> Iterable[tuple[float, str | None, float | None]]:
    """Yield ``(number, matched_unit, multiplier)`` for numbers in text."""
    for match in _NUMBER_PATTERN.finditer(text or ""):
        if _is_ticker_date_token(text, match):
            continue
        raw = match.group(0).replace(",", "")
        try:
            number = float(raw)
        except ValueError:
            continue
        unit = _match_unit_suffix(text[match.end() : match.end() + 64])
        multiplier = None
        if unit is not None:
            multiplier = _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit), 1.0)
        yield number, unit, multiplier


def _iter_numbers_with_units(text: str) -> Iterable[tuple[float, float | None]]:
    """Yield numbers with their trailing unit multiplier when one is present."""
    for number, _unit, multiplier in _iter_numbers_with_unit_labels(text):
        yield number, multiplier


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
    rf"亿元|亿|万元|万|千元|元|%|％|成|家|户|个|笔|条|次|"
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


def _looks_derived(ref: Mapping[str, Any]) -> bool:
    metric = str(ref.get("metric") or "").casefold()
    quote = str(ref.get("quote") or "").casefold()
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
    if any(
        marker in quote
        for marker in ("derived", "derived:", "计算", "公式", "推算", "推导")
    ):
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
) -> dict[str, Any]:
    value = _parse_number(ref.get("value"))
    unit = str(ref.get("unit") or "")
    cited = list(evidence_ids or ref.get("evidence_ids") or [])
    details: dict[str, Any] = {
        "ref_id": str(ref.get("ref_id") or ""),
        "failure_kind": failure_kind,
        "reason": reason,
        "report": _report_snapshot(ref),
        "quote": ref.get("quote") or "",
        "evidence_ids": cited,
        "closest_matches": [],
        "suggestion": "",
        "suggestion_adjustment": None,
    }
    if source_path_value is not None:
        details["source_path_value"] = source_path_value
    if evidence_view is not None and cited:
        details["closest_matches"] = _closest_number_matches(
            value, unit, cited, evidence_view, limit=5
        )

    if failure_kind == "value_not_found":
        threshold_claims = _threshold_claims(ref)
        if threshold_claims:
            claim = threshold_claims[0]
            details["threshold_claim"] = True
            details["threshold_expression"] = claim["expression"]
            details["threshold_bound"] = claim["bound"]
            details["threshold_semantics"] = claim["semantics"]
            details["suggestion"] = _threshold_claim_suggestion()
            return details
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
    elif failure_kind == "evidence_unavailable":
        details["suggestion"] = get_i18n().t(
            "validation.data_refs.suggestion_evidence_unavailable"
        )
    elif failure_kind == "unknown_evidence":
        details["suggestion"] = get_i18n().t(
            "validation.data_refs.suggestion_unknown_evidence"
        )
    elif failure_kind == "source_path_mismatch":
        details["suggestion"] = get_i18n().t(
            "validation.data_refs.suggestion_source_path_mismatch"
        )
    elif failure_kind == "basis_mismatch":
        details["suggestion"] = get_i18n().t(
            "validation.data_refs.suggestion_basis_mismatch"
        )
    elif failure_kind == "unsupported_unit":
        details["suggestion"] = _unsupported_unit_suggestion(ref, details)
    elif failure_kind == "derived_unverified":
        details["suggestion"] = get_i18n().t(
            "validation.data_refs.suggestion_derived_unverified"
        )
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


def _resolve_source_path(payload: Any, path: str) -> tuple[Any, Any] | None:
    current = payload
    parent = None
    for token, index in _PATH_TOKEN_PATTERN.findall(path or ""):
        if token == "raw_payload":
            current = payload
            parent = None
            continue
        if isinstance(current, Mapping):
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
        if index:
            if not isinstance(current, list):
                return None
            parent = current
            try:
                current = current[int(index)]
            except (IndexError, ValueError):
                return None
    return current, parent


_SINGLE_DATE_PATTERN = re.compile(r"\d{4}[-/]?\d{2}[-/]?\d{2}")


def _source_path_date_mismatch(
    parent: Any,
    ref: Mapping[str, Any],
) -> tuple[str, str] | None:
    """Detect a resolved dated record whose date conflicts with ``ref.period``.

    Numeric comparison has a small tolerance (for prices up to 1%), so a wrong
    record with a nearby value could still pass. When the resolved parent is a
    dated record and ``period`` is a single explicit date, require the dates to
    match. Range or textual periods are left unconstrained.
    """
    if not isinstance(parent, Mapping):
        return None
    date_key = record_date_key([dict(parent)])
    if not date_key:
        return None
    period_text = str(ref.get("period") or "").strip()
    if len(_SINGLE_DATE_PATTERN.findall(period_text)) != 1:
        return None
    record_date = normalize_date(parent.get(date_key))
    period_date = normalize_date(period_text)
    if record_date and period_date and record_date != period_date:
        return str(parent.get(date_key) or ""), period_text
    return None


def _mapping_quote_matches(
    quote: str,
    ref: Mapping[str, Any],
    evidence_view: Any,
    evidence_ids: Sequence[str],
) -> bool:
    """Verify quotes that describe a mapping entry, e.g. ``values["2026-12-08"]: 3.8``."""
    for pattern in (_MAPPING_QUOTE_PATTERN, _DOTTED_MAPPING_QUOTE_PATTERN):
        match = pattern.match(quote)
        if not match:
            continue
        container = (match.group("container") or "").strip()
        key = match.group("key").strip()
        try:
            quote_value = _parse_number(match.group("value"))
            value = _parse_number(ref.get("value"))
        except ValueError:
            return False
        unit = str(ref.get("unit") or "")
        if not (
            _numbers_match(quote_value, _candidate_values(value, unit))
            or _percent_ratio_matches(quote_value, value, unit)
        ):
            return False
        path = f"{container}.{key}" if container else key
        for evidence_id in evidence_ids:
            payload = _read_view_for(evidence_view, evidence_id)
            resolved_result = _resolve_source_path(payload, path)
            if resolved_result and _resolved_value_matches(
                resolved_result[0], value, unit
            ):
                return True
        return False
    return False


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
    if basis == "attributable":
        return any(
            marker in normalized
            for marker in ("归母", "归属于母公司", "attributable")
        )
    if basis == "consolidated":
        if any(
            marker in normalized
            for marker in ("归母", "归属于母公司", "attributable")
        ):
            return False
        return any(
            marker in normalized
            for marker in ("净利润", "net income", "net profit")
        )
    return True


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
    return _numbers_match(
        number,
        _candidate_values(value, unit),
        relative_tolerance=relative_tolerance,
    ) or _percent_ratio_matches(number, value, unit)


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
    r"\s*[:：]\s*(?P<number>\d[\d,]*(?:\.\d+)?)"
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
    match = _COUNT_QUOTE_LABEL_PATTERN.search(quote)
    if not match:
        return None
    label = match.group("label").strip().casefold()
    if _raw_unit_key(label) not in _COUNT_QUOTE_LABELS:
        return None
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
    for evidence_id in evidence_ids:
        payload = _read_view_for(evidence_view, evidence_id)
        if payload is None:
            continue
        for field_path, items in _iter_arrays(payload):
            if len(items) == value and tokens & _count_text_tokens(field_path):
                return True
    return None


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


def validate_data_refs(
    refs: Sequence[Mapping[str, Any]],
    evidence_view: Any,
) -> dict[str, Any]:
    """Return deterministic validation results for normalized data refs."""
    valid_evidence_ids = set(getattr(evidence_view, "evidence_ids", set()))
    verified: list[str] = []
    partial: list[str] = []
    rejected: list[dict[str, Any]] = []
    warnings: list[str] = []
    threshold_claims: list[dict[str, Any]] = []
    scenario_claims: list[dict[str, Any]] = []

    for ref in refs:
        ref_id = str(ref.get("ref_id") or "")
        evidence_ids = list(ref.get("evidence_ids") or [])
        missing = [
            evidence_id
            for evidence_id in evidence_ids
            if evidence_id not in valid_evidence_ids
        ]
        if missing:
            rejected.append(
                _build_rejection(
                    ref,
                    "unknown_evidence",
                    get_i18n().t(
                        "validation.data_refs.reason_unknown_evidence",
                        ids=", ".join(missing),
                    ),
                    evidence_view,
                    evidence_ids=evidence_ids,
                )
            )
            continue

        unavailable = [
            (evidence_id, _evidence_unavailable(evidence_view, evidence_id))
            for evidence_id in evidence_ids
        ]
        unavailable = [(evidence_id, error) for evidence_id, error in unavailable if error]
        if unavailable:
            evidence_id, error = unavailable[0]
            rejected.append(
                _build_rejection(
                    ref,
                    "evidence_unavailable",
                    get_i18n().t(
                        "validation.data_refs.reason_evidence_unavailable",
                        evidence_id=evidence_id,
                        error=error,
                    ),
                    evidence_view,
                    evidence_ids=evidence_ids,
                )
            )
            continue

        if _is_scenario_assumption(ref):
            # 情景假设按定义无法在历史证据中逐字命中；统一判 partial + warning，
            # 不要求 quote/source_path/formula，也不阻断下游。evidence_ids 的
            # 存在性/可用性已在上面校验过，无效 ev-ID 仍会被拒绝。
            partial.append(ref_id)
            scenario_claims.append(
                {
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
            )
            warnings.append(
                get_i18n().t(
                    "validation.data_refs.warn_scenario_assumption",
                    ref_id=ref_id,
                )
            )
            continue

        if ref.get("formula"):
            # Derived facts need formula evaluation, which is a later step.
            partial.append(ref_id)
            warnings.append(
                get_i18n().t(
                    "validation.data_refs.warn_derived_not_recomputed",
                    ref_id=ref_id,
                )
            )
            continue

        if _quote_has_calculation(ref):
            rejected.append(
                _build_rejection(
                    ref,
                    "derived_unverified",
                    get_i18n().t("validation.data_refs.reason_derived_no_formula"),
                    evidence_view,
                )
            )
            continue

        unit = str(ref.get("unit") or "")
        if _unit_key(unit) in _NON_NUMERIC_KEYS:
            quote = str(ref.get("quote") or "").strip()
            if quote:
                normalized_quote = _normalize_quote(quote)
                if any(
                    normalized_quote in _normalize_quote(text)
                    for text in (
                        _evidence_text(evidence_view, evidence_id)
                        for evidence_id in evidence_ids
                    )
                ):
                    verified.append(ref_id)
                    continue
            partial.append(ref_id)
            warnings.append(
                get_i18n().t(
                    "validation.data_refs.warn_nondate_not_verified",
                    ref_id=ref_id,
                )
            )
            continue

        value = _parse_number(ref.get("value"))
        texts = [_evidence_text(evidence_view, evidence_id) for evidence_id in evidence_ids]

        quote = str(ref.get("quote") or "").strip()
        quote_ok: bool | None = None
        if quote:
            normalized_quote = _normalize_quote(quote)
            quote_ok = bool(normalized_quote) and any(
                normalized_quote in _normalize_quote(text) for text in texts
            )
            if not quote_ok:
                quote_ok = _mapping_quote_matches(
                    quote, ref, evidence_view, evidence_ids
                )
            if not quote_ok:
                warnings.append(
                    get_i18n().t(
                        "validation.data_refs.warn_quote_not_verbatim",
                        ref_id=ref_id,
                    )
                )

        source_path = str(ref.get("source_path") or "").strip()
        path_ok: bool | None = None
        if source_path:
            payload = _read_view_for(evidence_view, evidence_ids[0])
            resolved_result = _resolve_source_path(payload, source_path)
            resolved, parent = resolved_result if resolved_result else (None, None)
            path_ok = _resolved_value_matches(resolved, value, unit)
            if path_ok is False:
                rejected.append(
                    _build_rejection(
                        ref,
                        "source_path_mismatch",
                        get_i18n().t(
                            "validation.data_refs.reason_source_path_mismatch"
                        ),
                        evidence_view,
                        source_path_value=resolved,
                    )
                )
                continue
            if path_ok:
                date_mismatch = _source_path_date_mismatch(parent, ref)
                if date_mismatch is not None:
                    record_date, period = date_mismatch
                    rejected.append(
                        _build_rejection(
                            ref,
                            "source_path_mismatch",
                            get_i18n().t(
                                "validation.data_refs.reason_source_path_date_mismatch",
                                record_date=record_date,
                                period=period,
                            ),
                            evidence_view,
                            source_path_value=resolved,
                        )
                    )
                    continue
                label = _field_label(parent)
                if not _label_matches_basis(
                    label,
                    str(ref.get("metric") or ""),
                    str(ref.get("basis") or ""),
                ):
                    rejected.append(
                        _build_rejection(
                            ref,
                            "basis_mismatch",
                            get_i18n().t(
                                "validation.data_refs.reason_basis_mismatch",
                                label=label,
                            ),
                            evidence_view,
                            source_path_value=resolved,
                        )
                    )
                    continue
                verified.append(ref_id)
                continue

        threshold_candidates = _threshold_claims(ref)
        if threshold_candidates and not _value_in_text(value, unit, quote):
            matched_threshold = _matching_threshold_claim(ref)
            if matched_threshold is not None:
                partial.append(ref_id)
                threshold_claims.append(
                    {
                        "ref_id": ref_id,
                        "expression": matched_threshold["expression"],
                        "semantics": matched_threshold["semantics"],
                        "bound": matched_threshold["bound"],
                        "value": value,
                        "unit": unit,
                        "evidence_ids": evidence_ids,
                    }
                )
                warnings.append(
                    get_i18n().t(
                        "validation.data_refs.warn_threshold_bound",
                        ref_id=ref_id,
                        semantics=matched_threshold["semantics"],
                        expression=matched_threshold["expression"],
                        value=value,
                        unit=unit,
                    )
                )
                continue
            # Threshold wording is the only anchor. A value that is not even
            # present in the quote must not pass just because a small number
            # such as 1 appears somewhere in a large evidence payload.
            rejected.append(
                _build_rejection(
                    ref,
                    "value_not_found",
                    get_i18n().t("validation.data_refs.reason_threshold_mismatch"),
                    evidence_view,
                )
            )
            continue

        quote_dimension = unit_dimension(unit)
        quote_amounts = (
            _quote_amounts_for_dimension(quote, quote_dimension) if quote else []
        )
        multiplier = _UNIT_MULTIPLIER_KEYS.get(_unit_key(unit), 1.0)
        base_value = value * multiplier
        quote_amount_ok = any(
            _numbers_match(
                abs(amount),
                [abs(base_value)],
                relative_tolerance=1e-2,
            )
            for amount in quote_amounts
        )
        if quote_amount_ok and value < 0 and not any(
            _numbers_match(
                amount,
                [base_value],
                relative_tolerance=1e-2,
            )
            for amount in quote_amounts
        ):
            warnings.append(
                get_i18n().t(
                    "validation.data_refs.warn_negative_sign",
                    ref_id=ref_id,
                )
            )
        if (
            quote_amounts
            and not quote_amount_ok
            and quote_dimension == "amount"
            and not _value_in_text_any_sign(value, unit, quote)
        ):
            rejected.append(
                _build_rejection(
                    ref,
                    "value_not_found",
                    get_i18n().t(
                        "validation.data_refs.reason_value_unit_mismatch"
                    ),
                    evidence_view,
                )
            )
            continue
        search_texts = list(texts)
        value_found = quote_amount_ok or any(
            _value_in_text(value, unit, text) for text in search_texts
        )
        if not value_found and value < 0:
            value_found = any(
                _value_in_text(abs(value), unit, text) for text in search_texts
            )
            if value_found:
                warnings.append(
                        get_i18n().t(
                            "validation.data_refs.warn_negative_sign",
                            ref_id=ref_id,
                        )
                )
        elif not value_found and value > 0:
            value_found = any(
                _value_in_text(-value, unit, text) for text in search_texts
            )
            if value_found:
                warnings.append(
                    get_i18n().t(
                        "validation.data_refs.warn_negative_magnitude",
                        ref_id=ref_id,
                    )
                )
        # count 维度的非逐字计数（数组长度 / 中文数词）只允许带明确锚点的
        # 语义匹配，判 partial + warning，不伪造 verified，也不放行错误值。
        count_semantic_ok = False
        if unit_dimension(unit) == "count":
            array_result = _array_length_count_match(
                ref, evidence_view, evidence_ids, value
            )
            if array_result is True:
                count_semantic_ok = True
                warnings.append(
                    get_i18n().t(
                        "validation.data_refs.warn_count_array_length",
                        ref_id=ref_id,
                    )
                )
            elif array_result is False:
                # source_path 明确指向数组且长度不符：即便该数字在证据其他位置
                # 偶然出现，也不能放行这个 count 值。
                rejected.append(
                    _build_rejection(
                        ref,
                        "source_path_mismatch",
                        get_i18n().t(
                            "validation.data_refs.reason_source_path_mismatch"
                        ),
                        evidence_view,
                    )
                )
                continue
            elif not value_found and _chinese_count_phrase_match(
                ref, evidence_view, evidence_ids, value
            ):
                count_semantic_ok = True
                warnings.append(
                    get_i18n().t(
                        "validation.data_refs.warn_count_chinese_numeral",
                        ref_id=ref_id,
                    )
                )
        if not value_found and not count_semantic_ok:
            if not _unit_supported(unit):
                failure_kind = "unsupported_unit"
            elif _looks_derived(ref):
                failure_kind = "derived_unverified"
            else:
                failure_kind = "value_not_found"
            rejection = _build_rejection(
                ref,
                failure_kind,
                get_i18n().t("validation.data_refs.reason_value_not_found"),
                evidence_view,
            )
            rejected.append(rejection)
            continue

        if count_semantic_ok:
            partial.append(ref_id)
        elif quote_ok or path_ok:
            verified.append(ref_id)
        else:
            partial.append(ref_id)
            warnings.append(
                get_i18n().t(
                    "validation.data_refs.warn_period_basis",
                    ref_id=ref_id,
                )
            )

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
