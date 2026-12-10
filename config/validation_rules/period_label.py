"""Warn when TTM labels are used with quarterly data refs."""

from __future__ import annotations

import re

from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "period_label"
ENABLED = True
STAGE = "analyst_output"
ROLES = ["fundamentals_analyst", "research_manager"]
SEVERITY = "warning"
BLOCKING = False
PRIORITY = 40
DESCRIPTION = (
    "Warn when narrative uses TTM while the cited data refs are single-quarter values."
)

_QUARTER_PATTERN = re.compile(r"(Q[1-4]|-\d{2}-\d{2}|季度|单季)", re.I)


def check(ctx: RuleContext) -> list[ValidationIssue]:
    narrative = getattr(ctx.output, "narrative", "") or ""
    if "TTM" not in narrative.upper():
        return []
    fields = getattr(ctx.output, "fields", {}) or {}
    refs = fields.get("data_refs") or []
    quarterly = [
        ref
        for ref in refs
        if _QUARTER_PATTERN.search(str(ref.get("period") or ""))
    ]
    if not quarterly:
        return []
    return [
        ValidationIssue(
            rule_id=RULE_ID,
            severity="warning",
            message=(
                "narrative uses TTM, but data_refs periods look quarterly "
                "(for example "
                + ", ".join(
                    f"{ref.get('ref_id')}={ref.get('period')}"
                    for ref in quarterly[:3]
                )
                + "); verify the TTM calculation or label"
            ),
            location="narrative",
            blocking=False,
        )
    ]
