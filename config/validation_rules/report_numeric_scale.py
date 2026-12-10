"""Detect 10x scale errors in report fund-flow and margin claims."""

from __future__ import annotations

import re

from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "report_numeric_scale"
ENABLED = True
STAGE = "report_final"
ROLES = ["*"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 20
DESCRIPTION = (
    "Compare report fund-flow/margin amounts with verified upstream data refs "
    "and reject 10x scale errors."
)

_NUMBER_UNIT_PATTERN = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*(亿元|亿)")
_FLOW_MARKERS = (
    "流出",
    "流入",
    "净流出",
    "净流入",
    "融资余额",
    "减少",
    "outflow",
    "inflow",
    "margin",
    "decline",
)


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _collect_refs(prior_outputs):
    refs = []
    for role_id, output in (prior_outputs or {}).items():
        fields = getattr(output, "fields", {}) or {}
        validation = fields.get("data_ref_validation") or {}
        if validation.get("downstream_allowed") is False:
            continue
        for ref in fields.get("data_refs") or []:
            unit = str(ref.get("unit") or "")
            if unit not in {"亿元", "亿"}:
                continue
            metric = str(ref.get("metric") or "")
            basis = str(ref.get("basis") or "")
            haystack = f"{metric} {basis}".casefold()
            if not any(marker.casefold() in haystack for marker in _FLOW_MARKERS):
                continue
            value = _to_float(ref.get("value"))
            if value is None:
                continue
            refs.append(
                {
                    "role_id": role_id,
                    "ref_id": ref.get("ref_id"),
                    "metric": metric,
                    "value": value,
                }
            )
    return refs


def _numbers_match(left: float, right: float) -> bool:
    if right == 0:
        return abs(left) <= 0.01
    return abs(left - right) <= max(abs(right) * 0.01, 0.01)


def check(ctx: RuleContext) -> list[ValidationIssue]:
    report_text = ctx.report_text or ""
    if not report_text:
        return []
    refs = _collect_refs((ctx.config or {}).get("prior_outputs"))
    if not refs:
        return []

    issues: list[ValidationIssue] = []
    seen: set[tuple[int, str]] = set()
    for match in _NUMBER_UNIT_PATTERN.finditer(report_text):
        number = _to_float(match.group(1))
        if number is None or number == 0:
            continue
        magnitude = abs(number)
        seen_key = (match.start(), match.group(0))
        if seen_key in seen:
            continue
        window = report_text[max(0, match.start() - 50) : match.end() + 50]
        if not any(marker in window for marker in _FLOW_MARKERS):
            continue
        if any(_numbers_match(magnitude, ref["value"]) for ref in refs):
            continue
        for ref in refs:
            for scaled, label in (
                (ref["value"] * 10, "10x too large"),
                (ref["value"] / 10, "10x too small"),
            ):
                if not _numbers_match(magnitude, scaled):
                    continue
                seen.add(seen_key)
                issues.append(
                    ValidationIssue(
                        rule_id=RULE_ID,
                        severity="error",
                        message=(
                            f"report amount {match.group(0)} looks {label}; "
                            f"verified {ref['role_id']}/{ref['ref_id']} "
                            f"({ref['metric']}) is {ref['value']:g} 亿元"
                        ),
                        location="report",
                        evidence_ids=[],
                        blocking=True,
                    )
                )
                break
            if seen_key in seen:
                break
    return issues
