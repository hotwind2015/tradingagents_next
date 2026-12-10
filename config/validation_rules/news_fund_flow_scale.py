"""Detect likely 10x scale errors in fund-flow values."""

from __future__ import annotations

from tradingagents.evidence.data_refs import value_in_evidence
from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "news_fund_flow_scale"
ENABLED = True
STAGE = "analyst_output"
ROLES = ["news_analyst", "sentiment_analyst", "research_manager"]
EVIDENCE_TYPES = ["news_raw"]
FIELDS = ["data_refs", "narrative"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 20
DESCRIPTION = (
    "Reject fund-flow values that look 10x larger or smaller than the cited evidence."
)

_FLOW_MARKERS = ("资金", "流出", "流入", "净流入", "净流出")
_FLOW_UNITS = {"亿元", "亿"}


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def check(ctx: RuleContext) -> list[ValidationIssue]:
    fields = getattr(ctx.output, "fields", {}) or {}
    refs = fields.get("data_refs") or []
    issues: list[ValidationIssue] = []
    for ref in refs:
        metric = str(ref.get("metric") or "")
        unit = str(ref.get("unit") or "")
        if unit not in _FLOW_UNITS or not any(marker in metric for marker in _FLOW_MARKERS):
            continue
        value = _to_float(ref.get("value"))
        evidence_ids = ref.get("evidence_ids") or []
        if value is None or value == 0 or not evidence_ids:
            continue
        if value_in_evidence(value, unit, evidence_ids, ctx.evidence_view):
            continue
        for scaled, label in ((value / 10, "10x too large"), (value * 10, "10x too small")):
            if value_in_evidence(scaled, unit, evidence_ids, ctx.evidence_view):
                issues.append(
                    ValidationIssue(
                        rule_id=RULE_ID,
                        severity="error",
                        message=(
                            f"{ref.get('ref_id')}: {metric} looks {label}; "
                            f"report {value:g} {unit}, evidence suggests {scaled:g} {unit}"
                        ),
                        location="data_refs",
                        evidence_ids=list(evidence_ids),
                        blocking=True,
                    )
                )
                break
    return issues
