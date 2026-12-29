"""内置 data_refs 校验规则。"""

from __future__ import annotations

from typing import Any

from tradingagents.evidence.data_refs import validate_output_data_refs
from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "data_refs"
ENABLED = True
STAGE = "analyst_output"
ROLES = [
    "fundamentals_analyst",
    "news_analyst",
    "sentiment_analyst",
    "market_analyst",
    "research_manager",
]
EVIDENCE_TYPES: list[str] = []
FIELDS = ["data_refs"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 10
DESCRIPTION = "Validate analyst data_refs against the cited evidence."


def check(ctx: RuleContext) -> list[ValidationIssue]:
    validation = validate_output_data_refs(
        ctx.output,
        ctx.evidence_view,
        ctx.role_id,
        log=False,
    )
    if not validation:
        return []
    issues: list[ValidationIssue] = []
    for item in validation.get("rejected", []):
        report = item.get("report") or {}
        metric = report.get("metric")
        label = f"{item.get('ref_id')} {metric}" if metric else str(item.get("ref_id"))
        failure_kind = item.get("failure_kind") or item.get("reason")
        reason_code = item.get("reason_code")
        if reason_code and reason_code != failure_kind:
            message = f"{label}: {failure_kind} [{reason_code}]"
        else:
            message = f"{label}: {failure_kind}"
        reason = item.get("reason")
        if reason and reason != failure_kind:
            message += f" ({reason})"
        if item.get("suggestion"):
            message += f" | {item['suggestion']}"
        issues.append(
            ValidationIssue(
                rule_id=RULE_ID,
                severity="error",
                message=message,
                location="data_refs",
                blocking=True,
                details=item,
            )
        )
    for warning in validation.get("warnings", []):
        issues.append(
            ValidationIssue(
                rule_id=RULE_ID,
                severity="warning",
                message=str(warning),
                location="data_refs",
                blocking=False,
            )
        )
    if validation.get("status") == "missing":
        issues.append(
            ValidationIssue(
                rule_id=RULE_ID,
                severity="warning",
                message="data_refs is empty",
                location="data_refs",
                blocking=False,
            )
        )
    return issues
