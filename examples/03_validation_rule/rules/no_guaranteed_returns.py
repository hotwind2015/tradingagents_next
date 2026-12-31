"""Example deterministic validation rule."""

from __future__ import annotations

from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "no_guaranteed_returns"
ENABLED = True
STAGE = "analyst_output"
ROLES = ["*"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 60
DESCRIPTION = "Reject guaranteed-return language in analyst narratives."

_TERMS = ("稳赚", "必涨", "零风险", "保证收益")


def check(ctx: RuleContext) -> list[ValidationIssue]:
    narrative = getattr(ctx.output, "narrative", "") or ""
    hits = [term for term in _TERMS if term in narrative]
    if not hits:
        return []
    return [
        ValidationIssue(
            rule_id=RULE_ID,
            severity=SEVERITY,
            message=(
                "narrative contains guaranteed-return language: "
                + ", ".join(hits)
            ),
            location="narrative",
            blocking=BLOCKING,
        )
    ]
