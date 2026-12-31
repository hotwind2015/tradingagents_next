"""Detect consolidated net profit being labelled as attributable net profit."""

from __future__ import annotations

import re

from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "profit_attribution"
ENABLED = True
STAGE = "analyst_output"
ROLES = ["fundamentals_analyst", "research_manager"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 30
DESCRIPTION = (
    "Reject narratives that label consolidated net profit as 归母净利润."
)

_UNIT_TO_YI = {
    "亿元": 1.0,
    "亿": 1.0,
    "万元": 0.0001,
    "万": 0.0001,
    "元": 0.00000001,
    "cny": 0.00000001,
    "rmb": 0.00000001,
    "cnymillion": 0.01,
    "cny million": 0.01,
    "cny mn": 0.01,
    "rmb million": 0.01,
    "rmb mn": 0.01,
    "million cny": 0.01,
    "million rmb": 0.01,
    "百万元": 0.01,
}


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


_RATIO_METRIC_MARKERS = (
    "/",
    "／",
    "率",
    "同比",
    "环比",
    "增长",
    "增速",
    "占比",
    "倍",
    "每股",
    "ratio",
    "margin",
    "growth",
    "yoy",
)


def _unit_key(unit) -> str:
    return re.sub(r"[\s_]+", "", str(unit or "").strip().casefold())


_UNIT_TO_YI_KEYS = {_unit_key(key): value for key, value in _UNIT_TO_YI.items()}


def _is_profit_amount_ref(ref) -> bool:
    """Return True only for net-profit amount refs (not ratios/rates)."""
    metric = str(ref.get("metric") or "").casefold()
    if any(marker in metric for marker in _RATIO_METRIC_MARKERS):
        return False
    unit = _unit_key(ref.get("unit"))
    return bool(unit) and unit in _UNIT_TO_YI_KEYS


def _to_yi(ref):
    value = _to_float(ref.get("value"))
    if value is None:
        return None
    multiplier = _UNIT_TO_YI_KEYS.get(_unit_key(ref.get("unit")))
    if multiplier is None:
        return None
    return value * multiplier


def _near_attributable(text: str, number_text: str) -> bool:
    escaped = re.escape(number_text)
    # Respect numeric token boundaries so "1.5" does not match inside
    # "30637421.59" and "2.3" does not match inside "2.32715".
    number = rf"(?<![\d.]){escaped}(?![\d.])"
    patterns = (
        rf"归母(?:净利润|净利)?[^。；\n]{{0,8}}{number}",
        rf"归属于母公司[^。；\n]{{0,12}}{number}",
    )
    return any(re.search(pattern, text) for pattern in patterns)


def check(ctx: RuleContext) -> list[ValidationIssue]:
    fields = getattr(ctx.output, "fields", {}) or {}
    refs = fields.get("data_refs") or []
    narrative = getattr(ctx.output, "narrative", "") or ""
    if not narrative or not refs:
        return []

    consolidated = []
    attributable = []
    for ref in refs:
        metric = str(ref.get("metric") or "")
        basis = str(ref.get("basis") or "")
        if "净利润" not in metric:
            continue
        if not _is_profit_amount_ref(ref):
            continue
        if basis == "consolidated" and "归母" not in metric:
            consolidated.append(ref)
        if basis == "attributable" and (
            "归母" in metric or "归属于母公司" in metric
        ):
            attributable.append(ref)

    if not consolidated:
        return []
    attributable_values = {round(value, 2) for value in map(_to_yi, attributable) if value is not None}

    issues: list[ValidationIssue] = []
    for ref in consolidated:
        value = _to_yi(ref)
        if value is None:
            continue
        rounded = round(value, 2)
        if rounded in attributable_values:
            continue
        for candidate in {f"{value:.2f}", f"{value:.1f}", f"{value:g}"}:
            if _near_attributable(narrative, candidate):
                issues.append(
                    ValidationIssue(
                        rule_id=RULE_ID,
                        severity="error",
                        message=(
                            f"{ref.get('ref_id')}: narrative labels consolidated "
                            f"net profit {candidate} 亿 as 归母净利润"
                        ),
                        location="narrative",
                        evidence_ids=list(ref.get("evidence_ids") or []),
                        blocking=True,
                    )
                )
                break
    return issues
