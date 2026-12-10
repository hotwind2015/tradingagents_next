"""Detect 10x amount-scale errors in downstream analysis text.

Risk Manager, Research Manager and the price-structure role restate upstream
numbers in prose and do not always emit ``data_refs``. This rule compares
``亿元`` amounts in their text with the evidence they cite and rejects values
that only match at 10x or 0.1x, which is the most common model scaling error.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from tradingagents.evidence.data_refs import amount_in_number_index, build_number_index
from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "narrative_amount_scale"
ENABLED = True
STAGE = "analyst_output"
ROLES = ["research_manager", "trader", "risk_manager"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 25
DESCRIPTION = (
    "Reject downstream narrative amounts that only match cited evidence at 10x scale."
)

_AMOUNT_PATTERN = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*(亿元|亿)")
_TEXT_FIELDS = (
    "narrative",
    "risk_assessment",
    "research_conclusion",
    "aggressive_view",
    "conservative_view",
    "neutral_view",
    "bull_case",
    "bear_case",
    "market_outlook",
)


def _to_float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _iter_texts(output: Any) -> Iterable[tuple[str, str]]:
    narrative = getattr(output, "narrative", "") or ""
    if isinstance(narrative, str) and narrative:
        yield "narrative", narrative
    fields = getattr(output, "fields", {}) or {}
    for key in _TEXT_FIELDS:
        value = fields.get(key)
        if isinstance(value, str) and value:
            yield key, value


def check(ctx: RuleContext) -> list[ValidationIssue]:
    cited = [
        str(evidence_id)
        for evidence_id in (getattr(ctx.output, "cited_evidence", None) or [])
        if isinstance(evidence_id, str)
    ]
    if not cited or ctx.evidence_view is None:
        return []

    texts = build_number_index(cited, ctx.evidence_view)
    issues: list[ValidationIssue] = []
    seen: set[tuple[str, str]] = set()
    for location, text in _iter_texts(ctx.output):
        for match in _AMOUNT_PATTERN.finditer(text):
            raw_number = match.group(1)
            unit = match.group(2)
            value = _to_float(raw_number)
            if value is None or value == 0:
                continue
            key = (location, match.group(0))
            if key in seen:
                continue
            magnitude = abs(value)
            if amount_in_number_index(magnitude, unit, texts):
                continue
            for scaled, label in (
                (magnitude / 10, "10x too large"),
                (magnitude * 10, "10x too small"),
            ):
                if scaled == 0 or not amount_in_number_index(scaled, unit, texts):
                    continue
                seen.add(key)
                issues.append(
                    ValidationIssue(
                        rule_id=RULE_ID,
                        severity=SEVERITY,
                        message=(
                            f"{location}: {match.group(0)} looks {label}; "
                            f"cited evidence supports {scaled:g} {unit}"
                        ),
                        location=location,
                        evidence_ids=cited,
                        blocking=BLOCKING,
                    )
                )
                break
    return issues
