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
# Values quoted only to correct an earlier mistake ("非1528亿元", "修正为152.8
# 亿元") must not be treated as the analysis's own claim.
_CORRECTION_PREFIX = re.compile(
    r"(?:非|并非|而非|不是|不为|误(?:写|报|值)?|错误(?:值)?|"
    r"应为|应改为|改为|修正为|调整为|实际为)\s*$"
)
_CORRECTION_SUFFIX = re.compile(r"^(?:（错误|\(错误|为误|系误)")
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
    emitted: dict[tuple[str, str], ValidationIssue] = {}
    for location, text in _iter_texts(ctx.output):
        for match in _AMOUNT_PATTERN.finditer(text):
            raw_number = match.group(1)
            unit = match.group(2)
            value = _to_float(raw_number)
            if value is None or value == 0:
                continue
            key = (location, match.group(0))
            prefix = text[max(0, match.start() - 24) : match.start()]
            if _CORRECTION_PREFIX.search(prefix):
                continue
            suffix = text[match.end() : match.end() + 12]
            if _CORRECTION_SUFFIX.match(suffix):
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
                sign = "-" if value < 0 else ""
                new_value = f"{sign}{scaled:g}{unit}"
                if key in emitted:
                    entry = emitted[key]
                    entry.details["occurrences"] = (
                        int(entry.details["occurrences"]) + 1
                    )
                    break
                issue = ValidationIssue(
                    rule_id=RULE_ID,
                    severity=SEVERITY,
                    message=(
                        f"{location}: {match.group(0)} looks {label}; "
                        f"cited evidence supports {scaled:g} {unit}"
                    ),
                    location=location,
                    evidence_ids=cited,
                    blocking=BLOCKING,
                    details={
                        "old": match.group(0),
                        "new": new_value,
                        "occurrences": 1,
                        "scale": scaled / magnitude if magnitude else None,
                        "context_before": text[
                            max(0, match.start() - 40) : match.start()
                        ],
                        "context_after": text[match.end() : match.end() + 40],
                        "location": location,
                        "evidence_ids": cited,
                    },
                )
                emitted[key] = issue
                issues.append(issue)
                break
    return issues
